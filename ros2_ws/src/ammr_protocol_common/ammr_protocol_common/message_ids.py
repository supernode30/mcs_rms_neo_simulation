"""Object / Category 별 msg_id 상수.

기준: MCS_AMMR_프로토콜_명세서_v02 (2026-06-26)
Hills AMR 컨트롤러 API v1.2 (2026-06-30) 변경사항 반영:
  - 0x1B NAVIGATION TX (TARGET_POSE, MOVE_CANCEL, MOVE_PAUSE, MOVE_RESUME) 는
    MCS <-> RMS API 로 이동했으므로 AMMR 프로토콜에서는 *참조 주석만* 남기고 실제 사용 안 함.
  - 0x1C (ARM) 전체 msg_id 확정 반영.
  - 변수 핸드셰이크(UPPR_ACT_CMD/STAT)는 Hills UDP 포트 17800 에서 직접 처리하며
    AMMR 프로토콜 msg_id 로 별도 노출하지 않음.
"""
from .identifiers import (
    AmrCategory, ArmCategory, MainControllerCategory,
)

# =========================================================================
# Object 0x1A : Main Controller
# =========================================================================
class MainControllerSystem:
    CATEGORY = MainControllerCategory.SYSTEM
    # TX (MCS → Main Controller)
    HEARTBEAT         = 0x0101
    RECONNECT_REQUEST = 0x0102
    # RX (Main Controller → MCS)
    HEARTBEAT_ACK     = 0x0181
    RECONNECT_ACK     = 0x0182


class MainControllerTask:
    CATEGORY = MainControllerCategory.TASK
    # TX
    TASK_START  = 0x0201
    TASK_STOP   = 0x0202
    TASK_PAUSE  = 0x0205
    TASK_RESUME = 0x0206
    # RX
    TASK_STATUS = 0x0281
    TASK_RESULT = 0x0282


class MainControllerConfig:
    CATEGORY = MainControllerCategory.CONFIG
    # TX
    SET_PARAMETER  = 0x0301
    GET_PARAMETER  = 0x0302
    SAVE_PARAMETER = 0x0303
    # RX
    PARAMETER_VALUE      = 0x0381
    SET_PARAMETER_RESULT = 0x0382
    SAVE_PARAMETER_RESULT= 0x0383


# =========================================================================
# Object 0x1B : AMR
# NOTE: 이동 제어 TX (TARGET_POSE 0x0201 ~ MOVE_RESUME 0x0204) 는
#       MCS <-> RMS API 에서 처리. AMMR 프로토콜에서 사용 안 함.
# =========================================================================
class AmrSystem:
    CATEGORY = AmrCategory.SYSTEM
    # TX
    VERSION_REQUEST = 0x0101
    # RX
    VERSION_INFO = 0x0181
    HEARTBEAT    = 0x0182


class AmrNavigation:
    CATEGORY = AmrCategory.NAVIGATION
    # TX — 아래 4개는 *RMS 경유*이므로 AMMR 프로토콜에서 사용 안 함 (참조용 주석)
    # TARGET_POSE  = 0x0201  # → MCS<->RMS
    # MOVE_CANCEL  = 0x0202  # → MCS<->RMS
    # MOVE_PAUSE   = 0x0203  # → MCS<->RMS
    # MOVE_RESUME  = 0x0204  # → MCS<->RMS

    # RX (AMR → MCS, 메인 제어기가 폴링 후 상향 보고)
    POSE_UPDATE       = 0x0281   # payload: x(f32), y(f32), yaw(f32) — 12 byte
    NAVIGATION_STATUS = 0x0282   # payload: status(u8) — 1 byte
    TARGET_NODE       = 0x0283   # payload: node_id(u32) — 4 byte  [RMS 참고용]
    PASSED_NODE_LIST  = 0x0284   # payload: count(u16) + node_id[] [RMS 참고용]
    REMAIN_NODE_LIST  = 0x0285   # payload: count(u16) + node_id[] [RMS 참고용]
    PLANNED_PATH      = 0x0286   # payload: count(u16) + [x(f32),y(f32)]*count
    # ↑ 신규(v0.5): Nav2 /plan(nav_msgs/msg/Path) 을 그대로 실어나른다.
    #   Hills UDP(0x1D/0x17)는 고정 바이너리 포맷이라 가변 길이 경로를 못 담으므로,
    #   v_amr 이 별도 HTTP(GET /status/plan)로 노출한 것을 ammr_client 가 폴링해서
    #   이 AMMR 메시지로 감싸 MCS 로 올린다. 좌표는 map(world) 프레임 그대로.


