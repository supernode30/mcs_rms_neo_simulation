"""Object 0x1B (AMR) payload 인코딩.

Hills UDP 브릿지(hills_udp_client.py)가 반환하는 NavigationStatus/RobotStatus
dataclass 를 message_ids.py 에 명시된 AMMR payload 바이트 레이아웃으로 변환한다.
"""
from __future__ import annotations

import struct


def encode_navigation_status(nav) -> bytes:
    """AmrNavigation.NAVIGATION_STATUS: status(u8) — 1 byte."""
    return struct.pack("<B", int(nav.state) & 0xFF)


def encode_pose_update(robot) -> bytes:
    """AmrNavigation.POSE_UPDATE: x(f32), y(f32), yaw(f32) — 12 byte."""
    return struct.pack("<fff", robot.x_m, robot.y_m, robot.theta_rad)


def encode_velocity(robot) -> bytes:
    """AmrRobotStatus.LINEAR_VELOCITY: lin_vel(f32) + ang_vel(f32) — 8 byte."""
    return struct.pack("<ff", robot.linear_velocity, robot.angular_velocity)


def encode_work_status(robot) -> bytes:
    """AmrRobotStatus.WORK_STATUS: status(u8) — 1 byte."""
    return struct.pack("<B", int(robot.work_status) & 0xFF)


def encode_robot_mode(robot) -> bytes:
    """AmrRobotStatus.ROBOT_MODE: mode(u8) — 1 byte (0=수동/1=자동)."""
    return struct.pack("<B", 1 if robot.mode_auto else 0)


def encode_localization_status(robot) -> bytes:
    """AmrRobotStatus.LOCALIZATION_STATUS: status(u8) — 1 byte."""
    return struct.pack("<B", robot.localization_status & 0xFF)


def encode_localization_confidence(robot) -> bytes:
    """AmrRobotStatus.LOCALIZATION_CONFIDENCE: confidence(f32) — 4 byte."""
    return struct.pack("<f", robot.confidence)


def encode_battery_status(robot) -> bytes:
    """AmrBattery.BATTERY_STATUS: battery_level(f32, %) — 4 byte.

    Hills 프로토콜의 battery_ratio 는 0~1 이므로 %(0~100)로 변환한다.
    """
    return struct.pack("<f", robot.battery_ratio * 100.0)


def encode_charging_status(robot) -> bytes:
    """AmrBattery.CHARGING_STATUS: charging(u8) — 1 byte."""
    return struct.pack("<B", 1 if robot.is_charging else 0)


def encode_obstacle_status(robot) -> bytes:
    """AmrSafety.OBSTACLE_STATUS: detected(u8) — 1 byte (0/1/2, Hills is_blocked 그대로)."""
    return struct.pack("<B", robot.is_blocked & 0xFF)


def encode_planned_path(points: "list[tuple[float, float]]", max_points: int = 500) -> bytes:
    """AmrNavigation.PLANNED_PATH: count(u16) + [x(f32),y(f32)]*count.

    v_amr 이 HTTP(GET /status/plan)로 준 [[x,y],...] 를 그대로 AMMR 프레임에 담는다.
    u16 count 라 65535점까지 표현 가능하지만, 프레임 크기/전송 빈도를 고려해
    max_points 로 다운샘플링한다(현실적인 실내 경로는 수백 점이면 충분히 촘촘함).
    """
    if len(points) > max_points:
        step = len(points) / max_points
        points = [points[int(i * step)] for i in range(max_points)]
    buf = struct.pack("<H", len(points))
    for x, y in points:
        buf += struct.pack("<ff", x, y)
    return buf
