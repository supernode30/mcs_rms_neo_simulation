"""MCS 측 AMMR TCP 서버.

AMMR client(하나의 TCP 연결로 0x1A/0x1B/0x1C 를 다중화해 보내는 쪽)가 접속하는 서버.
ammr_client/tcp_client.py 와 동일한 ammr_protocol_common 코덱/프레이밍을 사용한다.

- heartbeat(0x1A/SYSTEM/HEARTBEAT) 수신 시 즉시 HEARTBEAT_ACK 로 응답한다
  (ammr_client 의 half-open 감지 워치독이 여기에 의존한다).
- 그 외 프레임은 종류별로 디코딩해서 state.ammr_cache 에 반영한다.
- 5초에 1번, 가독성 좋은 컬러 요약 로그를 출력한다(요구사항: "5초에 1번 디버깅 로그").
"""
from __future__ import annotations

import asyncio
import itertools
import logging

from ammr_protocol_common import ConnectionLostError, ObjectId, decode_message, encode_message, read_frame
from ammr_protocol_common.message_ids import MainControllerSystem

from .ammr_decode import (
    NAVIGATION_TRIGGER_MSGS, OBJECT_NAMES, STATUS_TRIGGER_MSGS,
    decode_payload, msg_name, navigation_view, status_view,
)
from .logutil import c
from .state import state

log = logging.getLogger("mcs.ammr_server")


class AmmrServer:
    def __init__(self, host: str = "0.0.0.0", port: int = 7000):
        self.host = host
        self.port = port
        self._server: asyncio.AbstractServer | None = None
        self._summary_task: asyncio.Task | None = None
        self._tx_seq = itertools.count(1)  # MCS -> ammr_client 로 보내는 프레임 자체 시퀀스

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle_client, self.host, self.port)
        log.info(f"AMMR TCP 서버 기동: {self.host}:{self.port}")
        self._summary_task = asyncio.create_task(self._summary_loop())

    async def stop(self) -> None:
        if self._summary_task:
            self._summary_task.cancel()
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        log.info(f"{c('AMMR client 접속', 'white')}: {peer}")
        state.ammr_connected = True
        seen_robot_ids: set[int] = set()
        try:
            while True:
                try:
                    raw = await read_frame(reader)
                except ConnectionLostError:
                    break
                except Exception as e:
                    log.warning(f"프레임 수신 오류: {e} -> 연결 종료")
                    break

                try:
                    header, payload = decode_message(raw)
                except Exception as e:
                    log.warning(f"프레임 디코딩 오류: {e} (프레임만 폐기, 연결 유지 불가 - 경계 깨짐 가능성)")
                    continue

                # TX(MCS -> ammr_client) 발신 대상 writer 등록. 한 TCP 연결에 로봇 여러 대가
                # 다중화될 수 있음을 대비해 이 연결로 들어온 robot_id 를 전부 기억해둔다.
                if header.robot_id not in seen_robot_ids:
                    seen_robot_ids.add(header.robot_id)
                    state.set_ammr_writer(header.robot_id, writer)

                # 연결 생존 확인: HEARTBEAT -> 즉시 HEARTBEAT_ACK + robot_id 별 heartbeat 기록
                if header.object_id == ObjectId.MAIN_CONTROLLER and header.msg_id == MainControllerSystem.HEARTBEAT:
                    state.update_ammr_heartbeat(header.robot_id, header.seq_num)
                    ack = encode_message(ObjectId.MAIN_CONTROLLER, MainControllerSystem.CATEGORY,
                                          MainControllerSystem.HEARTBEAT_ACK, seq_num=header.seq_num,
                                          robot_id=header.robot_id)
                    writer.write(ack)
                    await writer.drain()
                    continue

                obj_name = OBJECT_NAMES.get(header.object_id, f"0x{header.object_id:02X}")
                name = msg_name(header.object_id, header.msg_id)
                decoded = decode_payload(header.object_id, header.msg_id, payload)
                state.update_ammr(header.robot_id, obj_name, name, decoded)

                # pptx "GET 또는 WS" 대응: navigation/status 관련 프레임이 갱신될 때마다 구독자에게 push
                if header.object_id == ObjectId.AMR:
                    amr_obj = state.ammr_objects(header.robot_id).get("amr", {})
                    if name in NAVIGATION_TRIGGER_MSGS:
                        await state.ws_broadcast("navigation", header.robot_id, navigation_view(amr_obj))
                    if name in STATUS_TRIGGER_MSGS:
                        await state.ws_broadcast("status", header.robot_id, status_view(amr_obj))
        finally:
            state.mark_ammr_client_disconnected()
            for rid in seen_robot_ids:
                state.clear_ammr_writer(rid, writer)
            writer.close()
            log.info(f"{c('AMMR client 연결 종료', 'yellow')}: {peer}")

    # ------------------------------------------------------------------- TX (MCS -> ammr_client)
    async def send_command(self, robot_id: int, object_id: int, category: int, msg_id: int,
                            payload: bytes = b"") -> bool:
        """robot_id 로 접속돼있는 ammr_client 에 명령 프레임을 전송한다.
        연결이 없으면 False 를 반환한다(라우터에서 404/503 등으로 변환)."""
        writer = state.get_ammr_writer(robot_id)
        if writer is None:
            return False
        frame = encode_message(object_id, category, msg_id, seq_num=next(self._tx_seq),
                                payload=payload, robot_id=robot_id)
        writer.write(frame)
        await writer.drain()
        return True

    async def _summary_loop(self) -> None:
        while True:
            await asyncio.sleep(5.0)
            if not state.ammr_connected:
                continue
            if not state.ammr_robots:
                log.info(f"{c('[AMMR]', 'yellow')} 연결된 로봇 없음")
                continue
            for rid in state.ammr_robots:
                log.info(_format_robot_summary(rid))


