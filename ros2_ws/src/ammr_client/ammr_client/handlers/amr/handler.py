"""Object 0x1B (AMR) 핸들러 — Hills UDP v1.2 브릿지.

v1.2 변경:
  - 이동 제어 inbound 완전 제거 (TARGET_POSE/PAUSE/RESUME → RMS)
  - 0x1B 는 MCS에서 오는 TX 메시지 없음 → handle_inbound 는 사실상 빈 상태
  - outbound(메인→MCS): Hills 상태 폴링 결과를 AMMR 메시지로 인코딩해 전송
  - 변수 핸드셰이크 추가:
      ① UPPR_ACT_CMD 폴링(17800) → action 변화 시 ARM 핸들러로 이벤트 전달
      ② UPPR_ACT_STAT 쓰기(17800) → ARM 핸들러가 작업완료 알릴 때 호출
  - 두 포트(17804/17800) 모두 connect
"""
from __future__ import annotations
import asyncio
import json
import logging
from typing import Callable, Optional
from ammr_protocol_common import ObjectId
from ammr_protocol_common.message_ids import (
    AmrNavigation, AmrRobotStatus, AmrBattery, AmrSafety,
)
from ..base_handler import ObjectHandler
from ...udp_bridge.hills_udp_client import (
    HillsUdpBridge, NavigationStatus, RobotStatus, UpperActStat,
)
from . import protocol_mapping as m

logger = logging.getLogger("ammr_client.handlers.0x1B")


async def _fetch_plan(http_host: str, http_port: int, robot_id: int,
                       timeout_sec: float = 1.5) -> list[tuple[float, float]]:
    """v_amr 의 GET /status/plan 호출 (추가 의존성 없이 asyncio 로 직접,
    rms_mock/vamr_client.py 의 send_target_pose() 와 동일한 스타일).
    실패해도 예외를 삼키고 빈 리스트를 반환한다 — 경로 조회 실패가 상태 폴링
    전체(0x1D/0x17)를 막으면 안 되므로."""
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(http_host, http_port), timeout=timeout_sec)
        path = f"/status/plan?robot_id={robot_id}"
        req = f"GET {path} HTTP/1.1\r\nHost: {http_host}\r\nConnection: close\r\n\r\n"
        writer.write(req.encode())
        await writer.drain()
        raw = await asyncio.wait_for(reader.read(), timeout=timeout_sec)
        writer.close()
        head, _, body = raw.partition(b"\r\n\r\n")
        status_line = head.split(b"\r\n", 1)[0]
        parts = status_line.split(b" ")
        status = int(parts[1]) if len(parts) > 1 else 0
        if status != 200:
            return []
        data = json.loads(body.decode())
        return [(float(p[0]), float(p[1])) for p in data.get("points", [])]
    except Exception as exc:  # noqa: BLE001 - 네트워크/파싱 실패는 전부 "경로 없음"으로 폴백
        logger.debug("plan fetch 실패(무시하고 계속): %s", exc)
        return []


