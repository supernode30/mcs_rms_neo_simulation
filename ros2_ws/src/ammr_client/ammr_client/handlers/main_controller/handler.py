"""Object 0x1A (Main Controller) 핸들러.

rx_bindings(MCS->메인제어기) / tx_bindings(메인제어기->MCS) 를 묶어
ObjectHandler 인터페이스로 dispatcher 에 등록한다.
"""

from __future__ import annotations

from ammr_protocol_common import ObjectId

from ..base_handler import ObjectHandler
from .rx_bindings import MainControllerRxBindings
from .tx_bindings import MainControllerTxBindings


class MainControllerHandler(ObjectHandler):
    object_id = ObjectId.MAIN_CONTROLLER

    def __init__(self, node, tcp_client, robot_id: int = 0) -> None:
        super().__init__(tcp_client, robot_id=robot_id)
        self.node = node
        self.rx = MainControllerRxBindings(node)
        self.tx = MainControllerTxBindings(node)

    def setup(self) -> None:
        self.rx.register(self)
        self.tx.bind_handler(self)

    async def handle_inbound(self, header, payload: bytes) -> None:
        await self.rx.dispatch(header, payload)
