"""AMMR 프레임 payload 디코더 (MCS 수신측).

ammr_client 가 보내는 각 object(0x1A/0x1B/0x1C)의 RX 메시지 payload 를
사람이 읽을 수 있는 dict 로 변환한다. ammr_client 쪽 handlers/*/protocol_mapping.py
의 encode_* 함수와 쌍을 이루는 decode 함수들이다.
"""
from __future__ import annotations

import struct

from ammr_protocol_common.identifiers import ObjectId
from ammr_protocol_common.message_ids import (
    AmrBattery, AmrNavigation, AmrRobotStatus, AmrSafety,
    ArmGripper, ArmSafety, ArmStatus, ArmSystem, ArmTask,
    MainControllerConfig, MainControllerSystem, MainControllerTask,
)

NAV_STATE_NAMES = {0: "NONE", 1: "WAIT", 2: "MOVING", 3: "PAUSED", 4: "DONE", 5: "FAILED", 6: "TERMINATED"}

AMMR_PROTOCOL_VERSION_LABEL = "v0.4"  # MCS_AMMR_프로토콜_명세서 문서 버전 (Web API system 응답용)


def _d(fmt, payload, off=0):
    return struct.unpack_from(fmt, payload, off)


# --------------------------------------------------------------------------- 0x1B AMR
def _amr_navigation_status(p):
    status = p[0] if p else 0
    return {"status": status, "status_name": NAV_STATE_NAMES.get(status, str(status))}


def _amr_pose_update(p):
    x, y, yaw = _d("<fff", p)
    return {"x": round(x, 4), "y": round(y, 4), "yaw": round(yaw, 4)}


def _amr_velocity(p):
    lin, ang = _d("<ff", p)
    return {"linear_velocity": round(lin, 4), "angular_velocity": round(ang, 4)}


def _amr_work_status(p):
    status = p[0] if p else 0
    return {"work_status": status, "work_status_name": NAV_STATE_NAMES.get(status, str(status))}


def _amr_robot_mode(p):
    mode_code = 1 if (p and p[0]) else 0
    return {"mode": "AUTO" if mode_code else "MANUAL", "mode_code": mode_code}


def _amr_localization_status(p):
    names = {0: "FAIL", 1: "SUCCESS", 2: "LOCALIZING", 3: "DONE"}
    v = p[0] if p else 0
    return {"localization_status": v, "localization_status_name": names.get(v, str(v))}


def _amr_localization_confidence(p):
    (v,) = _d("<f", p)
    return {"confidence": round(v, 4)}


def _amr_battery_status(p):
    (v,) = _d("<f", p)
    return {"battery_percent": round(v, 1)}


def _amr_charging_status(p):
    return {"charging": bool(p and p[0])}


def _amr_obstacle_status(p):
    names = {0: "NONE", 1: "DETECTED", 2: "AVOIDING"}
    v = p[0] if p else 0
    return {"obstacle": v, "obstacle_name": names.get(v, str(v))}


def _amr_planned_path(p):
    """PLANNED_PATH (0x0286): count(u16) + [x(f32),y(f32)]*count.
    v_amr 가 fake(직선 보간) 또는 real(Nav2 /plan 구독) 모드에서 만든 경로를
    ammr_client 가 그대로 실어보낸 것. map(world) 좌표계 그대로 담겨있다."""
    if len(p) < 2:
        return {"points": []}
    (count,) = _d("<H", p)
    pts = []
    off = 2
    for _ in range(count):
        if off + 8 > len(p):
            break
        x, y = _d("<ff", p, off)
        pts.append([round(x, 4), round(y, 4)])
        off += 8
    return {"points": pts}


# --------------------------------------------------------------------------- 0x1A 메인제어기
def _mc_heartbeat_ack(p):
    return {}


def _mc_task_status(p):
    return {"status": p[0] if p else 0}


def _mc_task_result(p):
    result, task_id = _d("<BI", p)
    return {"result": result, "task_id": task_id}


def _mc_parameter_value(p):
    name = p[:16].rstrip(b"\x00").decode(errors="replace")
    (value,) = _d("<f", p, 16)
    return {"name": name, "value": round(value, 4)}


def _mc_bool_result(p):
    return {"ok": bool(p and p[0])}


# --------------------------------------------------------------------------- 0x1C 로봇팔
def _arm_gripper_status(p):
    position, grip_state = _d("<fB", p)
    return {"position": round(position, 4), "grip_state": grip_state}


def _arm_station(p):
    names = {1: "IN", 2: "OUT", 3: "WB1", 4: "WB2"}
    v = p[0] if p else 0
    return {"station": v, "station_name": names.get(v, str(v))}


def _arm_joint_torques(p):
    count = p[0]
    torques = list(_d(f"<{count}f", p, 1)) if count else []
    return {"torques": [round(t, 3) for t in torques]}


