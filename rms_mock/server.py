"""
RMS Mock Server
================
Hills RMS 외부 연동 시스템 API 명세서 v1.6 (TCP :5009) 을 기준으로 구현한
테스트용 가짜 RMS 서버. 실제 RMS가 아니며 MCS<->RMS 연동 검증 전용이다.

구현 범위 (명세 문서 기준):
  §2  통신 패킷 프레임 규격 (8바이트 헤더 + JSON body)
  §3  메시지 구조 (REQ/RES/EVT)
  §4  명령 전체 (4.1 AMR 제어 / 4.2 조회 / 4.3 카탈로그 / 4.4 run 실행 / 4.5 정책·실행설정)
  §5  이벤트 전체 (amr_status/charge_needed/charge_done/run_done/run_failed)
  §6  오류 코드 전체

시뮬레이션 타이밍 (요구사항 원문 기준, 명세에는 없는 목서버 자체 값):
  로봇 주행 이동시간 = 10초
  ACTION 작업시간   = 15초
"""
import asyncio
import itertools
import json
import logging
import os
import struct
from datetime import datetime, timezone

from logutil import TaggedFormatter, log_evt, log_req, log_res
from vamr_client import poll_robot_status, send_target_pose, wait_until_arrived

# --------------------------------------------------------------------------- logging
handler = logging.StreamHandler()
handler.setFormatter(TaggedFormatter("RMS", "yellow"))
logging.basicConfig(level=logging.INFO, handlers=[handler])
log = logging.getLogger("rms_mock")

HOST = "0.0.0.0"
PORT = 5009

# --------------------------------------------------------------------------- v_amr 연동 설정
# RMS <-> v_amr 은 내부적으로만 맞으면 되는 구간(실제 로봇 연동은 별도 관리)이라
# 포트는 v_amr 쪽 기본값에 맞춰 자유롭게 정했다.
V_AMR_HOST = os.environ.get("V_AMR_HOST", "127.0.0.1")
V_AMR_HTTP_PORT = int(os.environ.get("V_AMR_HTTP_PORT", "8080"))
V_AMR_STATUS_PORT = int(os.environ.get("V_AMR_STATUS_PORT", "17804"))
V_AMR_AUTH_HEX = os.environ.get("V_AMR_AUTH_HEX", "00" * 16)
V_AMR_AUTH = bytes.fromhex(V_AMR_AUTH_HEX)

# --------------------------------------------------------------------------- §2 frame
STX = 0xAA55
VER = 1
MAX_BODY = 65536  # 64 KiB


def build_frame(obj: dict) -> bytes:
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_BODY:
        raise ValueError("body too large")
    header = struct.pack(">HBBI", STX, VER, 0, len(body))
    return header + body


async def read_frame(reader: asyncio.StreamReader) -> dict:
    header = await reader.readexactly(8)
    stx, ver, _reserved, length = struct.unpack(">HBBI", header)
    if stx != STX or ver != VER:
        # 프레임 동기 오류 -> 연결 종료 (재접속으로 복구)
        raise ConnectionError(f"frame sync error stx={stx:#x} ver={ver}")
    if length > MAX_BODY:
        raise ConnectionError(f"frame too large: {length}")
    body = await reader.readexactly(length)
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        # 본문 파싱 오류 -> 해당 프레임만 폐기, 연결은 유지 (§2)
        raise ValueError(f"body parse error: {e}")


# --------------------------------------------------------------------------- 시뮬레이션 타이밍
# 주행: 더 이상 타이머가 아니라 v_amr 에 실제 목표를 보내고 도착(0x1D=4)을 폴링해서 안다.
# 도착 대기 상한은 RUN_CONFIG["zone_arrival_timeout"] 을 그대로 쓴다.
# 작업(ACTION)만 여전히 타이머 시뮬레이션 — unit 의 action 마다 ctrl_value(ms) 를 대기시간으로 쓴다.

# --------------------------------------------------------------------------- in-memory state
AMRS = {
    1: {"amr_id": 1, "status": "STP", "battery": 87, "zone_no": 1,
        "active_run_name": "", "upper_busy": False},
}