class AmrHandler(ObjectHandler):
    object_id = ObjectId.AMR

    def __init__(self, tcp_client,
                 udp_host: str,
                 auth_code: bytes,
                 status_port: int = 17804,
                 var_port: int = 17800,
                 poll_interval_sec: float = 0.1,
                 robot_id: int = 0,
                 on_arm_action: Optional[Callable[[int, int], None]] = None,
                 http_host: Optional[str] = None,
                 http_port: int = 8080,
                 plan_poll_interval_sec: float = 0.5) -> None:
        super().__init__(tcp_client, robot_id=robot_id)
        self.bridge = HillsUdpBridge(
            host=udp_host,
            auth_code=auth_code,
            status_port=status_port,
            var_port=var_port,
            poll_interval_sec=poll_interval_sec,
        )
        self._poll_interval = poll_interval_sec
        # on_arm_action(action, timeout_sec): ARM 핸들러에 전달할 콜백
        self._on_arm_action = on_arm_action
        # v0.5: v_amr 의 /status/plan HTTP 엔드포인트 — udp_host 와 보통 같은 호스트라
        # 기본값은 udp_host 를 그대로 쓰되, 다른 머신에 떠있으면 명시적으로 넘기면 된다.
        self._plan_http_host = http_host if http_host is not None else udp_host
        self._plan_http_port = http_port
        self._plan_poll_interval = plan_poll_interval_sec
        self._last_plan_fetch = 0.0
        self._last_plan_sent: list[tuple[float, float]] = []

    # ── 0x1B는 MCS TX 없음 → setup()은 빈 상태 (확장 시 추가) ──────────
    def setup(self) -> None:
        logger.info("AmrHandler setup: TX 없음 (이동 제어는 RMS 경유)")

    async def start(self) -> None:
        await self.bridge.connect()
        # 상태 폴링 (17804)
        await self.bridge.start_status_polling(
            self._poll_interval, self._on_status_poll)
        # UPPR_ACT_CMD 폴링 (17800) — 엣지 트리거
        await self.bridge.start_cmd_polling(
            self._poll_interval, self._on_uppr_cmd)
        logger.info("AMR UDP 브릿지 시작 (status:17804 / var:17800, poll=%.0fms)",
                    self._poll_interval * 1000)

    async def stop(self) -> None:
        await self.bridge.close()

    # ── UPPR_ACT_STAT 쓰기 — ARM 핸들러 등이 호출 ──────────────────────
    async def write_arm_stat_working(self) -> int:
        return await self.bridge.var.stat_working()

    async def write_arm_stat_done(self) -> int:
        return await self.bridge.var.stat_done()

    async def write_arm_stat_fail(self) -> int:
        return await self.bridge.var.stat_fail()

    async def write_arm_stat_idle(self) -> int:
        return await self.bridge.var.stat_idle()

    # ── 상태 폴링 콜백 → AMMR outbound ──────────────────────────────────
    async def _on_status_poll(self, nav: NavigationStatus,
                               robot: Optional[RobotStatus]) -> None:
        # 1. 내비 상태 (항상 전송)
        await self.send_to_mcs(AmrNavigation.CATEGORY,
                               AmrNavigation.NAVIGATION_STATUS,
                               m.encode_navigation_status(nav))
        if robot is None:
            return

        # 2. 위치
        await self.send_to_mcs(AmrNavigation.CATEGORY,
                               AmrNavigation.POSE_UPDATE,
                               m.encode_pose_update(robot))
        # 2.5. v0.5: 계획 경로(/plan) — 매 폴사이클(기본 100ms)마다 HTTP 로 새로
        #      가져오면 낭비이므로 plan_poll_interval_sec(기본 0.5s)마다만 갱신한다.
        #      "0x17 요청했을 때 같이 가져온다"는 요구사항은 이 콜백이 0x17(robot status)
        #      폴링 결과를 받는 바로 그 지점이라는 뜻으로 만족한다 — 물리적으로는 여전히
        #      Hills UDP 와 별도인 HTTP 호출이다(0x17 바이너리 포맷 자체는 안 건드림).
        loop_time = asyncio.get_event_loop().time()
        if loop_time - self._last_plan_fetch >= self._plan_poll_interval:
            self._last_plan_fetch = loop_time
            plan = await _fetch_plan(self._plan_http_host, self._plan_http_port, self.robot_id)
            if plan != self._last_plan_sent:
                self._last_plan_sent = plan
                await self.send_to_mcs(AmrNavigation.CATEGORY,
                                       AmrNavigation.PLANNED_PATH,
                                       m.encode_planned_path(plan))
        # 3. 속도 (LINEAR + ANGULAR 합산 8byte 로 LINEAR_VELOCITY msg_id 하나로 전송)
        await self.send_to_mcs(AmrRobotStatus.CATEGORY,
                               AmrRobotStatus.LINEAR_VELOCITY,
                               m.encode_velocity(robot))
        # 4. 작업 상태 / 모드 / 위치추정
        await self.send_to_mcs(AmrRobotStatus.CATEGORY,
                               AmrRobotStatus.WORK_STATUS,
                               m.encode_work_status(robot))
        await self.send_to_mcs(AmrRobotStatus.CATEGORY,
                               AmrRobotStatus.ROBOT_MODE,
                               m.encode_robot_mode(robot))
        await self.send_to_mcs(AmrRobotStatus.CATEGORY,
                               AmrRobotStatus.LOCALIZATION_STATUS,
                               m.encode_localization_status(robot))
        await self.send_to_mcs(AmrRobotStatus.CATEGORY,
                               AmrRobotStatus.LOCALIZATION_CONFIDENCE,
                               m.encode_localization_confidence(robot))
        # 5. 배터리
        await self.send_to_mcs(AmrBattery.CATEGORY,
                               AmrBattery.BATTERY_STATUS,
                               m.encode_battery_status(robot))
        await self.send_to_mcs(AmrBattery.CATEGORY,
                               AmrBattery.CHARGING_STATUS,
                               m.encode_charging_status(robot))
        # 6. 안전
        await self.send_to_mcs(AmrSafety.CATEGORY,
                               AmrSafety.OBSTACLE_STATUS,
                               m.encode_obstacle_status(robot))

    # ── UPPR_ACT_CMD 변화 콜백 ──────────────────────────────────────────
    async def _on_uppr_cmd(self, action: int, timeout_sec: int) -> None:
        logger.info("UPPR_ACT_CMD 엣지: action=%d timeout=%ds", action, timeout_sec)
        if self._on_arm_action:
            result = self._on_arm_action(action, timeout_sec)
            if hasattr(result, '__await__'):
                await result
