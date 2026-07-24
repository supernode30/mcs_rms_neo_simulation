#!/usr/bin/env python3
"""
v_amr — fake 모드 (ROS2 불필요)
================================
RMS 가 HTTP(`/cmd/target_pose`)로 목표 좌표를 보내면, 설정한 속도로 선형보간
이동한 뒤 Hills UDP 0x1D 상태를 완료(4)로 바꾼다.

real 모드(ros2_bridge_node.py)와 **완전히 같은 HTTP + Hills UDP 인터페이스**를
제공하므로, 이 fake 모드로 RMS 쪽 로직(목표 전송·도착 폴링·배터리 반영)을
ROS2 없이 100% 미리 검증할 수 있다. 실제 로봇이 준비되면 real 모드로 교체하기만
하면 RMS 쪽은 손댈 필요가 없다.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import math

from v_amr.common import (
    AmrState, NAV_DONE, NAV_MOVING, NAV_WAIT, StatusProtocol, VarProtocol, status_log_loop,
)
from v_amr.http_control import start_http_server

log = logging.getLogger("v_amr.fake")


class FakeMover:
    """목표까지 지정 속도로 선형보간 이동을 흉내낸다."""

    def __init__(self, state: AmrState, speed_mps: float = 0.4):
        self.state = state
        self.speed = speed_mps
        self._task: "asyncio.Task | None" = None

    def goto(self, x: float, y: float, heading: float) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._run(x, y, heading))

    async def _run(self, tx: float, ty: float, theta: float) -> None:
        sx, sy = self.state.x, self.state.y
        dist = math.hypot(tx - sx, ty - sy)
        duration = max(0.5, dist / self.speed)
        self.state.set_nav_state(NAV_MOVING)
        steps = max(1, int(duration / 0.1))
        try:
            for i in range(1, steps + 1):
                t = i / steps
                cx = sx + (tx - sx) * t
                cy = sy + (ty - sy) * t
                self.state.update_pose(cx, cy, theta)
                self.state.update_velocity(self.speed if t < 1 else 0.0, 0.0)
                # v0.5: 실제 Nav2 의 /plan 처럼 "현재 위치 -> 목표"까지 남은 구간을
                # 매 스텝 갱신한다. fake 모드라 진짜 전역경로계획은 없지만, 직선으로라도
                # 실시간으로 줄어드는 경로를 보여주면 real 모드와 같은 인터페이스로
                # Godot 쪽 시각화를 미리 검증할 수 있다.
                self.state.set_plan(_sample_line(cx, cy, tx, ty))
                await asyncio.sleep(duration / steps)
        except asyncio.CancelledError:
            self.state.update_velocity(0.0, 0.0)
            raise
        self.state.update_velocity(0.0, 0.0)
        self.state.set_nav_state(NAV_DONE)
        self.state.set_plan([])  # 도착 -> 남은 경로 없음
        await asyncio.sleep(0.5)
        self.state.set_nav_state(NAV_WAIT)


def _sample_line(sx: float, sy: float, tx: float, ty: float, step_m: float = 0.2) -> list[tuple[float, float]]:
    """(sx,sy) -> (tx,ty) 직선을 step_m 간격으로 샘플링. 최소 2점(시작/끝) 보장."""
    dist = math.hypot(tx - sx, ty - sy)
    n = max(1, int(dist / step_m))
    return [(sx + (tx - sx) * i / n, sy + (ty - sy) * i / n) for i in range(n + 1)]


async def battery_tick_loop(state: AmrState, hz: float = 5.0) -> None:
    while True:
        await asyncio.sleep(1.0 / hz)
        state.tick_battery()


async def run(host, status_port, var_port, http_host, http_port, auth_hex, move_speed) -> None:
    auth = bytes.fromhex(auth_hex)
    state = AmrState()
    mover = FakeMover(state, speed_mps=move_speed)
    loop = asyncio.get_running_loop()

    await loop.create_datagram_endpoint(lambda: StatusProtocol(auth, state), local_addr=(host, status_port))
    await loop.create_datagram_endpoint(lambda: VarProtocol(auth, state), local_addr=(host, var_port))

    def on_target_pose(robot_id, x, y, heading):
        log.info(f"목표 수신: robot={robot_id} x={x} y={y} heading={heading}")
        # HTTP 서버는 별도 스레드에서 돈다 — asyncio.create_task 를 그 스레드에서 직접
        # 부르면 "no running event loop" 오류가 난다. 반드시 call_soon_threadsafe 로
        # asyncio 루프 스레드에 넘겨야 한다.
        loop.call_soon_threadsafe(mover.goto, x, y, heading)

    def get_plan(robot_id):
        # v0.5: 단일 로봇 데모 기준이라 robot_id 무관하게 이 프로세스의 state 를 그대로 반환.
        # 멀티로봇으로 확장 시 robot_id -> AmrState 매핑으로 바꾸면 된다.
        return state.get_plan()

    start_http_server(http_host, http_port, on_target_pose, get_plan=get_plan, logger=log)
    log.info(f"v_amr(fake) 기동: HTTP {http_host}:{http_port} · UDP status={status_port} var={var_port} "
             f"· 이동속도={move_speed}m/s")

    asyncio.create_task(battery_tick_loop(state))
    asyncio.create_task(status_log_loop(state, log, interval_sec=10.0))
    while True:
        await asyncio.sleep(3600)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [v_amr.fake] %(message)s", datefmt="%H:%M:%S")
    p = argparse.ArgumentParser(description="v_amr fake 모드 (ROS2 불필요)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--status-port", type=int, default=17804)
    p.add_argument("--var-port", type=int, default=17800)
    p.add_argument("--http-host", default="0.0.0.0")
    p.add_argument("--http-port", type=int, default=8080)
    p.add_argument("--auth-hex", default="00" * 16)
    p.add_argument("--move-speed", type=float, default=0.4, help="가짜 이동 속도(m/s)")
    args = p.parse_args()
    try:
        asyncio.run(run(args.host, args.status_port, args.var_port, args.http_host, args.http_port,
                         args.auth_hex, args.move_speed))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