# zone_no -> {zone_no, type, label, x, y, heading} : 실제 Nav2 좌표계(m, rad).
# heading 은 set_zone(PUT) 으로 바꿀 수 없다 — RMS v1.6 명세대로 type/label 만 수정 가능
# (실제 물리적 위치·방향은 API 로 바뀌면 안 되는 값이라 자연스러운 제약이기도 하다).
ZONES = {
    1: {"zone_no": 1, "type": "standby", "label": "Zone A", "x": -0.08, "y": 3.32, "heading": -1.57},
    2: {"zone_no": 2, "type": "work", "label": "Zone B", "x": -0.08, "y": -4.53, "heading": -1.57},
    3: {"zone_no": 3, "type": "work", "label": "Zone C", "x": 0.012, "y": -8.706, "heading": -1.57},
    4: {"zone_no": 4, "type": "work", "label": "Zone D", "x": 1.58, "y": -8.762, "heading": 1.57},
    5: {"zone_no": 5, "type": "work", "label": "Zone E", "x": 1.6, "y": -3.897, "heading": 1.57},
    6: {"zone_no": 6, "type": "work", "label": "Zone F", "x": 1.5861, "y": 3.2678, "heading": 1.57},
    7: {"zone_no": 7, "type": "work", "label": "Zone G", "x": 3.5265, "y": 3.2984, "heading": -1.57},
    8: {"zone_no": 8, "type": "work", "label": "Zone H", "x": 3.5497, "y": -3.7208, "heading": -1.57},
    9: {"zone_no": 9, "type": "work", "label": "Zone I", "x": 3.5195, "y": -8.6967, "heading": -3.14},
    10: {"zone_no": 10, "type": "work", "label": "Zone J", "x": 3.4843, "y": 3.3513, "heading": -3.14},
    11: {"zone_no": 11, "type": "work", "label": "Zone J", "x": -4.7531, "y": -6.015, "heading": 0.0},
}

_action_id_seq = itertools.count(1)
_unit_id_seq = itertools.count(1)
_scenario_id_seq = itertools.count(1)
_run_id_seq = itertools.count(1000)

ACTIONS: dict = {}
UNITS: dict = {}
SCENARIOS: dict = {}
RUNS: dict = {}       # run_id -> run dict (진행 중 + 종료 run 모두 보관, get_run 조회용)
RUN_TASKS: dict = {}  # run_id -> asyncio.Task

POLICY = {
    "low_battery_threshold": 20,
    "full_charge_threshold": 95,
    "critical_threshold": 10,
    "charge_timeout": 600,
    "auto_resume": True,
}

RUN_CONFIG = {
    "action_max_retries": 2,
    "action_retry_delay": 1.5,
    "task_timeout": 600,
    "zone_arrival_timeout": 120,
    "action_step_timeout": 60,
}


def _seed():
    """요구사항 예시(시나리오: 주행1-ACTION1-주행2-ACTION2)에 맞춘 샘플 카탈로그.
    ctrl_value 는 상부 ACTION 시뮬레이션 대기시간(ms) — 1000=1초, 2000=2초."""
    a1 = next(_action_id_seq)
    ACTIONS[a1] = {"action_id": a1, "name": "lift_up", "description": "리프트 상승", "ctrl_value": 1000}
    a2 = next(_action_id_seq)
    ACTIONS[a2] = {"action_id": a2, "name": "lift_down", "description": "리프트 하강", "ctrl_value": 2000}

    u1 = next(_unit_id_seq)
    UNITS[u1] = {"unit_id": u1, "name": "pickup_A", "move_zone": 2,
                 "description": "픽업 존 이동 + 리프트 상승", "actions": [a1]}
    u2 = next(_unit_id_seq)
    UNITS[u2] = {"unit_id": u2, "name": "dropoff_B", "move_zone": 3,
                 "description": "하차 존 이동 + 리프트 하강", "actions": [a2]}

    s1 = next(_scenario_id_seq)
    SCENARIOS[s1] = {"scenario_id": s1, "name": "pickup_and_dropoff",
                      "description": "A 픽업 -> B 하차 (주행1-ACTION1-주행2-ACTION2)",
                      "units": [u1, u2]}