def _battery_txt(batt: dict) -> str:
    pct = batt.get("battery_percent")
    if pct is None:
        return "Battery --"
    color = "red" if pct < 10 else "yellow" if pct < 30 else "white"
    return f"Battery {c(f'{pct:.1f}%', color)}"


def _format_robot_summary(rid: int) -> str:
    """요구 포맷 예:
    [AMMR] Robot #1 | Connected | AUTO | WAIT | Battery 84.6%
        Pose=(1.803, -3.049, 2.083rad) | Vel=(0.00m/s, 0.00rad/s)
        Localization=DONE (90%) | Charging=OFF | Obstacle=NONE
    """
    r = state.ammr_robots[rid]
    objs = r["objects"]
    amr = objs.get("amr", {})
    nav = amr.get("navigation_status", {})
    pose = amr.get("pose_update", {})
    vel = amr.get("velocity", {})
    mode = amr.get("robot_mode", {})
    loc = amr.get("localization_status", {})
    conf = amr.get("localization_confidence", {})
    batt = amr.get("battery_status", {})
    chg = amr.get("charging_status", {})
    obs = amr.get("obstacle_status", {})

    connected = state.ammr_is_connected(rid)
    conn_txt = c("Connected", "white") if connected else c("Disconnected", "red")

    header = (f"{c('[AMMR]', 'yellow')} {c(f'Robot #{rid}', 'white')} | {conn_txt} | "
              f"{mode.get('mode', '?')} | {nav.get('status_name', '?')} | {_battery_txt(batt)}")
    pose_line = (f"    Pose=({pose.get('x', 0):.3f}, {pose.get('y', 0):.3f}, {pose.get('yaw', 0):.3f}rad) | "
                 f"Vel=({vel.get('linear_velocity', 0):.2f}m/s, {vel.get('angular_velocity', 0):.2f}rad/s)")
    loc_line = (f"    Localization={loc.get('localization_status_name', '?')} "
                f"({conf.get('confidence', 0) * 100:.0f}%) | "
                f"Charging={'ON' if chg.get('charging') else 'OFF'} | "
                f"Obstacle={obs.get('obstacle_name', 'NONE')}")

    lines = [header, pose_line, loc_line]
    mc = objs.get("main_controller", {})
    arm = objs.get("arm", {})
    if mc:
        lines.append(f"    MainController: {mc}")
    if arm:
        lines.append(f"    Arm: {arm}")
    return "\n".join(lines)
