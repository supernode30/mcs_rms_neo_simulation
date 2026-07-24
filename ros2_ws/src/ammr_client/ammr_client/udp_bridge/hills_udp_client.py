"""Hills AMR Controller UDP Client Package — Based on v1.2.

Changelog (AMR Controller API):
  v1.0 -> Included movement control (0x16)
  v1.1 -> Removed 0x16, introduced single-variable handshake (UPPR_ACT_STAT)
  v1.2 -> Separated into 2 variables:
            - UPPR_ACT_CMD  (Host->Upper, Read-only): Port 17800, CMD 0x01
            - UPPR_ACT_STAT (Upper->AMR, Write-only): Port 17800, CMD 0x00
          Movement control (0x16) completely removed from specification.

Port Setup:
  17804 — Status Query Only (0x1D Nav Status, 0x17 Robot Status) -> HillsStatusClient
  17800 — Variable Control Only (0x00 Write, 0x01 Read)          -> HillsVarClient
"""
from __future__ import annotations

import asyncio
import logging
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, Optional

# ANSI Color Codes for Client Logging
CLR_RST = "\033[0m"
CLR_TAG = "\033[96m"       # Cyan for [HILLS-CLI] tag
CLR_INFO = "\033[37m"      # Off-white for general text
CLR_WARN = "\033[93m"      # Yellow for warnings
CLR_SUCCESS = "\033[92m"   # Green for connections
CLR_HIGHLIGHT = "\033[1;33m" # Bold Yellow for values
CLR_RX = "\033[1;35m"      # Magenta for incoming data
CLR_TX = "\033[1;34m"      # Blue for outgoing requests

class ClientColorFormatter(logging.Formatter):
    def format(self, record):
        orig_msg = record.msg
        if record.levelno >= logging.WARNING:
            record.msg = f"{CLR_TAG}[HILLS-CLI]{CLR_RST} {CLR_WARN}{orig_msg}{CLR_RST}"
        elif "connected" in str(orig_msg) or "Success" in str(orig_msg):
            record.msg = f"{CLR_TAG}[HILLS-CLI]{CLR_RST} {CLR_SUCCESS}{orig_msg}{CLR_RST}"
        else:
            record.msg = f"{CLR_TAG}[HILLS-CLI]{CLR_RST} {CLR_INFO}{orig_msg}{CLR_RST}"
        
        result = super().format(record)
        record.msg = orig_msg
        return result

# Logging Configuration
handler = logging.StreamHandler()
handler.setFormatter(ClientColorFormatter("%(asctime)s %(message)s"))
logger = logging.getLogger("ammr_client.udp_bridge.hills")
logger.setLevel(logging.INFO)
logger.addHandler(handler)

# ─── Common Header Format (28 Bytes Fixed) ──────────────────────────────────
_HDR_FMT = "<16sBBHBBBBH2s"
HEADER_SIZE = struct.calcsize(_HDR_FMT)
assert HEADER_SIZE == 28

VERSION      = 0x01
SERVICE_CODE = 0x10
REQ = 0x00
RES = 0x01

# ─── Protocols and Enums ───────────────────────────────────────────────────
class Command(IntEnum):
    VAR_WRITE    = 0x00   # Variable Write (Port 17800)
    VAR_READ     = 0x01   # Variable Read (Port 17800)
    ROBOT_STATUS = 0x17   # Operation Telemetry Status (Port 17804)
    NAV_STATUS   = 0x1D   # Navigation Routing Status (Port 17804)

class ExecCode(IntEnum):
    SUCCESS            = 0x00
    UNKNOWN_FAILURE    = 0x01
    SERVICE_CODE_ERROR = 0x02
    COMMAND_CODE_ERROR = 0x03
    HEADER_ERROR       = 0x04   # Triggers heavily if authentication token mismatches

class NavState(IntEnum):
    NONE       = 0
    WAITING    = 1
    MOVING     = 2
    PAUSED     = 3
    DONE       = 4
    FAILED     = 5
    TERMINATED = 6

