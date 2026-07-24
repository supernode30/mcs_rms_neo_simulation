import time
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Request

from ..deps import call_rms, get_rms_client
from ..schemas import HealthOut, HeartbeatOut
from ..state import state

router = APIRouter()


@router.get("/health", response_model=HealthOut)
async def health(request: Request):
    """[4-3-1] 상위 MCS 서버 생존 여부 및 RMS 소켓 채널 바인딩 확인."""
    rms = request.app.state.rms_client
    return {
        "mcs": "alive",
        "rms_connected": state.rms_connected,
        "rms_host": rms.host,
        "rms_port": rms.port,
        "last_error": rms.last_error,
    }


@router.post("/heartbeat", response_model=HeartbeatOut)
async def heartbeat(rms=Depends(get_rms_client)):
    """[4-3-2] 풀링형 하트비트 트래픽 전달 테스트 (§4.1 heartbeat, RES(ok) 수신으로 생존 확인)."""
    t0 = time.monotonic()
    await call_rms(rms, "heartbeat")
    rtt_ms = round((time.monotonic() - t0) * 1000, 1)
    return {"ok": True, "rtt_ms": rtt_ms}


@router.get("/events", response_model=List[Dict[str, Any]])
async def events():
    """[4-3-3] 최근 내부 채널을 통해 흘러간 최대 500건 비동기 이벤트 이력 로그 열람.

    이벤트 종류(amr_status/charge_needed/charge_done/run_done/run_failed)마다
    data 필드 모양이 다르므로 엄격한 스키마 대신 자유 형식 dict 배열로 둔다.
    """
    return state.event_log
