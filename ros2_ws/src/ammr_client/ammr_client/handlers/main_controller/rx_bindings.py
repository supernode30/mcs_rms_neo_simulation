"""MCS -> 메인제어기(0x1A) 방향 처리.

AMMR 프레임(TASK_START/STOP/PAUSE/RESUME, SET/GET/SAVE_PARAMETER)을 디코딩해서
node.publish() 로 실제(또는 시뮬레이션) 메인제어기 하드웨어에 전달한다.
"""
from __future__ import annotations

import logging

from ammr_protocol_common.message_ids import MainControllerConfig, MainControllerTask

from . import protocol_mapping as m

logger = logging.getLogger("ammr_client.handlers.main_controller.rx")


class MainControllerRxBindings:
    def __init__(self, node) -> None:
        self.node = node
        self._handler = None

    def register(self, handler) -> None:
        self._handler = handler

    async def dispatch(self, header, payload: bytes) -> None:
        msg_id = header.msg_id
        if msg_id == MainControllerTask.TASK_START:
            self.node.publish("main_controller/task_start", m.decode_task_start(payload))
        elif msg_id == MainControllerTask.TASK_STOP:
            self.node.publish("main_controller/task_stop", {})
        elif msg_id == MainControllerTask.TASK_PAUSE:
            self.node.publish("main_controller/task_pause", {})
        elif msg_id == MainControllerTask.TASK_RESUME:
            self.node.publish("main_controller/task_resume", {})
        elif msg_id == MainControllerConfig.SET_PARAMETER:
            self.node.publish("main_controller/set_parameter", m.decode_set_parameter(payload))
        elif msg_id == MainControllerConfig.GET_PARAMETER:
            self.node.publish("main_controller/get_parameter", m.decode_get_parameter(payload))
        elif msg_id == MainControllerConfig.SAVE_PARAMETER:
            self.node.publish("main_controller/save_parameter", {})
        else:
            logger.warning("알 수 없는 msg_id=0x%04X (0x1A 메인제어기向)", msg_id)