class UpperActStat(IntEnum):
    IDLE    =  0
    WORKING =  1
    DONE    =  2
    FAIL    = -1   # Casts to 0xFF via U8 conversion on layout wire

# ─── Helpers and Constants ────────────────────────────────────────────────
def decode_uppr_act_cmd(raw_u32: int) -> tuple[int, int]:
    """Decodes packed U32 token into (action_id, timeout_seconds)."""
    action  = raw_u32 & 0xFF
    timeout = raw_u32 >> 8
    return action, timeout

_VAR_UPPR_ACT_STAT = b"UPPR_ACT_STAT\x00\x00\x00"     # 16 bytes padded
_VAR_UPPR_ACT_CMD  = b"UPPR_ACT_CMD\x00\x00\x00\x00"  # 16 bytes padded
VAR_PAYLOAD_SIZE   = 16 + 256                         # 272 bytes (16B name + 256B buffer)

@dataclass
class NavigationStatus:
    state: NavState
    target_point_id: int
    raw_exec_code: int

@dataclass
class RobotStatus:
    x_m: float
    y_m: float
    theta_rad: float
    battery_ratio: float
    is_blocked: int
    is_charging: bool
    mode_auto: bool
    linear_velocity: float
    angular_velocity: float
    work_status: NavState
    localization_status: int
    confidence: float


# ─── UDP Request/Response Multiplexer Matching Protocol ──────────────────────
class _UdpProtocol(asyncio.DatagramProtocol):
    def __init__(self):
        self._transport: Optional[asyncio.DatagramTransport] = None
        self._pending: dict[int, asyncio.Future] = {}

    def connection_made(self, transport):
        self._transport = transport

    def datagram_received(self, data: bytes, addr):
        if len(data) < HEADER_SIZE: return
        (auth, ver, msgtype, seq, svc, cmd, exec_code,
         _r1, datalen, _r2) = struct.unpack(_HDR_FMT, data[:HEADER_SIZE])
        payload = data[HEADER_SIZE : HEADER_SIZE + datalen]
        
        fut = self._pending.pop(seq, None)
        if fut and not fut.done():
            fut.set_result((exec_code, int(cmd), payload))

    def error_received(self, exc):
        logger.error(f"Socket infrastructure error received: {exc}")

    def connection_lost(self, exc):
        for f in self._pending.values():
            if not f.done():
                f.set_exception(HillsUdpError(f"Network transport disconnected: {exc}"))
        self._pending.clear()

    def send_and_expect(self, frame: bytes, seq: int) -> asyncio.Future:
        fut: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending[seq] = fut
        if self._transport:
            self._transport.sendto(frame)
        return fut

    def cancel(self, seq: int):
        self._pending.pop(seq, None)


class HillsUdpError(Exception):
    pass


# ─── Common Base Client ───────────────────────────────────────────────────
class _HillsBaseClient:
    def __init__(self, host: str, port: int, auth_code: bytes,
                 timeout: float = 0.3, retries: int = 3):
        if len(auth_code) != 16:
            raise ValueError("Authentication token length must be exactly 16 bytes")
        self._host = host
        self._port = port
        self._auth = auth_code
        self._timeout = timeout
        self._retries = retries
        self._seq = 0
        self._transport: Optional[asyncio.DatagramTransport] = None
        self._proto: Optional[_UdpProtocol] = None

    @property
    def is_connected(self) -> bool:
        return self._transport is not None

    def _next_seq(self) -> int:
        self._seq = (self._seq + 1) % 0x10000
        return self._seq

    def _make_frame(self, command: Command, data: bytes, seq: int) -> bytes:
        hdr = struct.pack(_HDR_FMT,
            self._auth, VERSION, REQ, seq,
            SERVICE_CODE, int(command),
            0x00, 0x00, len(data), b"\x00\x00")
        return hdr + data

    async def connect(self):
        loop = asyncio.get_event_loop()
        self._transport, self._proto = await loop.create_datagram_endpoint(
            _UdpProtocol, remote_addr=(self._host, self._port))
        logger.info(f"Connected to Hills UDP endpoint -> {self._host}:{self._port}")

    async def close(self):
        if self._transport:
            self._transport.close()
        self._transport = None
        self._proto = None

    async def _request(self, command: Command, data: bytes = b"") -> tuple[int, bytes]:
        if not self._proto:
            raise HillsUdpError("Transport channel is disconnected")
        last_exc = None
        for attempt in range(1, self._retries + 1):
            seq = self._next_seq()
            frame = self._make_frame(command, data, seq)
            fut = self._proto.send_and_expect(frame, seq)
            try:
                exec_code, _, payload = await asyncio.wait_for(fut, self._timeout)
                return exec_code, payload
            except asyncio.TimeoutError:
                self._proto.cancel(seq)
                last_exc = HillsUdpError(
                    f"Frame {command.name} timeout drop (Attempt {attempt}/{self._retries})")
                logger.warning(str(last_exc))
        raise last_exc or HillsUdpError("UDP Request execution transaction failure")


