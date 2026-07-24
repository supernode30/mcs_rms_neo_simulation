"""
MCS Server (FastAPI)

RMS(:5009) 와 TCP 로 연동하며, doc1 에 명시된 REST API 를 프론트/운영 도구에 제공한다.
RMS 로부터 받는 EVT 는 내부 캐시(state) 갱신 + 이벤트 로그 적재에 사용된다.
"""
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .ammr_server import AmmrServer
from .logutil import TaggedFormatter
from .rms_client import RmsClient
from .routers import ammr, amr, catalog, policy, run, system
from .state import state

handler = logging.StreamHandler()
handler.setFormatter(TaggedFormatter("MCS", "white"))
logging.basicConfig(level=logging.INFO, handlers=[handler])
log = logging.getLogger("mcs.main")

RMS_HOST = os.environ.get("RMS_HOST", "127.0.0.1")
RMS_PORT = int(os.environ.get("RMS_PORT", "5009"))
AMMR_HOST = os.environ.get("AMMR_HOST", "0.0.0.0")
AMMR_PORT = int(os.environ.get("AMMR_PORT", "7000"))


async def handle_evt(msg: dict):
    """RMS EVT 처리: 내부 캐시 갱신 + 이벤트 로그 적재."""
    event = msg["event"]
    data = msg["data"]
    state.log_event(msg)

    if event == "amr_status":
        state.update_amr(data["amr_id"], status=data["status"])
    elif event == "charge_needed":
        state.update_amr(data["amr_id"], battery=data.get("battery"), charging=True)
        log.warning(f"저배터리 알림: amr_id={data['amr_id']} battery={data.get('battery')}%")
    elif event == "charge_done":
        state.update_amr(data["amr_id"], charging=False)
    elif event == "run_done":
        state.update_run(data["run_id"], state="DONE", amr_id=data["amr_id"])
    elif event == "run_failed":
        state.update_run(data["run_id"], state="FAIL", amr_id=data["amr_id"],
                          fail_code=data.get("fail_code"), fail_detail=data.get("fail_detail"),
                          reason=data.get("reason"))
        log.warning(f"Run 실패: run_id={data['run_id']} fail_code={data.get('fail_code')}")


async def on_connect():
    """§1.1: 재접속 직후 list_amrs/list_runs 로 상태 재동기화."""
    state.rms_connected = True
    log.info("RMS 접속됨 -> 상태 재동기화 수행 (list_amrs, list_runs)")
    try:
        amrs = await rms_client.request("list_amrs", {})
        for a in amrs.get("amrs", []):
            state.amr_cache[a["amr_id"]] = a
    except Exception as e:
        log.warning(f"재동기화 list_amrs 실패: {e}")
    try:
        runs = await rms_client.request("list_runs", {})
        for r in runs.get("runs", []):
            state.run_history[r["run_id"]] = r
    except Exception as e:
        log.warning(f"재동기화 list_runs 실패: {e}")


async def on_disconnect():
    state.rms_connected = False


rms_client = RmsClient(RMS_HOST, RMS_PORT, on_event=handle_evt, on_connect=on_connect, on_disconnect=on_disconnect)


ammr_server = AmmrServer(AMMR_HOST, AMMR_PORT)


@asynccontextmanager
async def lifespan(app: FastAPI):
    rms_client.start()
    await ammr_server.start()
    yield
    await ammr_server.stop()
    await rms_client.stop()


app = FastAPI(title="MCS Server", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.state.rms_client = rms_client
app.state.ammr_server = ammr_server

app.include_router(system.router, prefix="/api/system", tags=["system"])
app.include_router(amr.router, prefix="/api/amr", tags=["amr-control (RMS 채널)"])
app.include_router(catalog.router, prefix="/api/catalog", tags=["catalog (RMS 채널)"])
app.include_router(run.router, prefix="/api/run", tags=["run (RMS 채널)"])
app.include_router(policy.router, prefix="/api/policy", tags=["policy (RMS 채널)"])
app.include_router(ammr.router, prefix="/api/ammr", tags=["amr-telemetry (AMMR 채널)"])

_frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
if _frontend_dir.is_dir():
    app.mount("/ui", StaticFiles(directory=str(_frontend_dir), html=True), name="ui")

_godot_dir = Path(__file__).resolve().parent.parent / "frontend_godot"
if _godot_dir.is_dir():
    app.mount("/twin", StaticFiles(directory=str(_godot_dir), html=True), name="twin")

_dashboard_dir = Path(__file__).resolve().parent.parent / "frontend_dashboard"
if _dashboard_dir.is_dir():
    app.mount("/dashboard", StaticFiles(directory=str(_dashboard_dir), html=True), name="dashboard")


@app.get("/")
async def root():
    """[4-3-4] 엔트리 메인 루트 확인."""
    return {"service": "MCS Server", "rms_connected": state.rms_connected, "docs": "/docs",
            "test_ui": "/ui", "twin": "/twin", "dashboard": "/dashboard"}
