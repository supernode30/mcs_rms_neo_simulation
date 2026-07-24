"""v_amr 공용 모듈 — Hills UDP 프로토콜 wire format + 상태 모델.

fake 모드(simulator.py, ROS2 불필요)와 real 모드(ros2_bridge_node.py, ROS2 필요)가
동일하게 사용한다. 그래서 RMS 입장에서는 두 모드가 완전히 같은 HTTP+Hills UDP
인터페이스로 보이고, fake 모드로 이 환경에서 RMS 쪽 로직을 100% 미리 검증할 수 있다.
"""
from __future__ import annotations

import asyncio
import struct
import threading
import time

# --------------------------------------------------------------------------- §2.2 프레임 (AMR 컨트롤러 API v1.2)
_HDR_FMT = "<16sBBHBBBBH2s"
HEADER_SIZE = struct.calcsize(_HDR_FMT)
assert HEADER_SIZE == 28

VERSION = 0x01
SERVICE_CODE = 0x10
REQ, RES = 0x00, 0x01

CMD_VAR_WRITE = 0x00
CMD_VAR_READ = 0x01
CMD_ROBOT_STATUS = 0x17
CMD_NAV_STATUS = 0x1D

EXEC_OK = 0x00
EXEC_HEADER_ERR = 0x04
EXEC_CMD_ERR = 0x03

VAR_NAME_SIZE = 16
VAR_VALUE_SIZE = 256

# Hills nav_state (§3.1): 0 없음·1 대기·2 이동중·3 일시정지·4 완료·5 실패·6 종료
NAV_NONE, NAV_WAIT, NAV_MOVING, NAV_PAUSED, NAV_DONE, NAV_FAILED, NAV_TERM = range(7)

# --------------------------------------------------------------------------- 배터리 소모 모델
# 사용자 요구사항: "서서히 감소하되, 주행속력에 따라 더 빠르게 감소"
BATTERY_DRAIN_IDLE_PER_SEC = 0.00002    # 정지 상태에서도 나는 자연 소모 (초당 배터리 비율)
BATTERY_DRAIN_SPEED_COEFF = 0.0006      # 속력(m/s 환산치) 비례 추가 소모 계수


