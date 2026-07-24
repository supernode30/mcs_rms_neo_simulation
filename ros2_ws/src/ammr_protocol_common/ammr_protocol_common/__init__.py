"""AMMR 프로토콜 공용 라이브러리.

MCS <-> AMMR client (0x1A/0x1B/0x1C) 간에 오가는 메시지의 헤더/코덱/식별자를 정의한다.
MCS 쪽 AMMR 서버와 AMMR client 양쪽에서 동일한 패키지를 import 해서 사용한다.
"""
from .codec import decode_message, encode_message
from .constants import HEADER_SIZE, PROTOCOL_VERSION, SOF, USE_CHECKSUM
from .exceptions import (
    AmmrProtocolError,
    ChecksumMismatchError,
    ConnectionLostError,
    HeaderDecodeError,
    InvalidSofError,
    PayloadSizeError,
)
from .framing import FrameAssembler, read_frame, write_frame
from .header import MessageHeader
from .identifiers import (
    AmrCategory,
    ArmCategory,
    MainControllerCategory,
    ObjectId,
)

__all__ = [
    "decode_message",
    "encode_message",
    "HEADER_SIZE",
    "PROTOCOL_VERSION",
    "SOF",
    "USE_CHECKSUM",
    "AmmrProtocolError",
    "ChecksumMismatchError",
    "ConnectionLostError",
    "HeaderDecodeError",
    "InvalidSofError",
    "PayloadSizeError",
    "FrameAssembler",
    "read_frame",
    "write_frame",
    "MessageHeader",
    "ObjectId",
    "AmrCategory",
    "ArmCategory",
    "MainControllerCategory",
]
