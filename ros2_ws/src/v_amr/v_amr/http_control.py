"""RMS -> v_amr 목표좌표 수신용 HTTP 엔드포인트 (fake/real 모드 공유).

GET /cmd/target_pose?robot_id=&x=&y=&heading=
GET /status/plan?robot_id=          v0.5 신규: 현재 계획 경로(map 프레임 [x,y] 목록) 조회.
    ammr_client 가 0x1D/0x17 UDP 폴링과 같은 주기로 이걸 같이 불러서 AMMR
    PLANNED_PATH(0x0286) 메시지로 감싸 MCS 에 올린다 — Hills UDP 는 고정 바이너리라
    가변 길이 경로를 못 담기 때문에 이 경로만 별도 HTTP 로 뺐다.

실제 목표 실행(Nav2 액션 전송 또는 fake 보간 이동)은 on_target_pose 콜백에 위임한다.
응답 문구는 사용자가 이미 별도로 검증해둔 기존 형식(`[MCS SUCCESS] Sent TARGET_POSE ...`)
을 그대로 맞췄다.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def start_http_server(host: str, port: int, on_target_pose, get_plan=None, logger=None) -> ThreadingHTTPServer:
    """on_target_pose(robot_id: int, x: float, y: float, heading: float) -> None
    get_plan(robot_id: int) -> list[tuple[float, float]]  (optional, defaults to empty list)"""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            if logger:
                logger.debug("HTTP " + fmt, *args)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/cmd/target_pose":
                self._handle_target_pose(parsed)
            elif parsed.path == "/status/plan":
                self._handle_status_plan(parsed)
            else:
                self.send_response(404)
                self.end_headers()

        def _write_json(self, status: int, obj: dict):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _handle_target_pose(self, parsed):
            q = parse_qs(parsed.query)
            try:
                robot_id = int(q["robot_id"][0])
                x = float(q["x"][0])
                y = float(q["y"][0])
                heading = float(q["heading"][0])
            except (KeyError, ValueError, IndexError):
                self._write_json(400, {"error": "BAD_REQUEST",
                                        "message": "robot_id/x/y/heading required"})
                return

            on_target_pose(robot_id, x, y, heading)

            body = (f"[MCS SUCCESS] Sent TARGET_POSE to robot {robot_id} "
                    f"(x: {x}, y: {y}, heading: {heading})").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _handle_status_plan(self, parsed):
            q = parse_qs(parsed.query)
            try:
                robot_id = int(q["robot_id"][0])
            except (KeyError, ValueError, IndexError):
                self._write_json(400, {"error": "BAD_REQUEST", "message": "robot_id required"})
                return

            points = list(get_plan(robot_id)) if get_plan else []
            self._write_json(200, {"robot_id": robot_id, "points": [[x, y] for x, y in points]})

    server = ThreadingHTTPServer((host, port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="v_amr-http")
    thread.start()
    return server
