"""
RMS TCP 클라이언트 (Hills RMS 외부연동 API v1.6 §1~§3 기준).

- §2 프레임: 8바이트 헤더(STX/VER/RESERVED/LENGTH) + JSON body.
- §3 REQ/RES: single-outstanding(한 번에 하나씩, 별도 correlation id 없음).
- EVT 는 비동기 수신되어 콜백(on_event)으로 상위(FastAPI 앱)에 전달.
- §1.1 연결 수명주기: 끊김 감지, backoff 재접속(1s -> 최대 5s),
  재접속 시 on_connect 콜백으로 재동기화(list_amrs/list_runs) 트리거.
"""
import asyncio
import json
import logging
import struct
from typing import Awaitable, Callable, Optional

from .logutil import log_evt, log_req, log_res

log = logging.getLogger("mcs.rms_client")

STX = 0xAA55
VER = 1
MAX_BODY = 65536


def build_frame(obj: dict) -> bytes:
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_BODY:
        raise ValueError("request body too large (>64KiB)")
    header = struct.pack(">HBBI", STX, VER, 0, len(body))
    return header + body


async def read_frame(reader: asyncio.StreamReader) -> dict:
    header = await reader.readexactly(8)
    stx, ver, _reserved, length = struct.unpack(">HBBI", header)
    if stx != STX or ver != VER:
        raise ConnectionError(f"frame sync error stx={stx:#x} ver={ver}")
    if length > MAX_BODY:
        raise ConnectionError(f"frame too large: {length}")
    body = await reader.readexactly(length)
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"body parse error: {e}")


class RmsClientError(Exception):
    """RMS 가 RES(ok=false) 를 반환했거나 통신 자체가 실패했을 때 발생."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


class RmsClient:
    """RMS(:5009) 와의 상시 유지 TCP 클라이언트."""

    def __init__(self, host: str, port: int,
                 on_event: Callable[[dict], Awaitable[None]],
                 on_connect: Callable[[], Awaitable[None]],
                 on_disconnect: Callable[[], Awaitable[None]]):
        self.host = host
        self.port = port
        self.on_event = on_event
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect

        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self.connected = asyncio.Event()

        self._req_lock = asyncio.Lock()  # §3: 제어 명령은 single outstanding
        self._pending: Optional[asyncio.Future] = None
        self._last_command: Optional[str] = None
        self._reader_task: Optional[asyncio.Task] = None
        self._run_task: Optional[asyncio.Task] = None
        self._stopping = False
        self.last_error: Optional[str] = None

    def start(self):
        self._run_task = asyncio.create_task(self._run_forever())

    async def stop(self):
        self._stopping = True
        if self._reader_task:
            self._reader_task.cancel()
        if self.writer:
            self.writer.close()
        if self._run_task:
            self._run_task.cancel()
            try:
                await self._run_task
            except asyncio.CancelledError:
                pass

    async def _run_forever(self):
        backoff = 1.0
        while not self._stopping:
            try:
                log.info(f"RMS({self.host}:{self.port}) 접속 시도...")
                self.reader, self.writer = await asyncio.open_connection(self.host, self.port)
                log.info("RMS 접속 성공")
                self.connected.set()
                backoff = 1.0
                self._reader_task = asyncio.create_task(self._reader_loop())
                await self.on_connect()
                await self._reader_task
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.last_error = str(e)
                log.warning(f"RMS 연결 오류: {e}")
            finally:
                self.connected.clear()
                if self.writer:
                    try:
                        self.writer.close()
                    except Exception:
                        pass
                self.writer = None
                self.reader = None
                if self._pending and not self._pending.done():
                    self._pending.set_exception(RmsClientError("CONTROL_UNAVAILABLE", "connection lost"))
                await self.on_disconnect()

            if self._stopping:
                break
            log.info(f"{backoff:.1f}초 후 재접속 시도 (backoff, 최대 5s)")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 5.0)

    async def _reader_loop(self):
        """단일 수신 루프: RES 는 대기 중인 Future 로, EVT 는 콜백으로 전달."""
        while True:
            try:
                msg = await read_frame(self.reader)
            except asyncio.IncompleteReadError:
                log.warning("RMS 연결 종료 (EOF)")
                return
            except ConnectionError as e:
                log.warning(f"프레임 동기 오류: {e} -> 연결 종료")
                return
            except ValueError as e:
                log.warning(f"본문 파싱 오류: {e} -> 프레임만 폐기, 연결 유지")
                continue

            mtype = msg.get("type")
            if mtype == "RES":
                log_res(log, msg, command=self._last_command)
                if self._pending and not self._pending.done():
                    self._pending.set_result(msg)
            elif mtype == "EVT":
                log_evt(log, msg)
                asyncio.create_task(self.on_event(msg))
            else:
                log.warning(f"알 수 없는 메시지 타입: {mtype}")

    async def request(self, command: str, args: Optional[dict] = None, timeout: float = 20.0) -> dict:
        """REQ 전송 후 RES 대기, data 반환. 실패 시 RmsClientError."""
        if not self.connected.is_set() or self.writer is None:
            raise RmsClientError("CONTROL_UNAVAILABLE", "not connected to RMS")

        async with self._req_lock:  # §3: single outstanding
            fut = asyncio.get_event_loop().create_future()
            self._pending = fut
            msg = {"type": "REQ", "command": command, "args": args or {}}
            self._last_command = command
            try:
                frame = build_frame(msg)
            except ValueError as e:
                self._pending = None
                raise RmsClientError("BAD_REQUEST", str(e))

            log_req(log, msg)
            self.writer.write(frame)
            await self.writer.drain()
            try:
                res = await asyncio.wait_for(fut, timeout=timeout)
            except asyncio.TimeoutError:
                raise RmsClientError("CONTROL_TIMEOUT", f"no RES within {timeout}s for command={command}")
            finally:
                self._pending = None

        if not res.get("ok", False):
            e = res.get("error", {})
            raise RmsClientError(e.get("code", "INTERNAL"), e.get("message", "unknown error"))
        return res.get("data", {})
