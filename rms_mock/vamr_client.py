"""RMS 목서버가 v_amr 을 실제로 움직이고 상태를 확인하기 위한 클라이언트.

- send_target_pose(): HTTP GET /cmd/target_pose 로 목표 좌표 전송
  (v_amr fake/real 모드 공용 인터페이스, 사용자가 이미 검증해둔 형식 그대로)
- poll_nav_status() / poll_robot_status(): Hills AMR 컨트롤러 API v1.2 그대로
  0x1D/0x17 을 직접 요청한다 (AMMR client 의 hills_udp_client.py 와 같은 wire
  포맷이지만, RMS 목서버는 독립 프로세스라 여기 최소 구현으로 따로 둔다).
"""
from __future__ import annotations

import asyncio
import struct

_HDR_FMT = "<16sBBHBBBBH2s"
HEADER_SIZE = struct.calcsize(_HDR_FMT)

VERSION = 0x01
SERVICE_CODE = 0x10
REQ = 0x00

CMD_ROBOT_STATUS = 0x17
CMD_NAV_STATUS = 0x1D
CMD_VAR_WRITE = 0x00
CMD_VAR_READ = 0x01

VAR_NAME_SIZE = 16
VAR_VALUE_SIZE = 256

# Hills nav_state
NAV_MOVING = 2
NAV_DONE = 4
NAV_FAILED = 5

# UPPR_ACT_STAT 값 규약 (Hills AMR컨트롤러 v1.2 §4.1)
STAT_IDLE = 0
STAT_WORKING = 1
STAT_DONE = 2
STAT_FAIL = -1  # 실제 전송 시 U8 2의 보수(0xFF)로 인코딩

_seq_counter = 0


def _next_seq() -> int:
    global _seq_counter
    _seq_counter = (_seq_counter + 1) % 0xFFFF
    return _seq_counter


class _OneShotUDP(asyncio.DatagramProtocol):
    def __init__(self):
        self.future: asyncio.Future = asyncio.get_event_loop().create_future()

    def datagram_received(self, data: bytes, addr):
        if not self.future.done():
            self.future.set_result(data)

    def error_received(self, exc):
        if not self.future.done():
            self.future.set_exception(exc)


async def _hills_request(host: str, port: int, auth: bytes, cmd: int, timeout: float = 2.0) -> bytes:
    loop = asyncio.get_event_loop()
    transport, proto = await loop.create_datagram_endpoint(_OneShotUDP, remote_addr=(host, port))
    try:
        seq = _next_seq()
        header = struct.pack(_HDR_FMT, auth, VERSION, REQ, seq, SERVICE_CODE, cmd, 0x00, 0x00, 0, b"\x00\x00")
        transport.sendto(header)
        data = await asyncio.wait_for(proto.future, timeout=timeout)
    finally:
        transport.close()

    _auth, _ver, _mtype, _seq, _svc, _cmd, exec_code, _r1, dlen, _r2 = struct.unpack(_HDR_FMT, data[:HEADER_SIZE])
    if exec_code != 0x00:
        raise ConnectionError(f"hills exec_code={exec_code:#x}")
    return data[HEADER_SIZE:HEADER_SIZE + dlen]


async def poll_nav_status(host: str, port: int, auth: bytes) -> int:
    """0x1D 요청 -> nav_state(int) 반환."""
    payload = await _hills_request(host, port, auth, CMD_NAV_STATUS)
    return payload[0x00]


async def poll_robot_status(host: str, port: int, auth: bytes) -> dict:
    """0x17 요청 -> {x, y, theta, battery, lin_vel, ang_vel} 반환 (문서 §3.2 오프셋 그대로)."""
    payload = await _hills_request(host, port, auth, CMD_ROBOT_STATUS)
    x, = struct.unpack_from("<d", payload, 0x08)
    y, = struct.unpack_from("<d", payload, 0x10)
    theta, = struct.unpack_from("<d", payload, 0x18)
    battery, = struct.unpack_from("<d", payload, 0x20)
    lin_vel, = struct.unpack_from("<d", payload, 0x30)
    ang_vel, = struct.unpack_from("<d", payload, 0x38)
    return {"x": x, "y": y, "theta": theta, "battery": battery, "lin_vel": lin_vel, "ang_vel": ang_vel}


async def send_target_pose(http_host: str, http_port: int, robot_id: int, x: float, y: float, heading: float) -> None:
    """v_amr 의 GET /cmd/target_pose 호출 (HTTP/1.1, 추가 의존성 없이 asyncio 로 직접)."""
    reader, writer = await asyncio.wait_for(asyncio.open_connection(http_host, http_port), timeout=3.0)
    path = f"/cmd/target_pose?robot_id={robot_id}&x={x}&y={y}&heading={heading}"
    req = f"GET {path} HTTP/1.1\r\nHost: {http_host}\r\nConnection: close\r\n\r\n"
    writer.write(req.encode())
    await writer.drain()
    raw = await asyncio.wait_for(reader.read(), timeout=3.0)
    writer.close()
    status_line = raw.split(b"\r\n", 1)[0]
    parts = status_line.split(b" ")
    status = int(parts[1]) if len(parts) > 1 else 0
    if status != 200:
        raise ConnectionError(f"v_amr target_pose HTTP {status}")


