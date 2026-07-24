"""Length-Prefixed Framing 헬퍼.

AMMR 프로토콜은 고정 길이 Header(24/28byte) 안에 payload_length 필드를 갖고 있으므로,
수신 측은 "헤더 고정 크기 먼저 읽기 -> payload_length 만큼 추가로 읽기" 순서로
프레임 경계를 식별한다 (별도의 length-prefix 바이트가 헤더 앞에 더 붙는 것은 아님).

이 모듈은 두 가지 사용 패턴을 모두 지원한다.
  1) asyncio 기반 스트림(asyncio.StreamReader/Writer) - TCP 클라이언트/서버 공용
  2) 콜백 기반 바이트 누적 버퍼(FrameAssembler) - 동기 소켓이나 직렬화된 바이트 청크를
     다루는 환경(UDP는 메시지 경계가 이미 보장되므로 보통 필요 없음)
"""

from __future__ import annotations

import asyncio
from typing import List, Tuple

from .constants import HEADER_SIZE
from .exceptions import ConnectionLostError, HeaderDecodeError
from .header import MessageHeader


# =========================================================================
# asyncio 기반 (TCP 스트림)
# =========================================================================
async def read_frame(reader: asyncio.StreamReader) -> bytes:
    """asyncio.StreamReader 에서 완전한 프레임 1건(헤더+페이로드)을 읽어 반환한다.

    연결이 끊기면 ConnectionLostError 를 던진다.
    """
    try:
        header_bytes = await reader.readexactly(HEADER_SIZE)
    except asyncio.IncompleteReadError as exc:
        raise ConnectionLostError("Connection terminated while receiving header") from exc

    header = MessageHeader.unpack(header_bytes)

    if header.payload_length == 0:
        return header_bytes

    try:
        payload_bytes = await reader.readexactly(header.payload_length)
    except asyncio.IncompleteReadError as exc:
        raise ConnectionLostError("Terminate connection while receiving payload") from exc

    return header_bytes + payload_bytes


def write_frame(writer: asyncio.StreamWriter, frame: bytes) -> None:
    """asyncio.StreamWriter 에 프레임을 쓴다 (drain 은 호출 측에서 await)."""
    writer.write(frame)


# =========================================================================
# 동기 / 버퍼 누적 방식 (콜백 기반)
# =========================================================================
class FrameAssembler:
    """바이트 청크를 순서대로 feed() 하면 완성된 프레임들을 추출해주는 누적기.

    동기 소켓(recv) 루프나, 테스트에서 임의 크기로 쪼개진 바이트를 다룰 때 사용.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> List[bytes]:
        """새 바이트를 버퍼에 추가하고, 완성된 프레임들의 리스트를 반환한다."""
        self._buffer.extend(data)
        frames: List[bytes] = []

        while True:
            frame = self._try_extract_one()
            if frame is None:
                break
            frames.append(frame)

        return frames

    def _try_extract_one(self) -> bytes | None:
        if len(self._buffer) < HEADER_SIZE:
            return None

        try:
            header = MessageHeader.unpack(bytes(self._buffer[:HEADER_SIZE]))
        except HeaderDecodeError:
            return None

        total_len = HEADER_SIZE + header.payload_length
        if len(self._buffer) < total_len:
            return None

        frame = bytes(self._buffer[:total_len])
        del self._buffer[:total_len]
        return frame

    def reset(self) -> None:
        self._buffer.clear()
