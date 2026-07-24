"""MCS <-> 메인 제어기 TCP 클라이언트.

요구사항:
  - 연결이 끊어졌을 때 자동 재연결 (exponential backoff)
  - "TCP 소켓은 연결됐는데 상대(MCS)는 응답이 없는" 절반 단절(half-open) 상황을
    감지하기 위해 SO_KEEPALIVE + 애플리케이션 레벨 heartbeat watchdog 을 함께 사용한다.
    TCP keepalive 만으로는 감지까지 수 분이 걸릴 수 있어, 애플리케이션 레벨에서
    HEARTBEAT 송신 -> HEARTBEAT_ACK 수신을 주기적으로 확인하고, 타임아웃 시
    소켓을 강제로 끊고 재연결 루틴을 태운다.

이 모듈은 ROS2 와 무관하게 동작하도록 작성했다 (asyncio 만 사용). node.py 에서
rclpy 이벤트 루프와 별도 스레드로 asyncio 루프를 돌리는 방식으로 결합한다.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

from ammr_protocol_common import (
    ConnectionLostError,
    MessageHeader,
    ObjectId,
    decode_message,
    encode_message,
    read_frame,
    write_frame,
)
from ammr_protocol_common.message_ids import MainControllerSystem

logger = logging.getLogger("ammr_client.tcp_client")

FrameHandler = Callable[[MessageHeader, bytes], Awaitable[None] | None]


@dataclass
class ReconnectPolicy:
    initial_delay_sec: float = 0.5
    max_delay_sec: float = 30.0
    multiplier: float = 2.0

    def delays(self):
        delay = self.initial_delay_sec
        while True:
            yield delay
            delay = min(delay * self.multiplier, self.max_delay_sec)


@dataclass
class HeartbeatConfig:
    enabled: bool = True
    interval_sec: float = 1.0
    ack_timeout_sec: float = 3.0   # 이 시간 동안 ACK 없으면 half-open 으로 간주
    robot_id: int = 0


class AmmrTcpClient:
    """MCS 서버에 접속하는 단일 TCP 연결을 관리하는 클래스.

    사용법:
        client = AmmrTcpClient(host, port, on_frame=callback)
        await client.run()   # 내부에서 연결 유지/재연결을 무한 반복
    """

    def __init__(
        self,
        host: str,
        port: int,
        on_frame: FrameHandler,
        on_connected: Optional[Callable[[], None]] = None,
        on_disconnected: Optional[Callable[[], None]] = None,
        reconnect_policy: Optional[ReconnectPolicy] = None,
        heartbeat: Optional[HeartbeatConfig] = None,
    ) -> None:
        self.host = host
        self.port = port
        self._on_frame = on_frame
        self._on_connected = on_connected
        self._on_disconnected = on_disconnected
        self._reconnect_policy = reconnect_policy or ReconnectPolicy()
        self._heartbeat = heartbeat or HeartbeatConfig()

        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._seq_num = 0
        self._stop_event = asyncio.Event()
        self._connected = False
        self._last_ack_at: float = 0.0
        self._send_lock = asyncio.Lock()

    # ------------------------------------------------------------------
    @property
    def is_connected(self) -> bool:
        return self._connected

    def next_seq(self) -> int:
        self._seq_num = (self._seq_num + 1) % (2**32)
        return self._seq_num

    async def stop(self) -> None:
        self._stop_event.set()
        await self._close()

    # ------------------------------------------------------------------
    async def run(self) -> None:
        """연결 -> 송수신 -> 끊김 감지 -> 재연결을 영구 반복하는 메인 루프."""
        delays = self._reconnect_policy.delays()

        while not self._stop_event.is_set():
            try:
                await self._connect_once()
                delays = self._reconnect_policy.delays()  # 연결 성공 시 backoff 리셋

                await self._serve_until_disconnected()

            except (ConnectionLostError, OSError, asyncio.TimeoutError) as exc:
                logger.warning("MCS DisConnected/Fail: %s", exc)
            finally:
                await self._close()

            if self._stop_event.is_set():
                break

            delay = next(delays)
            logger.info("재연결 대기 %.1fs ...", delay)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass  # 정상적인 backoff 대기 종료, 재시도 진행

    async def _connect_once(self) -> None:
        logger.info("MCS 접속 시도: %s:%s", self.host, self.port)
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port), timeout=5.0
        )
        self._apply_socket_options(writer)
        self._reader = reader
        self._writer = writer
        self._connected = True
        self._last_ack_at = time.monotonic()
        logger.info("MCS 접속 성공: %s:%s", self.host, self.port)
        if self._on_connected:
            self._on_connected()

    @staticmethod
    def _apply_socket_options(writer: asyncio.StreamWriter) -> None:
        """SO_KEEPALIVE + (지원 플랫폼에서) keepalive idle/interval/count 세부 조정.

        TCP keepalive 는 OS 가 일정 시간 idle 후 probe 를 보내는 1차 방어선이고,
        애플리케이션 heartbeat 가 2차 방어선이다.
        """
        sock = writer.get_extra_info("socket")
        if sock is None:
            return
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 5)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 2)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
        except (AttributeError, OSError):
            # macOS 등 TCP_KEEPIDLE 미지원 플랫폼은 SO_KEEPALIVE 만 적용
            logger.debug("TCP_KEEPIDLE 계열 옵션 미지원 플랫폼")

    async def _serve_until_disconnected(self) -> None:
        recv_task = asyncio.create_task(self._recv_loop())
        hb_task = (
            asyncio.create_task(self._heartbeat_loop())
            if self._heartbeat.enabled
            else None
        )

        tasks = [t for t in (recv_task, hb_task) if t is not None]
        try:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                exc = t.exception()
                if exc:
                    raise exc
        finally:
            for t in tasks:
                if not t.done():
                    t.cancel()

    async def _recv_loop(self) -> None:
        assert self._reader is not None
        while True:
            raw_frame = await read_frame(self._reader)
            header, payload = decode_message(raw_frame)

            if (
                header.object_id == ObjectId.MAIN_CONTROLLER
                and header.msg_id == MainControllerSystem.HEARTBEAT_ACK
            ):
                self._last_ack_at = time.monotonic()
                continue

            result = self._on_frame(header, payload)
            if asyncio.iscoroutine(result):
                await result

    async def _heartbeat_loop(self) -> None:
        hb = self._heartbeat
        while True:
            await self.send(
                object_id=ObjectId.MAIN_CONTROLLER,
                category=MainControllerSystem.CATEGORY,
                msg_id=MainControllerSystem.HEARTBEAT,
                payload=b"",
                robot_id=hb.robot_id,
            )
            await asyncio.sleep(hb.interval_sec)

            elapsed = time.monotonic() - self._last_ack_at
            if elapsed > hb.ack_timeout_sec:
                raise ConnectionLostError(
                    f"HEARTBEAT_ACK Timeout ({elapsed:.1f}s Non Response) - half-open 연결로 판단, 재연결"
                )

    # ------------------------------------------------------------------
    async def send(
        self,
        object_id: int,
        category: int,
        msg_id: int,
        payload: bytes = b"",
        robot_id: int = 0,
    ) -> None:
        if not self._connected or self._writer is None:
            raise ConnectionLostError("Not connected at transfer attempt")

        frame = encode_message(
            object_id=object_id,
            category=category,
            msg_id=msg_id,
            seq_num=self.next_seq(),
            payload=payload,
            robot_id=robot_id,
        )
        async with self._send_lock:
            write_frame(self._writer, frame)
            await self._writer.drain()

    async def _close(self) -> None:
        self._connected = False
        if self._writer is not None:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except OSError:
                pass
        self._reader = None
        self._writer = None
        if self._on_disconnected:
            self._on_disconnected()
