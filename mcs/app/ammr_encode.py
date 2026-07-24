"""MCS -> AMMR client TX payload 인코더 (0x1C 로봇팔 방향).

ammr_client 쪽 handlers/arm/protocol_mapping.py 의 decode_* 함수와 바이트
레이아웃이 정확히 대칭이어야 한다. 페이로드 형식은 message_ids.py 주석에
명시된 struct 포맷을 그대로 따른다.
"""
from __future__ import annotations

import struct


def encode_gripper_open() -> bytes:
    """GRIPPER_OPEN(0x0201) — 명세에 상세 페이로드 없음(빈 payload)."""
    return b""


def encode_gripper_close() -> bytes:
    """GRIPPER_CLOSE(0x0202) — 명세에 상세 페이로드 없음(빈 payload)."""
    return b""


def encode_gripper_set_position(position: float, speed: float) -> bytes:
    """GRIPPER_SET_POSITION(0x0204) — position(f32) + speed(f32), 8 byte."""
    return struct.pack("<ff", position, speed)


# TASK_CMD 값 규약 (Hills AMR컨트롤러 v1.2 §6.3.11 과 동일 표기)
TASK_CMD_START = 0
TASK_CMD_STOP = 1
TASK_CMD_PAUSE = 2
TASK_CMD_RESUME = 3


def encode_task_command(cmd: int) -> bytes:
    """TASK_COMMAND(0x0401) — cmd(u8, 0=START/1=STOP/2=PAUSE/3=RESUME), 1 byte."""
    return struct.pack("<B", cmd & 0xFF)


def encode_move_to_pose(x: float, y: float, z: float,
                         roll: float, pitch: float, yaw: float, speed: float) -> bytes:
    """MOVE_TO_POSE(0x0405) — x,y,z,roll,pitch,yaw,speed (7×f32), 28 byte.
    문서(v0.4 §5.3.4)상 이름은 MOVE_TO_TARGET 이나, 코드(message_ids.py)는
    MOVE_TO_POSE 로 구현돼 있음 — 향후 명칭 통일 필요(별도 논의 사항)."""
    return struct.pack("<fffffff", x, y, z, roll, pitch, yaw, speed)


def encode_version_request() -> bytes:
    """VERSION_REQUEST(0x0101) — 빈 payload."""
    return b""