_seed()

# 단일 연결 (latest-wins)
CURRENT_WRITER: "asyncio.StreamWriter | None" = None
CURRENT_CLIENT_ID = 0


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


async def send_json(writer: asyncio.StreamWriter, obj: dict, is_evt: bool = False, command: str | None = None):
    try:
        frame = build_frame(obj)
    except ValueError:
        # 응답이 64KiB 초과 -> 연결 끊지 않고 INTERNAL 로 대체 (§6)
        obj = {"type": "RES", "ok": False,
               "error": {"code": "INTERNAL", "message": "response too large to encode"}}
        frame = build_frame(obj)
    if is_evt:
        log_evt(log, obj)
    else:
        log_res(log, obj, command=command)
    writer.write(frame)
    await writer.drain()


async def send_evt(event: str, data: dict):
    global CURRENT_WRITER
    if CURRENT_WRITER is None:
        log.info("EVT %s: 연결 없음 -> drop (재접속 후 재동기화로 복구됨) data=%s", event, data)
        return
    msg = {"type": "EVT", "event": event, "data": data}
    try:
        await send_json(CURRENT_WRITER, msg, is_evt=True)
    except Exception as e:
        log.warning(f"EVT 전송 실패: {e}")


def ok(data=None) -> dict:
    return {"type": "RES", "ok": True, "data": data if data is not None else {}}


def err(code: str, message: str) -> dict:
    return {"type": "RES", "ok": False, "error": {"code": code, "message": message}}


class ApiError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message


# --------------------------------------------------------------------------- §4.1 AMR 제어
def _amr(amr_id):
    a = AMRS.get(amr_id)
    if a is None:
        raise ApiError("BAD_REQUEST", f"unknown amr_id={amr_id}")
    return a


async def cmd_heartbeat(args):
    return {}


def _check_move_ready(amr):
    """이동 가능 조건 §4: ① 정지(STP) ② 상부 작업 완료(upper_busy=False)."""
    if amr["status"] != "STP":
        raise ApiError("ROBOT_BUSY", f"AMR {amr['amr_id']} is not stopped (status={amr['status']})")
    if amr["upper_busy"]:
        raise ApiError("UPPER_BUSY", f"AMR {amr['amr_id']} upper module task not complete")
    if amr["active_run_name"]:
        raise ApiError("ROBOT_BUSY", f"AMR {amr['amr_id']} already running {amr['active_run_name']}")


async def cmd_move_to_zone(args):
    amr_id = args.get("amr_id")
    zone = args.get("zone")
    if amr_id is None or zone is None:
        raise ApiError("BAD_REQUEST", "amr_id and zone required")
    amr = _amr(amr_id)
    if zone not in ZONES:
        raise ApiError("BAD_REQUEST", f"unknown zone={zone}")
    _check_move_ready(amr)
    asyncio.create_task(_simulate_move(amr_id, zone))
    return {}


async def _drive_to_zone(amr_id: int, zone: int) -> bool:
    """v_amr 에 실제 목표(zone 좌표)를 보내고 도착(0x1D=4)을 폴링한다.
    성공하면 AMRS[amr_id] 의 위치/배터리도 v_amr 의 실측값으로 갱신한다."""
    z = ZONES[zone]
    x, y, heading = z["x"], z["y"], z["heading"]
    try:
        await send_target_pose(V_AMR_HOST, V_AMR_HTTP_PORT, amr_id, x, y, heading)
    except (ConnectionError, asyncio.TimeoutError, OSError) as e:
        log.warning(f"v_amr 목표 전송 실패: {e}")
        return False

    timeout = RUN_CONFIG["zone_arrival_timeout"]
    try:
        arrived = await wait_until_arrived(V_AMR_HOST, V_AMR_STATUS_PORT, V_AMR_AUTH, timeout_sec=timeout)
    except asyncio.TimeoutError:
        log.warning(f"AMR {amr_id} zone={zone} 도착 대기 타임아웃({timeout}s)")
        return False

    try:
        status = await poll_robot_status(V_AMR_HOST, V_AMR_STATUS_PORT, V_AMR_AUTH)
        AMRS[amr_id]["battery"] = round(status["battery"] * 100)
    except (ConnectionError, asyncio.TimeoutError, OSError):
        pass  # 배터리 갱신 실패는 이동 성공/실패 판정에 영향 없음

    return arrived


