"""로봇팔(0x1C) -> MCS 방향 처리."""
from __future__ import annotations

from ammr_protocol_common.message_ids import (
    ArmGripper, ArmSafety, ArmStatus, ArmSystem, ArmTask,
)

from . import protocol_mapping as m


class ArmTxBindings:
    def __init__(self, node) -> None:
        self.node = node
        self.handler = None

    def bind_handler(self, handler) -> None:
        self.handler = handler
        self.node.subscribe("arm/gripper_status", self._on_gripper_status)
        self.node.subscribe("arm/current_station", self._on_current_station)
        self.node.subscribe("arm/target_station", self._on_target_station)
        self.node.subscribe("arm/joint_torques", self._on_joint_torques)
        self.node.subscribe("arm/end_effector_pose", self._on_end_effector_pose)
        self.node.subscribe("arm/task_status", self._on_task_status)
        self.node.subscribe("arm/collision_status", self._on_collision_status)
        self.node.subscribe("arm/emergency_stop", self._on_emergency_stop)
        self.node.subscribe("arm/error_status", self._on_error_status)
        self.node.subscribe("arm/version_info", self._on_version_info)

    async def _on_gripper_status(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmGripper.CATEGORY, ArmGripper.GRIPPER_STATUS,
                                        m.encode_gripper_status(msg["position"], msg["grip_state"]))

    async def _on_current_station(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmStatus.CATEGORY, ArmStatus.CURRENT_STATION,
                                        m.encode_station(msg["station"]))

    async def _on_target_station(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmStatus.CATEGORY, ArmStatus.TARGET_STATION,
                                        m.encode_station(msg["station"]))

    async def _on_joint_torques(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmStatus.CATEGORY, ArmStatus.JOINT_TORQUES,
                                        m.encode_joint_torques(msg["torques"]))

    async def _on_end_effector_pose(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmStatus.CATEGORY, ArmStatus.END_EFFECTOR_POSE,
                                        m.encode_end_effector_pose(
                                            msg["x"], msg["y"], msg["z"], msg["roll"], msg["pitch"], msg["yaw"]))

    async def _on_task_status(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmTask.CATEGORY, ArmTask.TASK_STATUS,
                                        m.encode_task_status(msg["status"]))

    async def _on_collision_status(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmSafety.CATEGORY, ArmSafety.COLLISION_STATUS,
                                        m.encode_collision_status(msg["detected"], msg["joint_index"]))

    async def _on_emergency_stop(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmSafety.CATEGORY, ArmSafety.EMERGENCY_STOP,
                                        m.encode_emergency_stop(msg["e_stop"]))

    async def _on_error_status(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmSafety.CATEGORY, ArmSafety.ERROR_STATUS,
                                        m.encode_error_status(msg["error_code"]))

    async def _on_version_info(self, msg: dict) -> None:
        await self.handler.send_to_mcs(ArmSystem.CATEGORY, ArmSystem.VERSION_INFO,
                                        msg.get("raw", b""))
