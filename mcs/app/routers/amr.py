from typing import List

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..deps import call_rms, get_rms_client
from ..schemas import RMS_ERROR_RESPONSES, AmrOut, EmptyOut, ZoneOut
from ..state import state

router = APIRouter()
ERR = RMS_ERROR_RESPONSES


class ZoneMoveReq(BaseModel):
    zone: int


@router.get("", response_model=List[AmrOut], responses=ERR)
async def list_amrs(rms=Depends(get_rms_client)):
    """[3-5] 전체 AMR 상태 목록 (RMS 직접 조회, §4.2 list_amrs)."""
    data = await call_rms(rms, "list_amrs")
    return data["amrs"]


@router.get("/zones/list", response_model=List[ZoneOut], responses=ERR)
async def list_zones(rms=Depends(get_rms_client)):
    """[3-8] 전체 환경 맵 인프라 구역 조회 (§4.2 list_zones)."""
    data = await call_rms(rms, "list_zones")
    return data["zones"]


@router.get("/{amr_id}", response_model=AmrOut, responses=ERR)
async def get_amr(amr_id: int, rms=Depends(get_rms_client)):
    """[3-6] 단일 AMR 원본 상세 조회 (RMS 직접 조회, §4.2 get_amr)."""
    return await call_rms(rms, "get_amr", {"amr_id": amr_id})


@router.get("/{amr_id}/cached")
async def get_amr_cached(amr_id: int):
    """[3-7] MCS 내부 메모리 캐시 상태 조회 (EVT 로 갱신된 캐시, RMS 호출 없음).

    RMS 이벤트가 아직 한 번도 안 왔으면 빈 객체 `{}` 를 반환한다(AmrOut 스키마를
    강제하지 않는 이유 — 필드가 부분적으로만 채워질 수 있다).
    """
    return state.amr_cache.get(amr_id, {})


@router.post("/{amr_id}/move", response_model=EmptyOut, responses=ERR)
async def move_to_zone(amr_id: int, body: ZoneMoveReq, rms=Depends(get_rms_client)):
    """[3-1] 단발성 특정 존 이동 지시 (§4.1 move_to_zone).
    이동 가능 조건 미충족 시 ROBOT_BUSY/UPPER_BUSY/STATE_UNAVAILABLE."""
    return await call_rms(rms, "move_to_zone", {"amr_id": amr_id, "zone": body.zone})


@router.post("/{amr_id}/halt", response_model=EmptyOut, responses=ERR)
async def halt(amr_id: int, rms=Depends(get_rms_client)):
    """[3-2] 긴급 하드웨어 비상 정지 (§4.1 halt). 이동 가능 조건과 무관하게 항상 허용."""
    return await call_rms(rms, "halt", {"amr_id": amr_id})


@router.post("/{amr_id}/suspend", response_model=EmptyOut, responses=ERR)
async def suspend(amr_id: int, rms=Depends(get_rms_client)):
    """[3-3] 일시중지 (§4.1 suspend)."""
    return await call_rms(rms, "suspend", {"amr_id": amr_id})


@router.post("/{amr_id}/resume", response_model=EmptyOut, responses=ERR)
async def resume(amr_id: int, rms=Depends(get_rms_client)):
    """[3-3] 작업 재개 (§4.1 resume)."""
    return await call_rms(rms, "resume", {"amr_id": amr_id})


@router.post("/{amr_id}/charge", response_model=EmptyOut, responses=ERR)
async def charge(amr_id: int, rms=Depends(get_rms_client)):
    """[3-4] 강제 충전 이탈 지시 (§4.1 charge)."""
    return await call_rms(rms, "charge", {"amr_id": amr_id})