def _arm_end_effector_pose(p):
    x, y, z, roll, pitch, yaw = _d("<ffffff", p)
    return {"x": round(x, 3), "y": round(y, 3), "z": round(z, 3),
            "roll": round(roll, 3), "pitch": round(pitch, 3), "yaw": round(yaw, 3)}


def _arm_task_status(p):
    return {"status": p[0] if p else 0}


def _arm_collision_status(p):
    detected, joint_index = _d("<BB", p)
    return {"detected": bool(detected), "joint_index": joint_index}


def _arm_emergency_stop(p):
    return {"e_stop": bool(p and p[0])}


def _arm_error_status(p):
    (code,) = _d("<I", p)
    return {"error_code": code}


def _arm_joint_limit_status(p):
    count = p[0]
    indices = list(_d(f"<{count}B", p, 1)) if count else []
    return {"joint_indices": indices}


_DECODERS = {
    (ObjectId.AMR, AmrNavigation.NAVIGATION_STATUS): _amr_navigation_status,
    (ObjectId.AMR, AmrNavigation.POSE_UPDATE): _amr_pose_update,
    (ObjectId.AMR, AmrRobotStatus.LINEAR_VELOCITY): _amr_velocity,
    (ObjectId.AMR, AmrRobotStatus.WORK_STATUS): _amr_work_status,
    (ObjectId.AMR, AmrRobotStatus.ROBOT_MODE): _amr_robot_mode,
    (ObjectId.AMR, AmrRobotStatus.LOCALIZATION_STATUS): _amr_localization_status,
    (ObjectId.AMR, AmrRobotStatus.LOCALIZATION_CONFIDENCE): _amr_localization_confidence,
    (ObjectId.AMR, AmrBattery.BATTERY_STATUS): _amr_battery_status,
    (ObjectId.AMR, AmrBattery.CHARGING_STATUS): _amr_charging_status,
    (ObjectId.AMR, AmrSafety.OBSTACLE_STATUS): _amr_obstacle_status,
    (ObjectId.AMR, AmrNavigation.PLANNED_PATH): _amr_planned_path,

    (ObjectId.MAIN_CONTROLLER, MainControllerSystem.HEARTBEAT_ACK): _mc_heartbeat_ack,
    (ObjectId.MAIN_CONTROLLER, MainControllerTask.TASK_STATUS): _mc_task_status,
    (ObjectId.MAIN_CONTROLLER, MainControllerTask.TASK_RESULT): _mc_task_result,
    (ObjectId.MAIN_CONTROLLER, MainControllerConfig.PARAMETER_VALUE): _mc_parameter_value,
    (ObjectId.MAIN_CONTROLLER, MainControllerConfig.SET_PARAMETER_RESULT): _mc_bool_result,
    (ObjectId.MAIN_CONTROLLER, MainControllerConfig.SAVE_PARAMETER_RESULT): _mc_bool_result,

    (ObjectId.ARM, ArmGripper.GRIPPER_STATUS): _arm_gripper_status,
    (ObjectId.ARM, ArmStatus.CURRENT_STATION): _arm_station,
    (ObjectId.ARM, ArmStatus.TARGET_STATION): _arm_station,
    (ObjectId.ARM, ArmStatus.JOINT_TORQUES): _arm_joint_torques,
    (ObjectId.ARM, ArmStatus.END_EFFECTOR_POSE): _arm_end_effector_pose,
    (ObjectId.ARM, ArmTask.TASK_STATUS): _arm_task_status,
    (ObjectId.ARM, ArmSafety.COLLISION_STATUS): _arm_collision_status,
    (ObjectId.ARM, ArmSafety.EMERGENCY_STOP): _arm_emergency_stop,
    (ObjectId.ARM, ArmSafety.ERROR_STATUS): _arm_error_status,
    (ObjectId.ARM, ArmSafety.JOINT_LIMIT_STATUS): _arm_joint_limit_status,
}

OBJECT_NAMES = {ObjectId.MAIN_CONTROLLER: "main_controller", ObjectId.AMR: "amr", ObjectId.ARM: "arm"}

