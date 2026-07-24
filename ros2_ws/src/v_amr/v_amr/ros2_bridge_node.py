#!/usr/bin/env python3
"""
v_amr — real 모드 (ROS2 브릿지)
================================
실제 Nav2 시뮬레이션을 그대로 Hills UDP 프로토콜로 노출한다:
  - /amcl_pose (PoseWithCovarianceStamped) 구독 -> x, y, theta
  - /cmd_vel (Twist) 구독 -> 선속도/각속도 (배터리 소모 속도 계산에도 사용)
  - /navigate_to_pose/_action/status (GoalStatusArray) 구독 -> nav_state
    (status=2 EXECUTING -> 이동중, status=4 SUCCEEDED -> 완료)
  - /navigate_to_pose 액션 클라이언트 -> HTTP 로 받은 목표를 실제 Nav2 goal 로 전송

fake 모드(simulator.py)와 **완전히 같은 HTTP + Hills UDP 인터페이스**이므로 RMS 쪽
코드는 그대로 두고 이 모드로만 교체하면 된다.

주의: 이 저장소의 개발 환경에는 ROS2 humble 이 설치되어 있지 않아(네트워크 제약),
이 파일은 구조·문법만 확인했고 실제 rclpy 구동 검증은 하지 못했다. 사용자 환경에서
최초 1회 확인이 필요하다 (특히: 액션 서버 이름이 실제로 "navigate_to_pose" 인지,
그리고 send_goal_async 를 스핀 스레드가 아닌 HTTP 스레드에서 호출해도 안전한지).
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import math
import threading

try:
    import rclpy
    from action_msgs.msg import GoalStatusArray
    from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
    from nav2_msgs.action import NavigateToPose
    from nav_msgs.msg import Path
    from rclpy.action import ActionClient
    from rclpy.node import Node
except ImportError as exc:  # pragma: no cover - 이 환경에는 rclpy 없음
    raise RuntimeError(
        "rclpy/nav2_msgs 를 찾을 수 없습니다. v_amr_bridge 는 실제 ROS2 humble 환경에서만 "
        "실행할 수 있습니다. ROS2 없이 로컬 검증하려면 v_amr_fake(simulator.py)를 사용하세요."
    ) from exc

from v_amr.common import (
    AmrState, NAV_DONE, NAV_FAILED, NAV_MOVING, StatusProtocol, VarProtocol, status_log_loop,
)
from v_amr.http_control import start_http_server

# action_msgs/msg/GoalStatus 상수 (ROS2 표준)
STATUS_EXECUTING = 2
STATUS_SUCCEEDED = 4
STATUS_CANCELED = 5
STATUS_ABORTED = 6

log = logging.getLogger("v_amr.bridge")


def yaw_to_quaternion(yaw: float):
    """§2번 답변 가정: heading 은 yaw(rad). z=sin(yaw/2), w=cos(yaw/2) (roll=pitch=0)."""
    return 0.0, 0.0, math.sin(yaw / 2.0), math.cos(yaw / 2.0)


def quaternion_to_yaw(z: float, w: float) -> float:
    return 2.0 * math.atan2(z, w)


class VAmrBridgeNode(Node):
    def __init__(self, state: AmrState):
        super().__init__("v_amr_bridge")
        self.state = state

        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._on_pose, 10)
        self.create_subscription(Twist, "/cmd_vel", self._on_cmd_vel, 10)
        self.create_subscription(GoalStatusArray, "/navigate_to_pose/_action/status", self._on_nav_status, 10)
        # v0.5: Nav2 글로벌 플래너가 갱신할 때마다 publish 하는 전체 경로. QoS 는 Nav2
        # 기본(volatile, 최근 값만 유지)과 맞춰 depth=1 이면 충분하다.
        self.create_subscription(Path, "/plan", self._on_plan, 1)
        self._action_client = ActionClient(self, NavigateToPose, "navigate_to_pose")

        self.create_timer(1.0 / 5.0, self._on_battery_tick)

    def _on_pose(self, msg: "PoseWithCovarianceStamped") -> None:
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        yaw = quaternion_to_yaw(q.z, q.w)
        self.state.update_pose(p.x, p.y, yaw)

    def _on_cmd_vel(self, msg: "Twist") -> None:
        self.state.update_velocity(msg.linear.x, msg.angular.z)

    def _on_nav_status(self, msg: "GoalStatusArray") -> None:
        if not msg.status_list:
            return
        status = msg.status_list[-1].status
        if status == STATUS_EXECUTING:
            self.state.set_nav_state(NAV_MOVING)
        elif status == STATUS_SUCCEEDED:
            self.state.set_nav_state(NAV_DONE)
        elif status in (STATUS_CANCELED, STATUS_ABORTED):
            self.state.set_nav_state(NAV_FAILED)

    def _on_plan(self, msg: "Path") -> None:
        """v0.5: /plan(nav_msgs/msg/Path) -> [(x,y), ...] 로 단순화해서 저장.
        orientation(quaternion)은 경로 시각화(라인)에는 필요 없어 버린다."""
        points = [(p.pose.position.x, p.pose.position.y) for p in msg.poses]
        self.state.set_plan(points)

    def _on_battery_tick(self) -> None:
        self.state.tick_battery()

    def send_goal(self, x: float, y: float, heading: float) -> None:
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.pose.position.x = x
        goal.pose.pose.position.y = y
        goal.pose.pose.position.z = 0.0
        _, _, qz, qw = yaw_to_quaternion(heading)
        goal.pose.pose.orientation.z = qz
        goal.pose.pose.orientation.w = qw
        self.get_logger().info(f"NavigateToPose 목표 전송: x={x} y={y} heading={heading}")
        if not self._action_client.wait_for_server(timeout_sec=2.0):
            self.get_logger().error("navigate_to_pose 액션 서버를 찾을 수 없습니다")
            self.state.set_nav_state(NAV_FAILED)
            return
        self._action_client.send_goal_async(goal)


def main(argv=None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [v_amr.bridge] %(message)s", datefmt="%H:%M:%S")
    p = argparse.ArgumentParser(description="v_amr real 모드 (ROS2 브릿지)")
    p.add_argument("--udp-host", default="127.0.0.1")
    p.add_argument("--status-port", type=int, default=17804)
    p.add_argument("--var-port", type=int, default=17800)
    p.add_argument("--http-host", default="0.0.0.0")
    p.add_argument("--http-port", type=int, default=8080)
    p.add_argument("--auth-hex", default="00" * 16)
    args, _ = p.parse_known_args(argv)

    state = AmrState()
    auth = bytes.fromhex(args.auth_hex)

    rclpy.init(args=argv)
    node = VAmrBridgeNode(state)

    def on_target_pose(robot_id, x, y, heading):
        # fake 모드(simulator.py)와 달리 여기서는 asyncio.create_task 를 쓰지 않는다.
        # rclpy 의 액션 클라이언트 메서드(wait_for_server/send_goal_async)는 Python
        # asyncio 루프가 아니라 rclpy 자체 미들웨어 레이어를 쓰므로 다른 스레드(HTTP
        # 스레드)에서 직접 호출해도 되는 것으로 문서화되어 있다 — 다만 이 환경엔 ROS2가
        # 없어 실제로 이 가정을 검증하지는 못했다. 문제가 있으면 MultiThreadedExecutor +
        # node.executor.create_task 로 넘기는 방식으로 바꿔야 한다.
        node.send_goal(x, y, heading)

    def get_plan(robot_id):
        return state.get_plan()

    start_http_server(args.http_host, args.http_port, on_target_pose, get_plan=get_plan, logger=log)
    log.info(f"v_amr(real) 기동: HTTP {args.http_host}:{args.http_port} · "
             f"UDP status={args.status_port} var={args.var_port}")

    def run_udp_loop():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve():
            await loop.create_datagram_endpoint(lambda: StatusProtocol(auth, state),
                                                 local_addr=(args.udp_host, args.status_port))
            await loop.create_datagram_endpoint(lambda: VarProtocol(auth, state),
                                                 local_addr=(args.udp_host, args.var_port))
            asyncio.create_task(status_log_loop(state, log, interval_sec=10.0))
            while True:
                await asyncio.sleep(3600)

        loop.run_until_complete(_serve())

    threading.Thread(target=run_udp_loop, daemon=True, name="v_amr-udp").start()

    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
