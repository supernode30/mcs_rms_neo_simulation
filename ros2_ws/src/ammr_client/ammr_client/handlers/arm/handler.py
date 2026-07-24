from __future__ import annotations

from ammr_protocol_common import ObjectId

from ..base_handler import ObjectHandler
from .rx_bindings import ArmRxBindings
from .tx_bindings import ArmTxBindings


class ArmHandler(ObjectHandler):
    object_id = ObjectId.ARM

    def __init__(self, node, tcp_client, robot_id: int = 0) -> None:
        super().__init__(tcp_client, robot_id=robot_id)
        self.node = node
        self.rx = ArmRxBindings(node)
        self.tx = ArmTxBindings(node)

    def setup(self) -> None:
        self.rx.register(self)
        self.tx.bind_handler(self)

    async def handle_inbound(self, header, payload: bytes) -> None:
        await self.rx.dispatch(header, payload)
