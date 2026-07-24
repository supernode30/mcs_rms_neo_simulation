"""실제 ROS2 humble 배포용 AMMR client 노드.

`client_app.py`(SimNodeAdapter 기반, ROS2 없이 로컬 검증용)와 오브젝트 핸들러/
tcp_client/hills_udp_client 로직을 그대로 재사용하되, 0x1A/0x1C 는 SimNodeAdapter
대신 실제 rclpy 토픽으로 통신하는 Ros2NodeAdapter 를 사용한다.

rclpy 와 asyncio 를 함께 쓰기 위한 표준 패턴을 사용한다:
  - 메인 스레드: rclpy.spin(node) — 콜백/파라미터/타이머 등 ROS2 실행기
  - 백그라운드 스레드: asyncio 이벤트 루프 — AMMR TCP 클라이언트, Hills UDP 폴링
  - Ros2NodeAdapter.publish()/subscribe() 는 rclpy 노드 API 를 직접 호출하므로
    반드시 노드가 생성된 이후, 그리고 스레드 세이프하게 호출되어야 한다
    (rclpy 는 퍼블리셔/구독 생성 자체는 스레드에서 호출해도 안전하지만,
    실제 배포 전 반드시 실 ROS2 환경에서 검증할 것 — 이 저장소의 개발 환경에는
    ROS2 가 설치되어 있지 않아 이 파일은 구조·문법만 확인했고 런타임 검증은
    하지 못했다).

실행 (colcon build 후):
    ros2 run ammr_client ammr_client_node --ros-args \
        -p mcs_host:=127.0.0.1 -p mcs_port:=7000 \
        -p amr_udp_host:=127.0.0.1 -p auth_hex:=00000000000000000000000000000000 \
        -p robot_id:=1
"""
from __future__ import annotations

import asyncio
import threading

try:
    import rclpy
    from rclpy.node import Node
except ImportError as exc:  # pragma: no cover - 이 환경에는 rclpy 없음
    raise RuntimeError(
        "rclpy 를 찾을 수 없습니다. ammr_client_node 는 실제 ROS2 humble 환경에서만 "
        "실행할 수 있습니다. ROS2 없이 로컬 검증하려면 `ammr_client_sim`(client_app.py) "
        "을 사용하세요."
    ) from exc

from .handlers.amr.handler import AmrHandler
from .handlers.arm.handler import ArmHandler
from .handlers.dispatcher import HandlerDispatcher
from .handlers.main_controller.handler import MainControllerHandler
from .ros_adapter import Ros2NodeAdapter
from .tcp_client import AmmrTcpClient, HeartbeatConfig, ReconnectPolicy


class AmmrClientNode(Node):
    def __init__(self) -> None:
        super().__init__("ammr_client")

        # ROS2 파라미터 (launch 파일 / --ros-args -p 로 오버라이드 가능)
        self.declare_parameter("mcs_host", "127.0.0.1")
        self.declare_parameter("mcs_port", 7000)
        self.declare_parameter("amr_udp_host", "127.0.0.1")
        self.declare_parameter("amr_status_port", 17804)
        self.declare_parameter("amr_var_port", 17800)
        self.declare_parameter("amr_http_host", "")  # 빈 문자열 = amr_udp_host 와 동일하게
        self.declare_parameter("amr_http_port", 8080)
        self.declare_parameter("plan_poll_interval", 0.5)
        self.declare_parameter("auth_hex", "00" * 16)
        self.declare_parameter("robot_id", 1)
        self.declare_parameter("poll_interval", 0.1)

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread = threading.Thread(target=self._run_asyncio_loop, name="ammr-asyncio", daemon=True)
        self._thread.start()

    def _p(self, name: str):
        return self.get_parameter(name).value

    def _run_asyncio_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._amain())
        except Exception:
            self.get_logger().error("AMMR asyncio 루프가 예외로 종료됨", exc_info=True)

    async def _amain(self) -> None:
        dispatcher = HandlerDispatcher()

        tcp_client = AmmrTcpClient(
            host=self._p("mcs_host"), port=self._p("mcs_port"),
            on_frame=dispatcher.dispatch,
            on_connected=lambda: self.get_logger().info("MCS 접속됨"),
            on_disconnected=lambda: self.get_logger().warning("MCS 연결 끊김"),
            reconnect_policy=ReconnectPolicy(),
            heartbeat=HeartbeatConfig(robot_id=self._p("robot_id")),
        )

        # 0x1A / 0x1C: 실제 ROS2 토픽으로 v_mc / v_arm 패키지와 통신
        mc_node = Ros2NodeAdapter(self)
        arm_node = Ros2NodeAdapter(self)

        mc_handler = MainControllerHandler(mc_node, tcp_client, robot_id=self._p("robot_id"))
        arm_handler = ArmHandler(arm_node, tcp_client, robot_id=self._p("robot_id"))

        async def on_arm_action(action: int, timeout_sec: int) -> None:
            """AMR 의 UPPR_ACT_CMD 엣지 -> 로봇팔에 실제 TASK_COMMAND 퍼블리시.

            v_arm 이 작업 완료 시 arm/task_status(=2) 를 퍼블리시하면, 그 토픽을
            구독해서 UPPR_ACT_STAT 를 갱신하는 것은 이 콜백이 아니라 별도로
            arm/task_status 구독을 추가해서 처리해야 한다(TODO: 실제 v_arm 패키지의
            완료 신호 토픽명에 맞춰 아래 구독을 연결).
            """
            await amr_handler.write_arm_stat_working()
            arm_node.publish("arm/task_command", {"cmd": 1})  # 1 = START (가정 스키마)

            def _on_task_status(msg: dict):
                status = msg.get("status")
                if status == 2:
                    asyncio.create_task(amr_handler.write_arm_stat_done())
                elif status not in (0, 1):
                    asyncio.create_task(amr_handler.write_arm_stat_fail())

            arm_node.subscribe("arm/task_status", _on_task_status)

        amr_handler = AmrHandler(
            tcp_client,
            udp_host=self._p("amr_udp_host"),
            auth_code=bytes.fromhex(self._p("auth_hex")),
            status_port=self._p("amr_status_port"),
            var_port=self._p("amr_var_port"),
            poll_interval_sec=self._p("poll_interval"),
            robot_id=self._p("robot_id"),
            on_arm_action=on_arm_action,
            http_host=(self._p("amr_http_host") or None),
            http_port=self._p("amr_http_port"),
            plan_poll_interval_sec=self._p("plan_poll_interval"),
        )

        dispatcher.register(mc_handler)
        dispatcher.register(arm_handler)
        dispatcher.register(amr_handler)

        run_task = asyncio.create_task(tcp_client.run())
        await dispatcher.start_all()
        try:
            await run_task
        finally:
            await dispatcher.stop_all()

    def destroy_node(self) -> bool:
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        return super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = AmmrClientNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