async def _simulate_move(amr_id, zone):
    amr = AMRS[amr_id]
    amr["status"] = "MOV"
    await send_evt("amr_status", {"amr_id": amr_id, "status": "MOV"})
    arrived = await _drive_to_zone(amr_id, zone)
    if arrived:
        amr["zone_no"] = zone
        amr["status"] = "STP"
        await send_evt("amr_status", {"amr_id": amr_id, "status": "STP"})
    else:
        amr["status"] = "ERR"
        await send_evt("amr_status", {"amr_id": amr_id, "status": "ERR"})


async def cmd_halt(args):
    amr_id = args.get("amr_id")
    if amr_id is None:
        raise ApiError("BAD_REQUEST", "amr_id required")
    amr = _amr(amr_id)
    run_id = _active_run_id_for(amr_id)
    task = RUN_TASKS.get(run_id)
    if task and not task.done():
        task.cancel()
    amr["status"] = "STP"
    amr["active_run_name"] = ""
    amr["upper_busy"] = False
    await send_evt("amr_status", {"amr_id": amr_id, "status": "STP"})
    return {}


async def cmd_suspend(args):
    amr_id = args.get("amr_id")
    if amr_id is None:
        raise ApiError("BAD_REQUEST", "amr_id required")
    _amr(amr_id)
    return {}


async def cmd_resume(args):
    amr_id = args.get("amr_id")
    if amr_id is None:
        raise ApiError("BAD_REQUEST", "amr_id required")
    _amr(amr_id)
    return {}


async def cmd_charge(args):
    amr_id = args.get("amr_id")
    if amr_id is None:
        raise ApiError("BAD_REQUEST", "amr_id required")
    _amr(amr_id)
    asyncio.create_task(_simulate_charge(amr_id))
    return {}


async def _simulate_charge(amr_id):
    amr = AMRS[amr_id]
    await asyncio.sleep(3.0)
    amr["battery"] = 100
    await send_evt("charge_done", {"amr_id": amr_id})


# --------------------------------------------------------------------------- §4.2 조회
async def cmd_list_amrs(args):
    return {"amrs": [{k: v for k, v in a.items() if k != "upper_busy"} for a in AMRS.values()]}


async def cmd_get_amr(args):
    amr_id = args.get("amr_id")
    if amr_id is None:
        raise ApiError("BAD_REQUEST", "amr_id required")
    a = _amr(amr_id)
    return {k: v for k, v in a.items() if k != "upper_busy"}


async def cmd_list_zones(args):
    return {"zones": list(ZONES.values())}


# --------------------------------------------------------------------------- §4.3 카탈로그 관리
async def cmd_list_actions(args):
    return {"actions": list(ACTIONS.values())}


async def cmd_get_action(args):
    aid = args.get("action_id")
    a = ACTIONS.get(aid)
    if not a:
        raise ApiError("NOT_FOUND", f"action_id={aid} not found")
    return dict(a)


async def cmd_create_action(args):
    name = args.get("name")
    if not name:
        raise ApiError("BAD_REQUEST", "name required")
    if any(a["name"] == name for a in ACTIONS.values()):
        raise ApiError("CONFLICT", f"action name already exists: {name}")
    aid = next(_action_id_seq)
    a = {"action_id": aid, "name": name, "description": args.get("description", ""),
         "ctrl_value": args.get("ctrl_value", 0)}
    ACTIONS[aid] = a
    return dict(a)


async def cmd_update_action(args):
    aid = args.get("action_id")
    a = ACTIONS.get(aid)
    if not a:
        raise ApiError("NOT_FOUND", f"action_id={aid} not found")
    new_name = args.get("name")
    if new_name and any(x["name"] == new_name and x["action_id"] != aid for x in ACTIONS.values()):
        raise ApiError("CONFLICT", f"action name already exists: {new_name}")
    if new_name:
        a["name"] = new_name
    if "description" in args and args["description"] is not None:
        a["description"] = args["description"]
    if "ctrl_value" in args and args["ctrl_value"] is not None:
        a["ctrl_value"] = args["ctrl_value"]
    return dict(a)