def _var_name_bytes(name: str) -> bytes:
    raw = name.encode("ascii")
    if len(raw) > VAR_NAME_SIZE:
        raise ValueError(f"variable name too long: {name}")
    return raw.ljust(VAR_NAME_SIZE, b"\x00")


async def var_write(host: str, port: int, auth: bytes, name: str, value: bytes) -> None:
    """0x00 변수값 쓰기 (§3.3). value 는 256바이트로 우측 0-padding 해서 보낸다."""
    if len(value) > VAR_VALUE_SIZE:
        raise ValueError("variable value too large")
    payload = _var_name_bytes(name) + value.ljust(VAR_VALUE_SIZE, b"\x00")
    loop = asyncio.get_event_loop()
    transport, proto = await loop.create_datagram_endpoint(_OneShotUDP, remote_addr=(host, port))
    try:
        seq = _next_seq()
        header = struct.pack(_HDR_FMT, auth, VERSION, REQ, seq, SERVICE_CODE,
                              CMD_VAR_WRITE, 0x00, 0x00, len(payload), b"\x00\x00")
        transport.sendto(header + payload)
        data = await asyncio.wait_for(proto.future, timeout=2.0)
    finally:
        transport.close()
    _auth, _ver, _mtype, _seq, _svc, _cmd, exec_code, _r1, _dlen, _r2 = struct.unpack(_HDR_FMT, data[:HEADER_SIZE])
    if exec_code != 0x00:
        raise ConnectionError(f"var_write exec_code={exec_code:#x}")


async def var_read(host: str, port: int, auth: bytes, name: str) -> bytes:
    """0x01 변수값 읽기 (§3.4). 응답 데이터(0x10 오프셋부터의 256바이트 값)를 반환한다."""
    payload = _var_name_bytes(name)
    loop = asyncio.get_event_loop()
    transport, proto = await loop.create_datagram_endpoint(_OneShotUDP, remote_addr=(host, port))
    try:
        seq = _next_seq()
        header = struct.pack(_HDR_FMT, auth, VERSION, REQ, seq, SERVICE_CODE,
                              CMD_VAR_READ, 0x00, 0x00, len(payload), b"\x00\x00")
        transport.sendto(header + payload)
        data = await asyncio.wait_for(proto.future, timeout=2.0)
    finally:
        transport.close()
    _auth, _ver, _mtype, _seq, _svc, _cmd, exec_code, _r1, dlen, _r2 = struct.unpack(_HDR_FMT, data[:HEADER_SIZE])
    if exec_code != 0x00:
        raise ConnectionError(f"var_read exec_code={exec_code:#x}")
    resp = data[HEADER_SIZE:HEADER_SIZE + dlen]
    return resp[VAR_NAME_SIZE:VAR_NAME_SIZE + VAR_VALUE_SIZE]


def pack_uppr_act_cmd(action: int, timeout_sec: int) -> bytes:
    """UPPR_ACT_CMD U32 패킹 (§4.2): 값 = (timeout<<8)|action, little-endian 4바이트."""
    if not (0 <= action <= 0xFF):
        raise ValueError(f"action out of range: {action}")
    value = ((timeout_sec & 0xFFFFFF) << 8) | (action & 0xFF)
    return struct.pack("<I", value)


def unpack_uppr_act_stat(raw: bytes) -> int:
    """UPPR_ACT_STAT U8 언패킹: 0=유휴 1=수행중 2=완료 -1=실패(2의 보수)."""
    val = raw[0]
    return val - 256 if val > 127 else val


async def write_uppr_act_cmd(host: str, port: int, auth: bytes, action: int, timeout_sec: int) -> None:
    await var_write(host, port, auth, "UPPR_ACT_CMD", pack_uppr_act_cmd(action, timeout_sec))


async def read_uppr_act_stat(host: str, port: int, auth: bytes) -> int:
    raw = await var_read(host, port, auth, "UPPR_ACT_STAT")
    return unpack_uppr_act_stat(raw)


async def poll_uppr_act_stat_until_done(host: str, port: int, auth: bytes, timeout_sec: float,
                                         poll_interval: float = 0.1) -> int:
    """UPPR_ACT_STAT 를 poll_interval 마다 읽어서 완료(2) 또는 실패(-1)가 나올 때까지 대기.
    반환값: 마지막 STAT 값(2 또는 -1). timeout_sec 초과 시 asyncio.TimeoutError."""
    async def _loop():
        while True:
            stat = await read_uppr_act_stat(host, port, auth)
            if stat in (STAT_DONE, STAT_FAIL):
                return stat
            await asyncio.sleep(poll_interval)

    return await asyncio.wait_for(_loop(), timeout=timeout_sec)


async def wait_until_arrived(host: str, port: int, auth: bytes, timeout_sec: float,
                              poll_interval: float = 0.1) -> bool:
    """0x1D 를 반복 폴링해서 완료(4)면 True, 실패(5)면 False, 타임아웃이면 asyncio.TimeoutError."""
    async def _loop():
        while True:
            try:
                state = await poll_nav_status(host, port, auth)
            except (ConnectionError, asyncio.TimeoutError, OSError):
                await asyncio.sleep(poll_interval)
                continue
            if state == NAV_DONE:
                return True
            if state == NAV_FAILED:
                return False
            await asyncio.sleep(poll_interval)

    return await asyncio.wait_for(_loop(), timeout=timeout_sec)
