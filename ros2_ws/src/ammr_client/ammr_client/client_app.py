#!/usr/bin/env python3
"""
AMMR client 진입점 (순수 asyncio, ROS2 없이 로컬 검증/CI 용)
=============================================================
MCS 가 호스팅하는 AMMR TCP 서버에 단일 연결로 접속해서, object_id 로 다중화된
0x1A(메인제어기)/0x1B(AMR)/0x1C(로봇팔) 세 오브젝트를 동시에 처리한다.

- 0x1B(AMR): Hills UDP 프로토콜로 실제(v_amr) AMR 을 직접 폴링
- 0x1A/0x1C: SimNodeAdapter + sim_hardware.py 로 대역 처리 (ROS2 없이 전체 파이프라인 검증용)

실제 ROS2 humble 배포에서는 이 파일 대신 `ros2_node.py`(rclpy 노드, `ros2 run ammr_client
ammr_client_node`)를 사용한다. 이 파일은 계속 남겨서 ROS2 없는 환경에서의 회귀 테스트/CI 에 쓴다.

실행 방법 (둘 다 동작):
    python3 -m ammr_client.client_app --auth-hex ...          # 권장
    python3 ammr_client/client_app.py --auth-hex ...          # 스크립트로 직접 실행도 가능
        (PYTHONPATH 설정 없이 직접 스크립트로 실행하는 경우를 위해 아래에서
         저장소 루트를 sys.path 에 자동으로 추가한다)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

if __package__ in (None, ""):
    # `python3 client_app.py` 처럼 스크립트로 직접 실행하거나, colcon build 없이
    # 로컬에서 빠르게 테스트할 때를 위한 sys.path 보정.
    # 레이아웃: ros2_ws/src/ammr_client/ammr_client/client_app.py (이 파일)
    #          ros2_ws/src/ammr_protocol_common/ammr_protocol_common/...  (형제 패키지)
    _pkg_root = Path(__file__).resolve().parent.parent      # .../ros2_ws/src/ammr_client
    _ws_src = _pkg_root.parent                                # .../ros2_ws/src
    sys.path.insert(0, str(_pkg_root))
    sys.path.insert(0, str(_ws_src / "ammr_protocol_common"))

from ammr_client.handlers.amr.handler import AmrHandler
from ammr_client.handlers.arm.handler import ArmHandler
from ammr_client.handlers.dispatcher import HandlerDispatcher
from ammr_client.handlers.main_controller.handler import MainControllerHandler
from ammr_client.ros_adapter import SimNodeAdapter
from ammr_client.sim_hardware import SimArm, SimMainController
from ammr_client.tcp_client import AmmrTcpClient, HeartbeatConfig, ReconnectPolicy

CLR_TAG = "\033[1;36m"
CLR_RESET = "\033[0m"

logging.basicConfig(level=logging.INFO,
                     format=f"%(asctime)s [{CLR_TAG}AMMR{CLR_RESET}] %(levelname)s %(message)s",
                     datefmt="%H:%M:%S")
log = logging.getLogger("ammr_client.app")


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="AMMR client (MCS 와 TCP 로 연동)")
    p.add_argument("--mcs-host", default="127.0.0.1")
    p.add_argument("--mcs-port", type=int, default=7000)
    p.add_argument("--amr-udp-host", default="127.0.0.1")
    p.add_argument("--amr-status-port", type=int, default=17804)
    p.add_argument("--amr-var-port", type=int, default=17800)
    p.add_argument("--amr-http-host", default=None,
                    help="v_amr HTTP 포트 호스트(plan 조회용). 생략하면 --amr-udp-host 와 동일하게 씀")
    p.add_argument("--amr-http-port", type=int, default=8080, help="v_amr HTTP 포트 (기본 8080)")
    p.add_argument("--plan-poll-interval", type=float, default=0.5,
                    help="/plan 조회 주기(초), 기본 500ms — 0x1D/0x17 폴링(기본 100ms)보다 낮은 빈도")
    p.add_argument("--auth-hex", default="00" * 16, help="v_amr 과 동일한 32자리 hex 인증코드")
    p.add_argument("--robot-id", type=int, default=1)
    p.add_argument("--poll-interval", type=float, default=0.1, help="AMR UDP 폴링 주기(초), 기본 100ms")
    return p


async def _amain(args: argparse.Namespace) -> None:

    dispatcher = HandlerDispatcher()

    tcp_client = AmmrTcpClient(
        host=args.mcs_host, port=args.mcs_port,
        on_frame=dispatcher.dispatch,
        on_connected=lambda: log.info("MCS 접속됨"),
        on_disconnected=lambda: log.warning("MCS 연결 끊김"),
        reconnect_policy=ReconnectPolicy(),
        heartbeat=HeartbeatConfig(robot_id=args.robot_id),
    )

    # 0x1A / 0x1C 대역 노드 (실 배포시 Ros2NodeAdapter 로 교체)
    mc_node = SimNodeAdapter("v_mc_sim")
    arm_node = SimNodeAdapter("v_arm_sim")
    SimMainController(mc_node)
    sim_arm = SimArm(arm_node)

    mc_handler = MainControllerHandler(mc_node, tcp_client, robot_id=args.robot_id)
    arm_handler = ArmHandler(arm_node, tcp_client, robot_id=args.robot_id)

    async def on_arm_action(action: int, timeout_sec: int) -> None:
        """AMR 의 UPPR_ACT_CMD 엣지 -> 로봇팔 작업 트리거 -> 완료 시 UPPR_ACT_STAT 갱신."""
        await amr_handler.write_arm_stat_working()

        def _on_done(ok: bool) -> None:
            coro = amr_handler.write_arm_stat_done() if ok else amr_handler.write_arm_stat_fail()
            asyncio.create_task(coro)

        sim_arm.trigger_task(action, timeout_sec, on_done=_on_done)

    amr_handler = AmrHandler(
        tcp_client,
        udp_host=args.amr_udp_host,
        auth_code=bytes.fromhex(args.auth_hex),
        status_port=args.amr_status_port,
        var_port=args.amr_var_port,
        poll_interval_sec=args.poll_interval,
        robot_id=args.robot_id,
        on_arm_action=on_arm_action,
        http_host=args.amr_http_host,
        http_port=args.amr_http_port,
        plan_poll_interval_sec=args.plan_poll_interval,
    )

    dispatcher.register(mc_handler)
    dispatcher.register(arm_handler)
    dispatcher.register(amr_handler)

    run_task = asyncio.create_task(tcp_client.run())
    await dispatcher.start_all()

    try:
        await run_task
    except asyncio.CancelledError:
        pass
    finally:
        await dispatcher.stop_all()


def main(argv: list[str] | None = None) -> None:
    """동기 진입점 (콘솔 스크립트/직접 실행 겸용)."""
    args = build_arg_parser().parse_args(argv)
    asyncio.run(_amain(args))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
