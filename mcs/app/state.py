"""
MCS 내부 상태 저장소.

- amr_cache: RMS 가 보내는 amr_status/charge_needed/charge_done EVT 로 갱신되는
  AMR 상태 캐시 (RMS 호출 없이 즉시 조회 가능, GET /api/amr/{id}/cached 용).
- run_history: RMS 는 종료된 run 이력을 보관하지 않으므로(list_runs 는 RUN 상태만 반환),
  MCS 가 run_done/run_failed EVT 를 누적해서 자체 이력을 보관한다.
- event_log: 최근 내부 채널을 통해 흘러간 이벤트 로그 (최대 500건, /api/system/events 용).
- ammr_robots: robot_id(=AMMR 프레임 헤더의 robot_id, Web API 의 {ammr_id})별 캐시.
  {robot_id: {"objects": {"main_controller":{}, "amr":{}, "arm":{}},
              "connected": bool, "last_heartbeat_ms": int|None, "seq_num": int|None}}
"""
import asyncio
import logging
import time
from typing import Any, Dict, List, Optional, Set

log = logging.getLogger("mcs.state")

HEARTBEAT_STALE_MS = 5000  # 이 시간 동안 HEARTBEAT 가 없으면 연결 끊긴 것으로 간주


class AppState:
    def __init__(self):
        self.amr_cache: Dict[int, Dict[str, Any]] = {}
        self.run_history: Dict[int, Dict[str, Any]] = {}
        self.rms_connected: bool = False
        self.event_log: List[dict] = []

        # AMMR (0x1A/0x1B/0x1C) 쪽 캐시. robot_id 별로 분리 보관.
        self.ammr_connected: bool = False  # AMMR TCP 연결(소켓) 자체의 생존 여부
        self.ammr_frame_count: int = 0
        self.ammr_robots: Dict[int, Dict[str, Any]] = {}

        # robot_id -> 그 로봇이 접속해 있는 TCP StreamWriter (MCS -> ammr_client TX 용).
        # 0x1B(AMR)는 RMS 경유라 TX 없음, 0x1C(로봇팔)/0x1A(메인제어기) TX 발신에 사용.
        self.ammr_writers: Dict[int, Any] = {}

        # WebSocket 구독자 registry. kind: "navigation" | "status", robot_id -> set(WebSocket)
        # pptx Web Front API "GET 또는 WS" 요구사항 지원용.
        self.ammr_ws_clients: Dict[str, Dict[int, Set[Any]]] = {"navigation": {}, "status": {}}

    def log_event(self, evt: dict):
        self.event_log.append(evt)
        if len(self.event_log) > 500:
            self.event_log.pop(0)

    def update_amr(self, amr_id: int, **fields):
        cur = self.amr_cache.setdefault(amr_id, {"amr_id": amr_id})
        cur.update({k: v for k, v in fields.items() if v is not None})

    def update_run(self, run_id: int, **fields):
        cur = self.run_history.setdefault(run_id, {"run_id": run_id})
        cur.update({k: v for k, v in fields.items() if v is not None})

    # ---- AMMR ---------------------------------------------------------
    def _robot(self, robot_id: int) -> Dict[str, Any]:
        return self.ammr_robots.setdefault(robot_id, {
            "objects": {"main_controller": {}, "amr": {}, "arm": {}},
            "connected": False,
            "last_heartbeat_ms": None,
            "seq_num": None,
        })

    def update_ammr(self, robot_id: int, object_name: str, msg_name: str, decoded: dict):
        r = self._robot(robot_id)
        r["objects"].setdefault(object_name, {})[msg_name] = decoded
        r["connected"] = True
        self.ammr_frame_count += 1

    def update_ammr_heartbeat(self, robot_id: int, seq_num: int):
        r = self._robot(robot_id)
        r["last_heartbeat_ms"] = int(time.time() * 1000)
        r["seq_num"] = seq_num
        r["connected"] = True

    def ammr_is_connected(self, robot_id: int) -> bool:
        r = self.ammr_robots.get(robot_id)
        if not r or not self.ammr_connected:
            return False
        hb = r.get("last_heartbeat_ms")
        if hb is None:
            return r["connected"]  # 아직 heartbeat 는 없지만 상태 프레임은 받음
        return (int(time.time() * 1000) - hb) < HEARTBEAT_STALE_MS

    def ammr_objects(self, robot_id: int) -> Dict[str, Any]:
        return self._robot(robot_id)["objects"]

    def mark_ammr_client_disconnected(self):
        self.ammr_connected = False
        for r in self.ammr_robots.values():
            r["connected"] = False

    # ---- AMMR TX (MCS -> ammr_client) writer registry -------------------
    def set_ammr_writer(self, robot_id: int, writer) -> None:
        self.ammr_writers[robot_id] = writer

    def get_ammr_writer(self, robot_id: int):
        return self.ammr_writers.get(robot_id)

    def clear_ammr_writer(self, robot_id: int, writer) -> None:
        """연결 종료 시 호출. 그 사이 재접속(writer 교체)됐으면 지우지 않는다."""
        if self.ammr_writers.get(robot_id) is writer:
            del self.ammr_writers[robot_id]

    # ---- AMMR WS (pptx "GET 또는 WS") ------------------------------------
    def ws_subscribe(self, kind: str, robot_id: int, ws) -> None:
        self.ammr_ws_clients[kind].setdefault(robot_id, set()).add(ws)

    def ws_unsubscribe(self, kind: str, robot_id: int, ws) -> None:
        clients = self.ammr_ws_clients[kind].get(robot_id)
        if clients:
            clients.discard(ws)
            if not clients:
                del self.ammr_ws_clients[kind][robot_id]

    async def ws_broadcast(self, kind: str, robot_id: int, payload: dict) -> None:
        clients = self.ammr_ws_clients[kind].get(robot_id)
        if not clients:
            return
        dead = []
        for ws in list(clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_unsubscribe(kind, robot_id, ws)


state = AppState()
