"""AMMR 프로토콜 고정 상수.

문서: 메인 제어기 ↔ MCS 통신 AMMR 프로토콜 명세서 v0.1
- Header 총 크기: 24 byte (checksum[CRC32] 포함 시 28 byte)
- 이 구현체는 checksum 필드를 항상 포함한 28byte 헤더를 표준으로 사용한다.
  (명세서 상 checksum 은 '선택'이지만, 다중 로봇 통신 신뢰성을 위해 본 구현에서는
  항상 포함하도록 고정한다. 필요 시 USE_CHECKSUM=False 로 끌 수 있다.)
"""

import struct

# ---- 고정값 -----------------------------------------------------------
SOF: int = 0xA9                # 메시지 시작 식별 바이트
PROTOCOL_VERSION: int = 0x01   # 프로토콜 버전

# checksum 필드 포함 여부 (False 로 두면 24byte 헤더, checksum 필드는 0으로 채움)
USE_CHECKSUM: bool = True

# ---- 헤더 struct 포맷 ---------------------------------------------------
# < : little-endian, padding 없음
# B  sof
# B  version
# B  robot_id
# B  object
# B  category
# H  msg_id          (2B)
# I  payload_length  (4B)
# I  seq_num         (4B)
# Q  timestamp       (8B, unix epoch ms)
# I  checksum        (4B, CRC32 of payload)
HEADER_STRUCT_FORMAT = "<BBBBBHIIQI"
HEADER_SIZE = struct.calcsize(HEADER_STRUCT_FORMAT)  # 28

MAX_PAYLOAD_SIZE = 4 * 1024 * 1024  # 4MB 안전장치 (스펙엔 상한 없으나 framing 방어용)