class AmrState:
    """스레드 세이프한 로봇 상태 저장소.

    rclpy 콜백 스레드 / asyncio(UDP) 스레드 / HTTP 스레드가 동시에 접근하므로
    Lock 으로 보호한다.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self.x = 0.0
        self.y = 0.0
        self.theta = 0.0
        self.lin_vel = 0.0
        self.ang_vel = 0.0
        self.battery = 0.85
        self.is_charging = False
        self.nav_state = NAV_WAIT          # §4번 답변: 정지 후 idle = 대기(1)
        self.localization_status = 2       # 위치결정중 (첫 pose 수신 전)
        self.confidence = 0.9
        self.mode_auto = True
        self.is_blocked = 0
        self.variables: dict[bytes, bytes] = {}
        self._last_tick = time.monotonic()
        self._plan: list[tuple[float, float]] = []   # v0.5: 현재 계획 경로(map 프레임)

    def update_pose(self, x: float, y: float, theta: float) -> None:
        with self._lock:
            self.x, self.y, self.theta = x, y, theta
            self.localization_status = 3  # pose 수신 = 위치추정 완료로 간주

    def update_velocity(self, lin: float, ang: float) -> None:
        with self._lock:
            self.lin_vel, self.ang_vel = lin, ang

    def set_nav_state(self, state: int) -> None:
        with self._lock:
            self.nav_state = state

    def set_plan(self, points: list[tuple[float, float]]) -> None:
        """v0.5: Nav2 /plan(또는 fake 모드의 직선보간 경로)을 갱신.
        호출 빈도가 잦을 수 있어(매 이동 스텝/매 /plan 메시지) 락 구간을 짧게 유지한다."""
        with self._lock:
            self._plan = list(points)

    def get_plan(self) -> list[tuple[float, float]]:
        with self._lock:
            return list(self._plan)

    def set_charging(self, charging: bool) -> None:
        with self._lock:
            self.is_charging = charging

    def tick_battery(self) -> None:
        """주기적으로 호출: 경과시간 × 현재 속력 기준으로 배터리를 소모시킨다."""
        now = time.monotonic()
        with self._lock:
            dt = now - self._last_tick
            self._last_tick = now
            if dt <= 0:
                return
            if self.is_charging:
                self.battery = min(1.0, self.battery + 0.01 * dt)
                return
            speed = abs(self.lin_vel) + abs(self.ang_vel) * 0.3
            drain = (BATTERY_DRAIN_IDLE_PER_SEC + BATTERY_DRAIN_SPEED_COEFF * speed) * dt
            self.battery = max(0.0, self.battery - drain)

    def snapshot(self) -> dict:
        with self._lock:
            return dict(x=self.x, y=self.y, theta=self.theta, lin_vel=self.lin_vel,
                        ang_vel=self.ang_vel, battery=self.battery, is_charging=self.is_charging,
                        nav_state=self.nav_state, localization_status=self.localization_status,
                        confidence=self.confidence, mode_auto=self.mode_auto, is_blocked=self.is_blocked)

    def var_read(self, name: bytes) -> bytes:
        with self._lock:
            stored = self.variables.get(name.rstrip(b"\x00"), bytes(VAR_VALUE_SIZE))
        value = (stored + bytes(VAR_VALUE_SIZE))[:VAR_VALUE_SIZE]
        return name.ljust(VAR_NAME_SIZE, b"\x00")[:VAR_NAME_SIZE] + value

    def var_write(self, name: bytes, value: bytes) -> None:
        with self._lock:
            self.variables[name.rstrip(b"\x00")] = value


def nav_payload(state: AmrState) -> bytes:
    s = state.snapshot()
    buf = bytearray(0x204)  # §3.1 0x1D 응답: 0x08 + 126*u16*2
    buf[0x00] = s["nav_state"]
    return bytes(buf)


def robot_payload(state: AmrState) -> bytes:
    s = state.snapshot()
    buf = bytearray(0xBC)  # §3.2 0x17 응답: 0xB8 + float(4)
    struct.pack_into("<d", buf, 0x08, s["x"])
    struct.pack_into("<d", buf, 0x10, s["y"])
    struct.pack_into("<d", buf, 0x18, s["theta"])
    struct.pack_into("<d", buf, 0x20, s["battery"])
    buf[0x28] = s["is_blocked"]
    buf[0x29] = 1 if s["is_charging"] else 0
    buf[0x2A] = 1 if s["mode_auto"] else 0
    struct.pack_into("<d", buf, 0x30, s["lin_vel"])
    struct.pack_into("<d", buf, 0x38, s["ang_vel"])
    buf[0x50] = s["nav_state"]
    buf[0x70] = s["localization_status"]
    struct.pack_into("<f", buf, 0xB8, s["confidence"])
    return bytes(buf)


def make_response(auth: bytes, seq: int, cmd: int, exec_code: int, payload: bytes = b"") -> bytes:
    header = struct.pack(_HDR_FMT, auth, VERSION, RES, seq, SERVICE_CODE,
                          cmd, exec_code, 0x00, len(payload), b"\x00\x00")
    return header + payload


# --------------------------------------------------------------------------- 상태 요약 로그
NAV_STATE_NAMES = {NAV_NONE: "NONE", NAV_WAIT: "WAIT", NAV_MOVING: "MOVING", NAV_PAUSED: "PAUSED",
                    NAV_DONE: "DONE", NAV_FAILED: "FAILED", NAV_TERM: "TERM"}

_RESET = "\033[0m"
_WHITE = "\033[97m"
_YELLOW = "\033[93m"
_RED = "\033[91m"


def format_status_line(state: AmrState) -> str:
    """10초 주기 등으로 콘솔에 찍을 한 줄 상태 요약 (배터리 낮으면 노랑/빨강으로 강조)."""
    s = state.snapshot()
    batt_pct = s["battery"] * 100
    batt_color = _RED if batt_pct < 10 else _YELLOW if batt_pct < 30 else _WHITE
    nav_name = NAV_STATE_NAMES.get(s["nav_state"], str(s["nav_state"]))
    return (f"{_WHITE}상태 요약{_RESET} nav={_YELLOW}{nav_name}{_RESET} "
            f"pos=({s['x']:.2f}, {s['y']:.2f}, {s['theta']:.2f}) "
            f"vel=({s['lin_vel']:.2f}m/s, {s['ang_vel']:.2f}rad/s) "
            f"battery={batt_color}{batt_pct:.1f}%{_RESET}")


async def status_log_loop(state: AmrState, logger, interval_sec: float = 10.0) -> None:
    """interval_sec(기본 10초)마다 상태 요약을 로그로 찍는다."""
    while True:
        await asyncio.sleep(interval_sec)
        logger.info(format_status_line(state))


class StatusProtocol(asyncio.DatagramProtocol):
    """포트 17804: 0x1D / 0x17 상태 조회 전용 (읽기 전용)."""

    def __init__(self, auth: bytes, state: AmrState):
        self._auth = auth
        self._state = state
        self._transport: "asyncio.DatagramTransport | None" = None

    def connection_made(self, transport):
        self._transport = transport

    def datagram_received(self, data: bytes, addr):
        if len(data) < HEADER_SIZE:
            return
        auth, _ver, _mtype, seq, _svc, cmd, _exec, _r1, _dlen, _r2 = struct.unpack(_HDR_FMT, data[:HEADER_SIZE])
        if auth != self._auth:
            self._transport.sendto(make_response(self._auth, seq, cmd, EXEC_HEADER_ERR), addr)
            return
        if cmd == CMD_NAV_STATUS:
            self._transport.sendto(make_response(self._auth, seq, cmd, EXEC_OK, nav_payload(self._state)), addr)
        elif cmd == CMD_ROBOT_STATUS:
            self._transport.sendto(make_response(self._auth, seq, cmd, EXEC_OK, robot_payload(self._state)), addr)
        else:
            self._transport.sendto(make_response(self._auth, seq, cmd, EXEC_CMD_ERR), addr)


class VarProtocol(asyncio.DatagramProtocol):
    """포트 17800: 0x00 쓰기 / 0x01 읽기 (변수 핸드셰이크, UPPR_ACT_CMD/STAT 등)."""

    def __init__(self, auth: bytes, state: AmrState):
        self._auth = auth
        self._state = state
        self._transport: "asyncio.DatagramTransport | None" = None

    def connection_made(self, transport):
        self._transport = transport

    def datagram_received(self, data: bytes, addr):
        if len(data) < HEADER_SIZE:
            return
        auth, _ver, _mtype, seq, _svc, cmd, _exec, _r1, dlen, _r2 = struct.unpack(_HDR_FMT, data[:HEADER_SIZE])
        payload = data[HEADER_SIZE: HEADER_SIZE + dlen]
        if auth != self._auth:
            self._transport.sendto(make_response(self._auth, seq, cmd, EXEC_HEADER_ERR), addr)
            return
        if cmd == CMD_VAR_READ:
            name = payload[:VAR_NAME_SIZE]
            self._transport.sendto(make_response(self._auth, seq, cmd, EXEC_OK, self._state.var_read(name)), addr)
        elif cmd == CMD_VAR_WRITE:
            name = payload[:VAR_NAME_SIZE]
            value = payload[VAR_NAME_SIZE:VAR_NAME_SIZE + VAR_VALUE_SIZE]
            self._state.var_write(name, value)
            self._transport.sendto(make_response(self._auth, seq, cmd, EXEC_OK), addr)
        else:
            self._transport.sendto(make_response(self._auth, seq, cmd, EXEC_CMD_ERR), addr)