# ─── Status Client (Port 17804) ───────────────────────────────────────────
class HillsStatusClient(_HillsBaseClient):
    """Handles 0x1D Navigation Status / 0x17 Robot Telemetry Queries via Port 17804."""

    async def get_nav_status(self) -> NavigationStatus:
        exec_code, payload = await self._request(Command.NAV_STATUS)
        if exec_code != ExecCode.SUCCESS or len(payload) < 6:
            return NavigationStatus(NavState.NONE, 0, exec_code)
        state = payload[0]
        target_id = struct.unpack_from("<H", payload, 0x04)[0]
        return NavigationStatus(NavState(state), target_id, exec_code)

    async def get_robot_status(self) -> Optional[RobotStatus]:
        exec_code, payload = await self._request(Command.ROBOT_STATUS)
        if exec_code != ExecCode.SUCCESS or len(payload) < 0xB9:
            logger.warning(f"0x17 Robot status query transaction rejected. ExecCode: 0x{exec_code:02X}")
            return None
        d = lambda fmt, off: struct.unpack_from(fmt, payload, off)[0]
        return RobotStatus(
            x_m                 = d("<d", 0x08),
            y_m                 = d("<d", 0x10),
            theta_rad           = d("<d", 0x18),
            battery_ratio       = d("<d", 0x20),
            is_blocked          = payload[0x28],
            is_charging         = bool(payload[0x29]),
            mode_auto           = bool(payload[0x2A]),
            linear_velocity     = d("<d", 0x30),
            angular_velocity    = d("<d", 0x38),
            work_status         = NavState(payload[0x50]),
            localization_status = payload[0x70],
            confidence          = d("<f", 0xB8),
        )


# ─── Variable Manipulation Client (Port 17800) ───────────────────────────────────
class HillsVarClient(_HillsBaseClient):
    """Handles Handshake Operations: UPPR_ACT_CMD Reads / UPPR_ACT_STAT Writes via Port 17800."""

    async def read_uppr_act_cmd(self) -> tuple[int, int]:
        """Reads UPPR_ACT_CMD variable and yields (action_id, timeout_sec)."""
        req_data = _VAR_UPPR_ACT_CMD
        exec_code, payload = await self._request(Command.VAR_READ, req_data)
        if exec_code != ExecCode.SUCCESS or len(payload) < 0x14:
            return 0, 0
        raw_u32 = struct.unpack_from("<I", payload, 0x10)[0]
        return decode_uppr_act_cmd(raw_u32)

    async def write_uppr_act_stat(self, stat: UpperActStat) -> int:
        """Writes state into UPPR_ACT_STAT mapping block. Yields system execution response code."""
        val = stat.value & 0xFF
        data = bytearray(VAR_PAYLOAD_SIZE)
        data[0x00:0x10] = _VAR_UPPR_ACT_STAT
        data[0x10] = val
        exec_code, _ = await self._request(Command.VAR_WRITE, bytes(data))
        return exec_code

    async def stat_working(self) -> int: return await self.write_uppr_act_stat(UpperActStat.WORKING)
    async def stat_done(self) -> int:    return await self.write_uppr_act_stat(UpperActStat.DONE)
    async def stat_fail(self) -> int:    return await self.write_uppr_act_stat(UpperActStat.FAIL)
    async def stat_idle(self) -> int:    return await self.write_uppr_act_stat(UpperActStat.IDLE)


