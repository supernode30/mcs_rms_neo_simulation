"""ROS2 유무와 무관하게 동작하는 pub/sub 노드 어댑터.

이 샌드박스에는 ROS2 humble 이 설치되어 있지 않아(네트워크 제약상 apt 로 설치 불가),
0x1A(메인제어기)/0x1C(로봇팔) 핸들러가 실제 ROS2 대신 이 어댑터를 통해 동작하도록 설계했다.

- SimNodeAdapter: 순수 asyncio 기반 in-process pub/sub. v_mc/v_arm 시뮬레이터와
  이 프로세스 안에서 직접 연결해 프로토콜 로직을 끝까지 검증할 수 있다.
- Ros2NodeAdapter: 실제 ROS2 humble 환경에서 rclpy 노드로 동작. import 는 lazy 하게
  하되(이 환경에 rclpy 가 없으므로), 실제 배포 시에는 이 어댑터를 사용하면 된다.
  토픽 이름 <-> 메시지 타입 매핑은 실제 v_mc/v_arm 패키지의 인터페이스 정의에 맞춰
  현장에서 채워 넣어야 한다 (TODO 표시).

두 어댑터 모두 동일한 인터페이스를 따른다:
    def publish(self, topic: str, message: dict) -> None
    def subscribe(self, topic: str, callback: Callable[[dict], Awaitable[None] | None]) -> None
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any, Awaitable, Callable, Dict, List

logger = logging.getLogger("ammr_client.ros_adapter")

Callback = Callable[[dict], "Awaitable[None] | None"]


class SimNodeAdapter:
    """순수 asyncio in-process pub/sub. ROS2 없이 로컬 검증용."""

    def __init__(self, name: str = "sim_node"):
        self.name = name
        self._subs: Dict[str, List[Callback]] = defaultdict(list)

    def subscribe(self, topic: str, callback: Callback) -> None:
        self._subs[topic].append(callback)
        logger.debug("[%s] subscribe: %s", self.name, topic)

    def publish(self, topic: str, message: dict) -> None:
        logger.debug("[%s] publish -> %s: %s", self.name, topic, message)
        for cb in self._subs.get(topic, []):
            result = cb(message)
            if asyncio.iscoroutine(result):
                asyncio.create_task(result)


class Ros2NodeAdapter:
    """실제 ROS2 humble 배포용 어댑터 (이 환경에서는 미검증).

    사용 전 rclpy 가 설치된 환경에서 실행해야 하며, 토픽별 실제 메시지 타입은
    v_mc/v_arm 패키지의 .msg 정의에 맞춰 _TOPIC_MSG_TYPES 를 채워야 한다.
    현재는 std_msgs/String 에 JSON 직렬화로 넣는 최소 구현이다(실제 배포 시 교체 권장).
    """

    def __init__(self, ros_node):
        try:
            from std_msgs.msg import String  # noqa: F401  (rclpy 존재 확인용)
        except ImportError as exc:  # pragma: no cover - 이 환경에는 rclpy 없음
            raise RuntimeError(
                "rclpy/std_msgs 를 찾을 수 없습니다. Ros2NodeAdapter 는 실제 ROS2 humble "
                "환경에서만 사용할 수 있습니다. 로컬 테스트는 SimNodeAdapter 를 사용하세요."
            ) from exc
        self._node = ros_node
        self._pubs: Dict[str, Any] = {}

    def publish(self, topic: str, message: dict) -> None:
        import json
        from std_msgs.msg import String

        if topic not in self._pubs:
            self._pubs[topic] = self._node.create_publisher(String, topic, 10)
        msg = String()
        msg.data = json.dumps(message, ensure_ascii=False)
        self._pubs[topic].publish(msg)

    def subscribe(self, topic: str, callback: Callback) -> None:
        import json
        from std_msgs.msg import String

        def _on_msg(msg):
            try:
                data = json.loads(msg.data)
            except Exception:
                logger.warning("ROS 토픽 %s 메시지 JSON 파싱 실패: %r", topic, msg.data)
                return
            result = callback(data)
            if asyncio.iscoroutine(result):
                asyncio.ensure_future(result)

        self._node.create_subscription(String, topic, _on_msg, 10)
