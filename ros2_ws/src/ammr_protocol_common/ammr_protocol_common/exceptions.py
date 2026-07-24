class AmmrProtocolError(Exception):
    """AMMR 프로토콜 관련 최상위 예외."""


class InvalidSofError(AmmrProtocolError):
    """SOF 바이트가 0xA9 가 아닐 때."""


class HeaderDecodeError(AmmrProtocolError):
    """헤더 바이트 수가 부족하거나 파싱 실패."""


class PayloadSizeError(AmmrProtocolError):
    """payload_length 가 비정상적으로 크거나 음수일 때."""


class ChecksumMismatchError(AmmrProtocolError):
    """CRC32 checksum 불일치."""


class ConnectionLostError(AmmrProtocolError):
    """전송 계층(TCP/UDP) 연결이 끊어졌을 때 framing 레이어에서 발생."""