async def cmd_delete_action(args):
    aid = args.get("action_id")
    if aid not in ACTIONS:
        raise ApiError("NOT_FOUND", f"action_id={aid} not found")
    for u in UNITS.values():
        if aid in u["actions"]:
            raise ApiError("CONFLICT", f"action_id={aid} referenced by unit {u['unit_id']}")
    del ACTIONS[aid]
    return {}


def _unit_view(u):
    unit_actions = [{"action_id": aid, "name": ACTIONS[aid]["name"]} for aid in u["actions"] if aid in ACTIONS]
    return {**u, "actions": unit_actions}


async def cmd_list_units(args):
    return {"units": [_unit_view(u) for u in UNITS.values()]}


async def cmd_get_unit(args):
    uid = args.get("unit_id")
    u = UNITS.get(uid)
    if not u:
        raise ApiError("NOT_FOUND", f"unit_id={uid} not found")
    return _unit_view(u)


async def cmd_create_unit(args):
    name = args.get("name")
    if not name:
        raise ApiError("BAD_REQUEST", "name required")
    if any(u["name"] == name for u in UNITS.values()):
        raise ApiError("CONFLICT", f"unit name already exists: {name}")
    uid = next(_unit_id_seq)
    actions = [int(a) for a in args.get("actions", []) if a is not None]
    for a in actions:
        if a not in ACTIONS:
            raise ApiError("BAD_REQUEST", f"unknown action_id={a}")
    u = {"unit_id": uid, "name": name, "move_zone": args.get("move_zone"),
         "description": args.get("description", ""), "actions": actions}
    UNITS[uid] = u
    return dict(u)


async def cmd_update_unit(args):
    uid = args.get("unit_id")
    u = UNITS.get(uid)
    if not u:
        raise ApiError("NOT_FOUND", f"unit_id={uid} not found")
    new_name = args.get("name")
    if new_name and any(x["name"] == new_name and x["unit_id"] != uid for x in UNITS.values()):
        raise ApiError("CONFLICT", f"unit name already exists: {new_name}")
    if new_name:
        u["name"] = new_name
    if "move_zone" in args and args["move_zone"] is not None:
        u["move_zone"] = args["move_zone"]
    if "description" in args and args["description"] is not None:
        u["description"] = args["description"]
    if "actions" in args and args["actions"] is not None:
        actions = [int(a) for a in args["actions"] if a is not None]
        for a in actions:
            if a not in ACTIONS:
                raise ApiError("BAD_REQUEST", f"unknown action_id={a}")
        u["actions"] = actions
    return dict(u)


async def cmd_delete_unit(args):
    uid = args.get("unit_id")
    if uid not in UNITS:
        raise ApiError("NOT_FOUND", f"unit_id={uid} not found")
    for s in SCENARIOS.values():
        if uid in s["units"]:
            raise ApiError("CONFLICT", f"unit_id={uid} referenced by scenario {s['scenario_id']}")
    del UNITS[uid]
    return {}


def _expand_scenario(s):
    units_out = []
    for uid in s["units"]:
        u = UNITS.get(uid)
        if not u:
            continue
        unit_actions = [{"action_id": aid, "name": ACTIONS[aid]["name"]}
                         for aid in u["actions"] if aid in ACTIONS]
        units_out.append({"unit_id": u["unit_id"], "name": u["name"],
                           "move_zone": u["move_zone"], "actions": unit_actions})
    return {"scenario_id": s["scenario_id"], "name": s["name"],
            "description": s["description"], "units": units_out}


async def cmd_list_scenarios(args):
    return {"scenarios": [_expand_scenario(s) for s in SCENARIOS.values()]}


async def cmd_get_scenario(args):
    sid = args.get("scenario_id")
    s = SCENARIOS.get(sid)
    if not s:
        raise ApiError("NOT_FOUND", f"scenario_id={sid} not found")
    return _expand_scenario(s)


