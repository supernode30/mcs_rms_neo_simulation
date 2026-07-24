"""Object 0x1A (Main Controller) payload 인코딩/디코딩.

주의: MCS_AMMR_프로토콜 명세서에는 0x1A TASK/CONFIG 메시지의 payload 바이트 레이아웃이
상세히 기재되어 있지 않다(0x1B/0x1C 와 달리 msg_id 만 확정됨). 아래는 최소 동작을 위한
가정 스키마이며, 실제 명세가 확정되면 이 파일만 교체하면 되도록 인코딩 로직을 한 곳에
모아뒀다.
"""
from __future__ import annotations

import struct

PARAM_NAME_SIZE = 16


# ---- TX (MCS -> Main Controller) ------------------------------------------
def decode_task_start(payload: bytes) -> dict:
    task_id = struct.unpack_from("<I", payload, 0)[0] if len(payload) >= 4 else 0
    return {"task_id": task_id}


def decode_set_parameter(payload: bytes) -> dict:
    name = payload[:PARAM_NAME_SIZE].rstrip(b"\x00").decode(errors="replace")
    value = struct.unpack_from("<f", payload, PARAM_NAME_SIZE)[0] if len(payload) >= PARAM_NAME_SIZE + 4 else 0.0
    return {"name": name, "value": value}


def decode_get_parameter(payload: bytes) -> dict:
    name = payload[:PARAM_NAME_SIZE].rstrip(b"\x00").decode(errors="replace")
    return {"name": name}


# ---- RX (Main Controller -> MCS) -------------------------------------------
def encode_task_status(status: int) -> bytes:
    return struct.pack("<B", status & 0xFF)


def encode_task_result(result: int, task_id: int) -> bytes:
    return struct.pack("<BI", result & 0xFF, task_id & 0xFFFFFFFF)


def encode_parameter_value(name: str, value: float) -> bytes:
    name_b = name.encode()[:PARAM_NAME_SIZE].ljust(PARAM_NAME_SIZE, b"\x00")
    return name_b + struct.pack("<f", value)


def encode_bool_result(ok: bool) -> bytes:
    return struct.pack("<B", 1 if ok else 0)
