from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..deps import call_rms, get_rms_client
from ..schemas import RMS_ERROR_RESPONSES, ChargePolicyOut, RunConfigOut

router = APIRouter()
ERR = RMS_ERROR_RESPONSES


class PolicyUpdate(BaseModel):
    low_battery_threshold: int
    full_charge_threshold: int
    critical_threshold: int
    charge_timeout: int
    auto_resume: bool


class RunConfigUpdate(BaseModel):
    action_max_retries: int
    action_retry_delay: float
    task_timeout: int
    zone_arrival_timeout: int
    action_step_timeout: int


@router.get("/charge", response_model=ChargePolicyOut, responses=ERR)
async def get_policy(rms=Depends(get_rms_client)):
    """[4-1] 배터리 및 충전 운영 정책 조회 (§4.5 get_policy)."""
    return await call_rms(rms, "get_policy")


@router.put("/charge", response_model=ChargePolicyOut, responses=ERR)
async def set_policy(body: PolicyUpdate, rms=Depends(get_rms_client)):
    """[4-1] 정책 전체 필드 원스톱 리로드 수정 (부분전송 아님, 즉시 핫리로드, §4.5 set_policy)."""
    return await call_rms(rms, "set_policy", body.model_dump())


@router.get("/run-config", response_model=RunConfigOut, responses=ERR)
async def get_run_config(rms=Depends(get_rms_client)):
    """[4-2] 안전 제어 타임아웃 구성 설정 조회 (§4.5 get_run_config)."""
    return await call_rms(rms, "get_run_config")


@router.put("/run-config", response_model=RunConfigOut, responses=ERR)
async def set_run_config(body: RunConfigUpdate, rms=Depends(get_rms_client)):
    """[4-2] 설정 원스톱 일괄 갱신 수정 (부분전송 아님, 즉시 핫리로드, §4.5 set_run_config)."""
    return await call_rms(rms, "set_run_config", body.model_dump())
