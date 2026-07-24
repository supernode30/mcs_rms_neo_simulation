"""로컬 검증용 가짜 메인제어기 / 로봇팔.

실제 배포에서는 v_mc / v_arm ROS2 패키지가 이 역할을 담당한다(node.py 의
ros_adapter 를 SimNodeAdapter 대신 Ros2NodeAdapter 로 교체). 이 모듈은 ROS2가
없는 이 환경에서 0x1A/0x1C 핸들러의 인코딩/디코딩·이벤트 흐름을 끝까지
검증하기 위한 대역이다.
"""
from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger("ammr_client.sim_hardware")


class SimMainController:
    """0x1A 메인제어기 대역."""

    def __init__(self, node):
        self.node = node
        self._params: dict[str, float] = {"speed_limit": 1.5}
        node.subscribe("main_controller/task_start", self._on_task_start)
        node.subscribe("main_controller/task_stop", self._on_task_stop)
        node.subscribe("main_controller/get_parameter", self._on_get_parameter)
        node.subscribe("main_controller/set_parameter", self._on_set_parameter)
        node.subscribe("main_controller/save_parameter", self._on_save_parameter)

    def _on_task_start(self, msg: dict):
        task_id = msg.get("task_id", 0)
        logger.info("[v_mc] TASK_START task_id=%s", task_id)
        self.node.publish("main_controller/task_status", {"status": 1})  # 수행중

        async def _finish():
            await asyncio.sleep(2.0)
            self.node.publish("main_controller/task_status", {"status": 2})  # 완료
            self.node.publish("main_controller/task_result", {"result": 0, "task_id": task_id})

        asyncio.create_task(_finish())

    def _on_task_stop(self, msg: dict):
        logger.info("[v_mc] TASK_STOP")
        self.node.publish("main_controller/task_status", {"status": 0})

    def _on_get_parameter(self, msg: dict):
        name = msg["name"]
        value = self._params.get(name, 0.0)
        self.node.publish("main_controller/parameter_value", {"name": name, "value": value})

    def _on_set_parameter(self, msg: dict):
        self._params[msg["name"]] = msg["value"]
        logger.info("[v_mc] SET_PARAMETER %s=%s", msg["name"], msg["value"])
        self.node.publish("main_controller/set_parameter_result", {"ok": True})

    def _on_save_parameter(self, msg: dict):
        self.node.publish("main_controller/save_parameter_result", {"ok": True})


class SimArm:
    """0x1C 로봇팔 대역."""

    def __init__(self, node):
        self.node = node
        self._position = 0.0
        node.subscribe("arm/gripper_open", self._on_gripper_open)
        node.subscribe("arm/gripper_close", self._on_gripper_close)
        node.subscribe("arm/gripper_set_position", self._on_gripper_set_position)
        node.subscribe("arm/task_command", self._on_task_command)
        node.subscribe("arm/move_to_pose", self._on_move_to_pose)

    def _on_gripper_open(self, msg: dict):
        self._position = 0.0
        logger.info("[v_arm] GRIPPER_OPEN")
        self.node.publish("arm/gripper_status", {"position": self._position, "grip_state": 0})

    def _on_gripper_close(self, msg: dict):
        self._position = 1.0
        logger.info("[v_arm] GRIPPER_CLOSE")
        self.node.publish("arm/gripper_status", {"position": self._position, "grip_state": 1})

    def _on_gripper_set_position(self, msg: dict):
        self._position = msg["position"]
        self.node.publish("arm/gripper_status", {"position": self._position, "grip_state": 2})

    def _on_task_command(self, msg: dict):
        logger.info("[v_arm] TASK_COMMAND cmd=%s", msg["cmd"])
        if msg["cmd"] == 1:  # START
            self.node.publish("arm/task_status", {"status": 1})

    def _on_move_to_pose(self, msg: dict):
        logger.info("[v_arm] MOVE_TO_POSE %s", msg)
        self.node.publish("arm/end_effector_pose", msg)

    def trigger_task(self, action: int, timeout_sec: int, on_done) -> None:
        """AMR 의 UPPR_ACT_CMD 엣지 트리거로 호출되는 상차/하차 작업 시뮬레이션."""
        logger.info("[v_arm] AMR 발 액션 트리거: action=%d timeout=%ds", action, timeout_sec)
        self.node.publish("arm/task_status", {"status": 1})

        async def _finish():
            wait_sec = min(3.0, max(1.0, timeout_sec / 10)) if timeout_sec else 2.0
            await asyncio.sleep(wait_sec)
            self.node.publish("arm/task_status", {"status": 2})
            on_done(True)

        asyncio.create_task(_finish())