class AmrRobotStatus:
    CATEGORY = AmrCategory.ROBOT_STATUS
    # RX only
    LINEAR_VELOCITY        = 0x0381  # payload: lin_vel(f32) + ang_vel(f32) — 8 byte
    ANGULAR_VELOCITY       = 0x0382  # (LINEAR_VELOCITY 와 같은 프레임에 포함 가능)
    WORK_STATUS            = 0x0383  # payload: status(u8) — 1 byte
    ROBOT_MODE             = 0x0384  # payload: mode(u8) — 1 byte
    LOCALIZATION_STATUS    = 0x0385  # payload: status(u8) — 1 byte
    LOCALIZATION_CONFIDENCE= 0x0386  # payload: confidence(f32) — 4 byte


class AmrBattery:
    CATEGORY = AmrCategory.BATTERY
    # RX only
    BATTERY_STATUS  = 0x0481  # payload: battery_level(f32, %) — 4 byte
    CHARGING_STATUS = 0x0482  # payload: charging(u8) — 1 byte


class AmrSafety:
    CATEGORY = AmrCategory.SAFETY
    # RX only
    OBSTACLE_STATUS = 0x0581  # payload: detected(u8) — 1 byte
    EMERGENCY_STOP  = 0x0582  # payload: e_stop(u8) — 1 byte
    ERROR_STATUS    = 0x0583  # payload: error_code(u32) — 4 byte


# =========================================================================
# Object 0x1C : Robot Arm (v02 에서 전체 확정)
# =========================================================================
class ArmSystem:
    CATEGORY = ArmCategory.SYSTEM
    # TX
    VERSION_REQUEST = 0x0101
    # RX
    VERSION_INFO = 0x0181
    HEARTBEAT    = 0x0182


class ArmGripper:
    CATEGORY = ArmCategory.GRIPPER
    # TX
    GRIPPER_OPEN         = 0x0201
    GRIPPER_CLOSE        = 0x0202
    GRIPPER_SET_POSITION = 0x0204  # payload: position(f32), speed(f32) — 8 byte
    # RX
    GRIPPER_STATUS = 0x0281


class ArmStatus:
    CATEGORY = ArmCategory.ARM_STATUS
    # RX only
    CURRENT_STATION = 0x0381  # payload: station(u8) — 1 byte (1=IN/2=OUT/3=WB1/4=WB2)
    TARGET_STATION  = 0x0382
    JOINT_TORQUES   = 0x0383  # payload: count(u8) + torques[](f32)
    END_EFFECTOR_POSE = 0x0384  # payload: x,y,z,roll,pitch,yaw (6×f32) — 24 byte


class ArmTask:
    CATEGORY = ArmCategory.TASK
    # TX
    TASK_COMMAND = 0x0401  # payload: cmd(u8, START/STOP/PAUSE/RESUME) — 1 byte
    MOVE_TO_POSE = 0x0405  # payload: x,y,z,roll,pitch,yaw,speed (7×f32) — 28 byte
    # RX
    TASK_STATUS  = 0x0481  # payload: status(u8) — 1 byte


class ArmSafety:
    CATEGORY = ArmCategory.SAFETY
    # RX only
    COLLISION_STATUS  = 0x0581  # payload: detected(u8) + joint_index(u8) — 2 byte
    EMERGENCY_STOP    = 0x0582  # payload: e_stop(u8) — 1 byte
    ERROR_STATUS      = 0x0583  # payload: error_code(u32) — 4 byte
    JOINT_LIMIT_STATUS= 0x0584  # payload: count(u8) + joint_indices[]
