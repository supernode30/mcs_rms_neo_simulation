"""메인제어기(0x1A) -> MCS 방향 처리.

node 의 상태 변화 토픽(task_status/task_result/parameter_value/...)을 구독해서
AMMR 프레임으로 인코딩한 뒤 handler.send_to_mcs() 로 MCS 에 전송한다.
"""
from __future__ import annotations

from ammr_protocol_common.message_ids import MainControllerConfig, MainControllerTask

from . import protocol_mapping as m


class MainControllerTxBindings:
    def __init__(self, node) -> None:
        self.node = node
        self.handler = None

    def bind_handler(self, handler) -> None:
        self.handler = handler
        self.node.subscribe("main_controller/task_status", self._on_task_status)
        self.node.subscribe("main_controller/task_result", self._on_task_result)
        self.node.subscribe("main_controller/parameter_value", self._on_parameter_value)
        self.node.subscribe("main_controller/set_parameter_result", self._on_set_parameter_result)
        self.node.subscribe("main_controller/save_parameter_result", self._on_save_parameter_result)

    async def _on_task_status(self, msg: dict) -> None:
        await self.handler.send_to_mcs(MainControllerTask.CATEGORY, MainControllerTask.TASK_STATUS,
                                        m.encode_task_status(msg["status"]))

    async def _on_task_result(self, msg: dict) -> None:
        await self.handler.send_to_mcs(MainControllerTask.CATEGORY, MainControllerTask.TASK_RESULT,
                                        m.encode_task_result(msg["result"], msg.get("task_id", 0)))

    async def _on_parameter_value(self, msg: dict) -> None:
        await self.handler.send_to_mcs(MainControllerConfig.CATEGORY, MainControllerConfig.PARAMETER_VALUE,
                                        m.encode_parameter_value(msg["name"], msg["value"]))

    async def _on_set_parameter_result(self, msg: dict) -> None:
        await self.handler.send_to_mcs(MainControllerConfig.CATEGORY, MainControllerConfig.SET_PARAMETER_RESULT,
                                        m.encode_bool_result(msg["ok"]))

    async def _on_save_parameter_result(self, msg: dict) -> None:
        await self.handler.send_to_mcs(MainControllerConfig.CATEGORY, MainControllerConfig.SAVE_PARAMETER_RESULT,
                                        m.encode_bool_result(msg["ok"]))
