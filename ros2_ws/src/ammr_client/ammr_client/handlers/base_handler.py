"""Object 핸들러 공통 베이스.

각 오브젝트(0x1A 메인제어기 / 0x1B AMR / 0x1C 로봇팔) 핸들러는 이 클래스를 상속해서
- setup(): 자신의 RX/TX 바인딩(또는 UDP 브릿지) 초기화
- handle_inbound(header, payload): MCS -> 이 오브젝트로 온 프레임 처리
를 구현한다. MCS 로 보내는 쪽은 send_to_mcs() 하나로 통일한다.
"""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger("ammr_client.handlers.base")


class ObjectHandler:
    object_id: int = 0  # 서브클래스가 오버라이드 (ObjectId enum 값)

    def __init__(self, tcp_client, robot_id: int = 0):
        self.tcp_client = tcp_client
        self.robot_id = robot_id

    def setup(self) -> None:
        """RX/TX 바인딩 또는 UDP 브릿지를 초기화한다. 서브클래스가 구현."""
        raise NotImplementedError

    async def start(self) -> None:
        """비동기 백그라운드 작업(폴링 등)이 필요하면 서브클래스가 오버라이드."""
        return None

    async def stop(self) -> None:
        return None

    async def send_to_mcs(self, category: int, msg_id: int, payload: bytes = b"") -> None:
        """이 오브젝트(0x1A/0x1B/0x1C) 명의로 MCS 에 AMMR 프레임을 전송한다."""
        await self.tcp_client.send(
            object_id=self.object_id,
            category=category,
            msg_id=msg_id,
            payload=payload,
            robot_id=self.robot_id,
        )

    async def handle_inbound(self, header, payload: bytes) -> None:
        """MCS -> 이 오브젝트로 온 프레임을 처리한다. 기본은 no-op (서브클래스가 오버라이드)."""
        logger.debug("처리되지 않은 inbound 프레임: %s", header)
        return None
