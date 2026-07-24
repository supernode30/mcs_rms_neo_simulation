"""MessageHeader: AMMR 프로토콜 24/28byte 헤더의 pack/unpack."""

from __future__ import annotations

import struct
import time
from dataclasses import dataclass

from .constants import HEADER_SIZE, HEADER_STRUCT_FORMAT, PROTOCOL_VERSION, SOF
from .exceptions import HeaderDecodeError, InvalidSofError


@dataclass
class MessageHeader:
    object_id: int
    category: int
    msg_id: int
    payload_length: int
    seq_num: int
    robot_id: int = 0
    version: int = PROTOCOL_VERSION
    sof: int = SOF
    timestamp_ms: int = 0
    checksum: int = 0

    def __post_init__(self) -> None:
        if self.timestamp_ms == 0:
            self.timestamp_ms = int(time.time() * 1000)

    # ------------------------------------------------------------------
    def pack(self) -> bytes:
        return struct.pack(
            HEADER_STRUCT_FORMAT,
            self.sof,
            self.version,
            self.robot_id,
            self.object_id,
            self.category,
            self.msg_id,
            self.payload_length,
            self.seq_num,
            self.timestamp_ms,
            self.checksum,
        )

    @classmethod
    def unpack(cls, raw: bytes) -> "MessageHeader":
        if len(raw) < HEADER_SIZE:
            raise HeaderDecodeError(
                f"header 길이 부족: {len(raw)} bytes (필요: {HEADER_SIZE})"
            )
        (
            sof,
            version,
            robot_id,
            object_id,
            category,
            msg_id,
            payload_length,
            seq_num,
            timestamp_ms,
            checksum,
        ) = struct.unpack(HEADER_STRUCT_FORMAT, raw[:HEADER_SIZE])

        if sof != SOF:
            raise InvalidSofError(f"잘못된 SOF: 0x{sof:02X} (기대값: 0x{SOF:02X})")

        return cls(
            sof=sof,
            version=version,
            robot_id=robot_id,
            object_id=object_id,
            category=category,
            msg_id=msg_id,
            payload_length=payload_length,
            seq_num=seq_num,
            timestamp_ms=timestamp_ms,
            checksum=checksum,
        )

    def __repr__(self) -> str:  # 로그 가독성용
        return (
            f"MessageHeader(object=0x{self.object_id:02X}, robot_id={self.robot_id}, "
            f"category=0x{self.category:02X}, msg_id=0x{self.msg_id:04X}, "
            f"len={self.payload_length}, seq={self.seq_num})"
        )