async def cmd_create_scenario(args):
    name = args.get("name")
    if not name:
        raise ApiError("BAD_REQUEST", "name required")
    if any(s["name"] == name for s in SCENARIOS.values()):
        raise ApiError("CONFLICT", f"scenario name already exists: {name}")
    units = [int(u) for u in args.get("units", []) if u is not None]
    for u in units:
        if u not in UNITS:
            raise ApiError("BAD_REQUEST", f"unknown unit_id={u}")
    sid = next(_scenario_id_seq)
    s = {"scenario_id": sid, "name": name, "description": args.get("description", ""), "units": units}
    SCENARIOS[sid] = s
    return _expand_scenario(s)


async def cmd_update_scenario(args):
    sid = args.get("scenario_id")
    s = SCENARIOS.get(sid)
    if not s:
        raise ApiError("NOT_FOUND", f"scenario_id={sid} not found")
    new_name = args.get("name")
    if new_name and any(x["name"] == new_name and x["scenario_id"] != sid for x in SCENARIOS.values()):
        raise ApiError("CONFLICT", f"scenario name already exists: {new_name}")
    if new_name:
        s["name"] = new_name
    if "description" in args and args["description"] is not None:
        s["description"] = args["description"]
    if "units" in args and args["units"] is not None:
        units = [int(u) for u in args["units"] if u is not None]
        for u in units:
            if u not in UNITS:
                raise ApiError("BAD_REQUEST", f"unknown unit_id={u}")
        s["units"] = units
    return _expand_scenario(s)


async def cmd_delete_scenario(args):
    sid = args.get("scenario_id")
    if sid not in SCENARIOS:
        raise ApiError("NOT_FOUND", f"scenario_id={sid} not found")
    del SCENARIOS[sid]
    return {}


async def cmd_set_zone(args):
    zno = args.get("zone_no")
    z = ZONES.get(zno)
    if not z:
        raise ApiError("NOT_FOUND", f"zone_no={zno} not found")
    if args.get("type"):
        z["type"] = args["type"]
    if "label" in args and args["label"] is not None:
        z["label"] = args["label"]
    return dict(z)


# --------------------------------------------------------------------------- §4.4 run 실행
def _active_run_id_for(amr_id):
    for rid, r in RUNS.items():
        if r["amr_id"] == amr_id and r["state"] == "RUN":
            return rid
    return None


async def cmd_run_scenario(args):
    amr_id = args.get("amr_id")
    scenario_id = args.get("scenario_id")
    if amr_id is None or scenario_id is None:
        raise ApiError("BAD_REQUEST", "amr_id and scenario_id required")
    amr = _amr(amr_id)
    scenario = SCENARIOS.get(scenario_id)
    if not scenario:
        raise ApiError("BAD_REQUEST", f"unknown scenario_id={scenario_id}")
    _check_move_ready(amr)
    if amr["battery"] <= POLICY["low_battery_threshold"]:
        raise ApiError("ROBOT_BUSY", f"AMR {amr_id} battery too low ({amr['battery']}%)")

    run_id = next(_run_id_seq)
    total = len(scenario["units"])
    RUNS[run_id] = {
        "run_id": run_id, "amr_id": amr_id, "scenario_id": scenario_id,
        "state": "RUN", "step_index": 0, "total": total,
        "started_at": now_iso(), "fail_code": None, "fail_detail": None,
    }
    amr["active_run_name"] = scenario["name"]
    task = asyncio.create_task(_execute_run(run_id))
    RUN_TASKS[run_id] = task
    return {"run_id": run_id}


