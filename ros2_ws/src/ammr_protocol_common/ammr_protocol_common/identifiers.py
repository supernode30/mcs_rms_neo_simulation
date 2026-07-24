"""object / category 식별자 체계.

v02 업데이트 기준 (MCS_AMMR_프로토콜_명세서_v02):
- Object 정의 동일 (0x1A/0x1B/0x1C)
- 0x1C (ARM) category/msg_id 전체 확정됨
"""
from enum import IntEnum


class ObjectId(IntEnum):
    MAIN_CONTROLLER = 0x1A
    AMR             = 0x1B
    ARM             = 0x1C


class MainControllerCategory(IntEnum):
    SYSTEM     = 0x01
    TASK       = 0x02   # 명세서 v02 에서 NAVIGATION→TASK 로 명칭 변경
    CONFIG     = 0x03


class AmrCategory(IntEnum):
    SYSTEM       = 0x01
    NAVIGATION   = 0x02
    ROBOT_STATUS = 0x03
    BATTERY      = 0x04
    SAFETY       = 0x05


class ArmCategory(IntEnum):
    SYSTEM     = 0x01
    GRIPPER    = 0x02
    ARM_STATUS = 0x03
    TASK       = 0x04
    SAFETY     = 0x05
