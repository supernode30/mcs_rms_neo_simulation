"""MCS -> 로봇팔(0x1C) 방향 처리."""
from __future__ import annotations

import logging

from ammr_protocol_common.message_ids import ArmGripper, ArmSystem, ArmTask

from . import protocol_mapping as m

logger = logging.getLogger("ammr_client.handlers.arm.rx")


class ArmRxBindings:
    def __init__(self, node) -> None:
        self.node = node
        self._handler = None

    def register(self, handler) -> None:
        self._handler = handler

    async def dispatch(self, header, payload: bytes) -> None:
        msg_id = header.msg_id
        if msg_id == ArmGripper.GRIPPER_OPEN:
            self.node.publish("arm/gripper_open", {})
        elif msg_id == ArmGripper.GRIPPER_CLOSE:
            self.node.publish("arm/gripper_close", {})
        elif msg_id == ArmGripper.GRIPPER_SET_POSITION:
            self.node.publish("arm/gripper_set_position", m.decode_gripper_set_position(payload))
        elif msg_id == ArmTask.TASK_COMMAND:
            self.node.publish("arm/task_command", m.decode_task_command(payload))
        elif msg_id == ArmTask.MOVE_TO_POSE:
            self.node.publish("arm/move_to_pose", m.decode_move_to_pose(payload))
        elif msg_id == ArmSystem.VERSION_REQUEST:
            self.node.publish("arm/version_request", {})
        else:
            logger.warning("알 수 없는 msg_id=0x%04X (0x1C 로봇팔向)", msg_id)