# ─── Unified Control Bridge ─────────────────────────────────────────────────
class HillsUdpBridge:
    """Consolidated Bridge Pattern managing Status(17804) and Var(17800) components smoothly."""

    def __init__(self, host: str, auth_code: bytes,
                 status_port: int = 17804, var_port: int = 17800,
                 poll_interval_sec: float = 0.1): 
        self.status = HillsStatusClient(host, status_port, auth_code)
        self.var    = HillsVarClient(host, var_port, auth_code)
        self.poll_interval_sec = poll_interval_sec
        self._poll_task: Optional[asyncio.Task] = None
        self._cmd_poll_task: Optional[asyncio.Task] = None

    async def connect(self):
        await self.status.connect()
        await self.var.connect()

    async def close(self):
        self.stop_polling()
        self.stop_cmd_polling()
        await self.status.close()
        await self.var.close()

    # ── High Frequency Status Polling Loop (Port 17804) ──────────────────────
    async def start_status_polling(self, interval_sec: float, on_status: Callable) -> None:
        """Executes infinite rolling poll sequence fetching 0x1D & 0x17 payloads at high frequency."""
        if self._poll_task: return
        
        async def _loop():
            while True:
                try:
                    # 1. 0x1D 내비게이션 상태 조회 및 시각화 로그 출력
                    nav = await self.status.get_nav_status()
                    logger.info(f"{CLR_TX}[TX/RX Poll]{CLR_RST} Query sent -> {CLR_HIGHLIGHT}NAV_STATUS (0x1D){CLR_RST}")
                    
                    # 2. 0x17 로봇 운용 상태 조회 및 시각화 로그 출력
                    robot = await self.status.get_robot_status()
                    logger.info(f"{CLR_TX}[TX/RX Poll]{CLR_RST} Query sent -> {CLR_HIGHLIGHT}ROBOT_STATUS (0x17){CLR_RST}")
                    
                    result = on_status(nav, robot)
                    if asyncio.iscoroutine(result):
                        await result
                except HillsUdpError as e:
                    logger.warning(f"Telemetry Status engine loop exception encountered: {e}")
                except Exception as ex:
                    logger.error(f"Critical telemetry parsing fault: {ex}")
                
                await asyncio.sleep(interval_sec)
                
        self._poll_task = asyncio.create_task(_loop())

    def stop_polling(self):
        if self._poll_task:
            self._poll_task.cancel()
            self._poll_task = None

    # ── Handshake Action Command Polling Loop (Port 17800) ───────────────────
    async def start_cmd_polling(self, interval_sec: float, on_cmd: Callable) -> None:
        """Polls UPPR_ACT_CMD and evaluates rising edge trigger transactions."""
        if self._cmd_poll_task: return
        
        async def _loop():
            prev_action = 0
            while True:
                try:
                    action, timeout = await self.var.read_uppr_act_cmd()
                    # Edge Trigger Evaluation Rule
                    if action > 0 and action != prev_action:
                        logger.info(f"{CLR_RX}[Edge Detected]{CLR_RST} New Action Action ID: {CLR_HIGHLIGHT}{action}{CLR_RST}")
                        result = on_cmd(action, timeout)
                        if asyncio.iscoroutine(result):
                            await result
                    prev_action = action
                except HillsUdpError as e:
                    logger.warning(f"Action command parsing engine exception encountered: {e}")
                
                await asyncio.sleep(interval_sec)
                
        self._cmd_poll_task = asyncio.create_task(_loop())

    def stop_cmd_polling(self):
        if self._cmd_poll_task:
            self._cmd_poll_task.cancel()
            self._cmd_poll_task = None