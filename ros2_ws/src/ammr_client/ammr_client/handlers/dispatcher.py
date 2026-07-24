"""수신 프레임을 object_id 기준으로 등록된 핸들러에 라우팅한다."""
from __future__ import annotations

import logging
from typing import Dict

from .base_handler import ObjectHandler

logger = logging.getLogger("ammr_client.dispatcher")


class HandlerDispatcher:
    def __init__(self) -> None:
        self._handlers: Dict[int, ObjectHandler] = {}

    def register(self, handler: ObjectHandler) -> None:
        self._handlers[handler.object_id] = handler
        handler.setup()
        logger.info("핸들러 등록: object_id=0x%02X (%s)", handler.object_id, type(handler).__name__)

    async def start_all(self) -> None:
        for h in self._handlers.values():
            await h.start()

    async def stop_all(self) -> None:
        for h in self._handlers.values():
            await h.stop()

    async def dispatch(self, header, payload: bytes) -> None:
        """tcp_client 의 on_frame 콜백으로 사용."""
        h = self._handlers.get(header.object_id)
        if h is None:
            logger.warning("등록되지 않은 object_id=0x%02X 프레임 무시 (msg_id=0x%04X)",
                            header.object_id, header.msg_id)
            return
        await h.handle_inbound(header, payload)