MSG_NAMES = {
    (ObjectId.AMR, AmrNavigation.NAVIGATION_STATUS): "navigation_status",
    (ObjectId.AMR, AmrNavigation.POSE_UPDATE): "pose_update",
    (ObjectId.AMR, AmrRobotStatus.LINEAR_VELOCITY): "velocity",
    (ObjectId.AMR, AmrRobotStatus.WORK_STATUS): "work_status",
    (ObjectId.AMR, AmrRobotStatus.ROBOT_MODE): "robot_mode",
    (ObjectId.AMR, AmrRobotStatus.LOCALIZATION_STATUS): "localization_status",
    (ObjectId.AMR, AmrRobotStatus.LOCALIZATION_CONFIDENCE): "localization_confidence",
    (ObjectId.AMR, AmrBattery.BATTERY_STATUS): "battery_status",
    (ObjectId.AMR, AmrBattery.CHARGING_STATUS): "charging_status",
    (ObjectId.AMR, AmrSafety.OBSTACLE_STATUS): "obstacle_status",
    (ObjectId.AMR, AmrNavigation.PLANNED_PATH): "planned_path",

    (ObjectId.MAIN_CONTROLLER, MainControllerSystem.HEARTBEAT_ACK): "heartbeat_ack",
    (ObjectId.MAIN_CONTROLLER, MainControllerTask.TASK_STATUS): "task_status",
    (ObjectId.MAIN_CONTROLLER, MainControllerTask.TASK_RESULT): "task_result",
    (ObjectId.MAIN_CONTROLLER, MainControllerConfig.PARAMETER_VALUE): "parameter_value",
    (ObjectId.MAIN_CONTROLLER, MainControllerConfig.SET_PARAMETER_RESULT): "set_parameter_result",
    (ObjectId.MAIN_CONTROLLER, MainControllerConfig.SAVE_PARAMETER_RESULT): "save_parameter_result",

    (ObjectId.ARM, ArmGripper.GRIPPER_STATUS): "gripper_status",
    (ObjectId.ARM, ArmStatus.CURRENT_STATION): "current_station",
    (ObjectId.ARM, ArmStatus.TARGET_STATION): "target_station",
    (ObjectId.ARM, ArmStatus.JOINT_TORQUES): "joint_torques",
    (ObjectId.ARM, ArmStatus.END_EFFECTOR_POSE): "end_effector_pose",
    (ObjectId.ARM, ArmTask.TASK_STATUS): "task_status",
    (ObjectId.ARM, ArmSafety.COLLISION_STATUS): "collision_status",
    (ObjectId.ARM, ArmSafety.EMERGENCY_STOP): "emergency_stop",
    (ObjectId.ARM, ArmSafety.ERROR_STATUS): "error_status",
    (ObjectId.ARM, ArmSafety.JOINT_LIMIT_STATUS): "joint_limit_status",
}


def msg_name(object_id: int, msg_id: int) -> str:
    return MSG_NAMES.get((object_id, msg_id), f"msg_0x{msg_id:04X}")


# --------------------------------------------------------------------------- Web API 응답 뷰 빌더
# GET(routers/ammr.py)과 WS(broadcast) 양쪽에서 동일 로직을 재사용하기 위해 분리.
def navigation_view(amr_obj: dict) -> dict:
    """pptx 1-2. GET 또는 WS /api/ammr/{id}/amr/navigation 과 동일 스키마.
    v0.5: plan(현재 계획 경로, [[x,y],...])을 pose 와 같은 채널에 얹어서 내려준다 —
    Godot 이 nav WS 하나만 구독해도 위치+경로를 같이 받을 수 있게 하기 위함."""
    nav = amr_obj.get("navigation_status", {})
    pose = amr_obj.get("pose_update", {})
    plan = amr_obj.get("planned_path", {})
    return {
        "status_code": nav.get("status", 0),
        "pose": {"x": pose.get("x", 0.0), "y": pose.get("y", 0.0), "theta": pose.get("yaw", 0.0)},
        "plan": plan.get("points", []),
    }


def status_view(amr_obj: dict) -> dict:
    """pptx 1-3. GET 또는 WS /api/ammr/{id}/amr/status 과 동일 스키마."""
    vel = amr_obj.get("velocity", {})
    mode = amr_obj.get("robot_mode", {})
    loc = amr_obj.get("localization_status", {})
    return {
        "linear_velocity": vel.get("linear_velocity", 0.0),
        "angular_velocity": vel.get("angular_velocity", 0.0),
        "operation_mode": mode.get("mode_code", 0),
        "localization_status": loc.get("localization_status", 0),
    }


# navigation_view/status_view 갱신 대상 msg_name 집합 (EVT 수신 시 WS 브로드캐스트 트리거 판단용)
NAVIGATION_TRIGGER_MSGS = {"navigation_status", "pose_update", "planned_path"}
STATUS_TRIGGER_MSGS = {"velocity", "robot_mode", "localization_status"}


def decode_payload(object_id: int, msg_id: int, payload: bytes) -> dict:
    """알려진 (object_id, msg_id) 조합이면 디코딩된 dict, 아니면 hex dump 로 폴백."""
    fn = _DECODERS.get((object_id, msg_id))
    if fn is None:
        return {"raw_hex": payload[:32].hex(), "len": len(payload)}
    try:
        return fn(payload)
    except (struct.error, IndexError) as e:
        return {"decode_error": str(e), "raw_hex": payload[:32].hex()}
