"""헤더 + 페이로드 전체 프레임의 인코딩/디코딩."""

from __future__ import annotations

import zlib
from typing import Tuple

from .constants import HEADER_SIZE, MAX_PAYLOAD_SIZE, USE_CHECKSUM
from .exceptions import ChecksumMismatchError, PayloadSizeError
from .header import MessageHeader


def _crc32(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def encode_message(
    object_id: int,
    category: int,
    msg_id: int,
    seq_num: int,
    payload: bytes = b"",
    robot_id: int = 0,
) -> bytes:
    """메시지 1건을 (헤더+페이로드) 바이트열로 직렬화한다.

    그대로 socket.sendall() 에 넘기면 되는 완성된 프레임을 반환한다.
    """
    if len(payload) > MAX_PAYLOAD_SIZE:
        raise PayloadSizeError(f"payload 가 너무 큽니다: {len(payload)} bytes")

    checksum = _crc32(payload) if USE_CHECKSUM else 0

    header = MessageHeader(
        object_id=object_id,
        category=category,
        msg_id=msg_id,
        payload_length=len(payload),
        seq_num=seq_num,
        robot_id=robot_id,
        checksum=checksum,
    )
    return header.pack() + payload


def decode_message(raw: bytes) -> Tuple[MessageHeader, bytes]:
    """프레임 전체(헤더+페이로드) 바이트열을 (header, payload) 로 역직렬화한다.

    스트림에서 잘라낸 정확히 한 건의 프레임을 받는다고 가정한다.
    (스트림 경계 처리는 framing.py 의 역할)
    """
    header = MessageHeader.unpack(raw)
    payload = raw[HEADER_SIZE : HEADER_SIZE + header.payload_length]

    if len(payload) != header.payload_length:
        raise PayloadSizeError(
            f"payload 길이 불일치: header={header.payload_length}, 실제={len(payload)}"
        )

    if USE_CHECKSUM and header.checksum != 0:
        actual = _crc32(payload)
        if actual != header.checksum:
            raise ChecksumMismatchError(
                f"CRC32 불일치: header=0x{header.checksum:08X}, 실제=0x{actual:08X}"
            )

    return header, payload