async def _execute_run(run_id):
    run = RUNS[run_id]
    amr_id = run["amr_id"]
    amr = AMRS[amr_id]
    scenario = SCENARIOS[run["scenario_id"]]
    try:
        for idx, unit_id in enumerate(scenario["units"]):
            unit = UNITS[unit_id]

            # MOVE 단계 — v_amr 에 실제 목표 전송 + 도착(0x1D=4) 폴링
            amr["status"] = "MOV"
            await send_evt("amr_status", {"amr_id": amr_id, "status": "MOV"})
            arrived = await _drive_to_zone(amr_id, unit["move_zone"])
            if not arrived:
                await _fail_run(run_id, "ARRIVAL_TIMEOUT", f"zone={unit['move_zone']}")
                return
            amr["zone_no"] = unit["move_zone"]

            # 상부 ACTION 단계 — action 마다 ctrl_value(ms) 만큼 대기 (WAIT)
            if unit["actions"]:
                amr["status"] = "WAIT"
                amr["upper_busy"] = True
                await send_evt("amr_status", {"amr_id": amr_id, "status": "WAIT"})
                for action_id in unit["actions"]:
                    wait_sec = ACTIONS[action_id]["ctrl_value"] / 1000.0
                    try:
                        await asyncio.wait_for(asyncio.sleep(wait_sec),
                                                timeout=RUN_CONFIG["action_step_timeout"])
                    except asyncio.TimeoutError:
                        amr["upper_busy"] = False
                        await _fail_run(run_id, "UPPER_ACTION_TIMEOUT", f"action_id={action_id}")
                        return
                amr["upper_busy"] = False

            run["step_index"] = idx + 1

        amr["status"] = "STP"
        amr["active_run_name"] = ""
        await send_evt("amr_status", {"amr_id": amr_id, "status": "STP"})
        run["state"] = "DONE"
        await send_evt("run_done", {"run_id": run_id, "amr_id": amr_id})

    except asyncio.CancelledError:
        run["state"] = "CNCL"
        amr["status"] = "STP"
        amr["active_run_name"] = ""
        amr["upper_busy"] = False
        raise


async def _fail_run(run_id, fail_code, fail_detail):
    run = RUNS[run_id]
    amr = AMRS[run["amr_id"]]
    run["state"] = "FAIL"
    run["fail_code"] = fail_code
    run["fail_detail"] = fail_detail
    amr["status"] = "ERR"
    amr["active_run_name"] = ""
    await send_evt("amr_status", {"amr_id": amr["amr_id"], "status": "ERR"})
    await send_evt("run_failed", {"run_id": run_id, "amr_id": amr["amr_id"],
                                   "reason": fail_code.lower().replace("_", " "),
                                   "fail_code": fail_code, "fail_detail": fail_detail})


async def cmd_cancel_run(args):
    run_id = args.get("run_id")
    run = RUNS.get(run_id)
    if not run:
        raise ApiError("BAD_REQUEST", f"unknown run_id={run_id}")
    task = RUN_TASKS.get(run_id)
    if task and not task.done():
        task.cancel()
    run["state"] = "CNCL"
    amr = AMRS.get(run["amr_id"])
    if amr:
        amr["active_run_name"] = ""
        amr["upper_busy"] = False
    return {}


async def cmd_get_run(args):
    run_id = args.get("run_id")
    run = RUNS.get(run_id)
    if not run:
        raise ApiError("BAD_REQUEST", f"unknown run_id={run_id}")
    return dict(run)


async def cmd_list_runs(args):
    return {"runs": [r for r in RUNS.values() if r["state"] == "RUN"]}


# --------------------------------------------------------------------------- §4.5 정책/실행설정
async def cmd_get_policy(args):
    return dict(POLICY)


async def cmd_set_policy(args):
    required = ["low_battery_threshold", "full_charge_threshold", "critical_threshold",
                "charge_timeout", "auto_resume"]
    for k in required:
        if k not in args:
            raise ApiError("BAD_REQUEST", f"missing field: {k}")
    POLICY.update({k: args[k] for k in required})
    return dict(POLICY)


async def cmd_get_run_config(args):
    return dict(RUN_CONFIG)


async def cmd_set_run_config(args):
    required = ["action_max_retries", "action_retry_delay", "task_timeout",
                "zone_arrival_timeout", "action_step_timeout"]
    for k in required:
        if k not in args:
            raise ApiError("BAD_REQUEST", f"missing field: {k}")
    if args["task_timeout"] <= 0 or args["zone_arrival_timeout"] <= 0 or args["action_step_timeout"] <= 0:
        raise ApiError("BAD_REQUEST", "timeout fields must be > 0")
    RUN_CONFIG.update({k: args[k] for k in required})
    return dict(RUN_CONFIG)


