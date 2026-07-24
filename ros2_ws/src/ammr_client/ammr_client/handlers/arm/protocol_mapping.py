"""Object 0x1C (Arm) payload 인코딩/디코딩.

message_ids.py 주석에 명시된 바이트 레이아웃을 그대로 struct 포맷으로 옮긴 것.
GRIPPER_OPEN/CLOSE, TASK_COMMAND 트리거류와 GRIPPER_STATUS 는 명세에 상세
페이로드가 없어 최소 스키마로 가정했다(주석 표시).
"""
from __future__ import annotations

import struct

# ---- TX (MCS -> Arm) --------------------------------------------------------
def decode_gripper_set_position(payload: bytes) -> dict:
    position, speed = struct.unpack_from("<ff", payload, 0)
    return {"position": position, "speed": speed}


def decode_task_command(payload: bytes) -> dict:
    cmd = payload[0] if payload else 0
    return {"cmd": cmd}


def decode_move_to_pose(payload: bytes) -> dict:
    x, y, z, roll, pitch, yaw, speed = struct.unpack_from("<fffffff", payload, 0)
    return {"x": x, "y": y, "z": z, "roll": roll, "pitch": pitch, "yaw": yaw, "speed": speed}


# ---- RX (Arm -> MCS) ---------------------------------------------------------
def encode_gripper_status(position: float, grip_state: int) -> bytes:
    """가정 스키마: position(f32) + grip_state(u8) — 명세에 상세 미기재."""
    return struct.pack("<fB", position, grip_state & 0xFF)


def encode_station(station: int) -> bytes:
    """1=IN / 2=OUT / 3=WB1 / 4=WB2."""
    return struct.pack("<B", station & 0xFF)


def encode_joint_torques(torques: list[float]) -> bytes:
    buf = struct.pack("<B", len(torques) & 0xFF)
    for t in torques:
        buf += struct.pack("<f", t)
    return buf


def encode_end_effector_pose(x: float, y: float, z: float, roll: float, pitch: float, yaw: float) -> bytes:
    return struct.pack("<ffffff", x, y, z, roll, pitch, yaw)


def encode_task_status(status: int) -> bytes:
    return struct.pack("<B", status & 0xFF)


def encode_collision_status(detected: bool, joint_index: int) -> bytes:
    return struct.pack("<BB", 1 if detected else 0, joint_index & 0xFF)


def encode_emergency_stop(e_stop: bool) -> bytes:
    return struct.pack("<B", 1 if e_stop else 0)


def encode_error_status(error_code: int) -> bytes:
    return struct.pack("<I", error_code & 0xFFFFFFFF)


def encode_joint_limit_status(joint_indices: list[int]) -> bytes:
    buf = struct.pack("<B", len(joint_indices) & 0xFF)
    for idx in joint_indices:
        buf += struct.pack("<B", idx & 0xFF)
    return buf