COMMANDS = {
    "heartbeat": cmd_heartbeat,
    "move_to_zone": cmd_move_to_zone,
    "halt": cmd_halt,
    "suspend": cmd_suspend,
    "resume": cmd_resume,
    "charge": cmd_charge,
    "list_amrs": cmd_list_amrs,
    "get_amr": cmd_get_amr,
    "list_zones": cmd_list_zones,
    "list_actions": cmd_list_actions,
    "get_action": cmd_get_action,
    "create_action": cmd_create_action,
    "update_action": cmd_update_action,
    "delete_action": cmd_delete_action,
    "list_units": cmd_list_units,
    "get_unit": cmd_get_unit,
    "create_unit": cmd_create_unit,
    "update_unit": cmd_update_unit,
    "delete_unit": cmd_delete_unit,
    "list_scenarios": cmd_list_scenarios,
    "get_scenario": cmd_get_scenario,
    "create_scenario": cmd_create_scenario,
    "update_scenario": cmd_update_scenario,
    "delete_scenario": cmd_delete_scenario,
    "set_zone": cmd_set_zone,
    "run_scenario": cmd_run_scenario,
    "cancel_run": cmd_cancel_run,
    "get_run": cmd_get_run,
    "list_runs": cmd_list_runs,
    "get_policy": cmd_get_policy,
    "set_policy": cmd_set_policy,
    "get_run_config": cmd_get_run_config,
    "set_run_config": cmd_set_run_config,
}


async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    global CURRENT_WRITER, CURRENT_CLIENT_ID
    CURRENT_CLIENT_ID += 1
    my_id = CURRENT_CLIENT_ID
    peer = writer.get_extra_info("peername")
    log.info(f"클라이언트 #{my_id} 접속: {peer} (latest-wins)")

    if CURRENT_WRITER is not None and CURRENT_WRITER is not writer:
        try:
            CURRENT_WRITER.close()
        except Exception:
            pass
    CURRENT_WRITER = writer

    try:
        while True:
            try:
                msg = await read_frame(reader)
            except asyncio.IncompleteReadError:
                log.info(f"클라이언트 #{my_id} 연결 종료 (EOF)")
                break
            except ConnectionError as e:
                log.warning(f"클라이언트 #{my_id} 프레임 동기 오류: {e} -> 연결 종료")
                break
            except ValueError as e:
                log.warning(f"클라이언트 #{my_id} 본문 파싱 오류: {e} -> 프레임만 폐기, 연결 유지")
                continue

            if msg.get("type") != "REQ":
                await send_json(writer, err("BAD_REQUEST", "type must be REQ"))
                continue

            log_req(log, msg)
            command = msg.get("command")
            args = msg.get("args", {}) or {}
            fn = COMMANDS.get(command)
            if fn is None:
                response = err("BAD_REQUEST", f"unsupported command: {command}")
            else:
                try:
                    data = await fn(args)
                    response = ok(data)
                except ApiError as e:
                    response = err(e.code, e.message)
                except Exception as e:
                    log.exception(f"명령 처리 중 내부 오류: {command}")
                    response = err("INTERNAL", str(e))

            if CURRENT_WRITER is writer:
                await send_json(writer, response, command=command)
    finally:
        if CURRENT_WRITER is writer:
            CURRENT_WRITER = None
        try:
            writer.close()
        except Exception:
            pass
        log.info(f"클라이언트 #{my_id} 연결 정리 완료")


async def main():
    server = await asyncio.start_server(handle_client, HOST, PORT)
    log.info(f"RMS 목서버 기동: {HOST}:{PORT}")
    log.info(f"v_amr 연동: HTTP {V_AMR_HOST}:{V_AMR_HTTP_PORT} · UDP status={V_AMR_STATUS_PORT}")
    log.info(f"시드 데이터: actions={list(ACTIONS.keys())} units={list(UNITS.keys())} "
             f"scenarios={list(SCENARIOS.keys())}")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
