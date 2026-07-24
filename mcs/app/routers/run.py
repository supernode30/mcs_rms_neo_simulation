from typing import List

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..deps import call_rms, get_rms_client
from ..schemas import RMS_ERROR_RESPONSES, EmptyOut, RunDetailOut, RunHistoryEntryOut, RunStartOut
from ..state import state

router = APIRouter()
ERR = RMS_ERROR_RESPONSES


class RunScenarioReq(BaseModel):
    amr_id: int
    scenario_id: int


@router.post("/start", response_model=RunStartOut, responses=ERR)
async def run_scenario(body: RunScenarioReq, rms=Depends(get_rms_client)):
    """[2-1] 시나리오 구동 시작 (§4.4 run_scenario) -> run_id 발급.
    진행 상황은 RMS 가 amr_status EVT 로 실시간 통지, 완료 시 run_done/run_failed EVT."""
    data = await call_rms(rms, "run_scenario", body.model_dump())
    state.update_run(data["run_id"], amr_id=body.amr_id, scenario_id=body.scenario_id, state="RUN")
    return data


@router.get("/{run_id}", response_model=RunDetailOut, responses=ERR)
async def get_run(run_id: int, rms=Depends(get_rms_client)):
    """[2-2] 특정 Run 상태 실시간 추적 (진행 중/종료 모두 조회 가능, §4.4 get_run)."""
    return await call_rms(rms, "get_run", {"run_id": run_id})


@router.get("/active/list", response_model=List[RunDetailOut], responses=ERR)
async def list_active_runs(rms=Depends(get_rms_client)):
    """[2-3] 현재 활성화되어 동작 중인 Run 목록 조회 (RMS 는 RUN 상태만 반환, §4.4 list_runs)."""
    return (await call_rms(rms, "list_runs"))["runs"]


@router.post("/{run_id}/cancel", response_model=EmptyOut, responses=ERR)
async def cancel_run(run_id: int, rms=Depends(get_rms_client)):
    """[2-4] 진행 중인 시나리오 강제 취소 (§4.4 cancel_run)."""
    return await call_rms(rms, "cancel_run", {"run_id": run_id})


@router.get("/history/all", response_model=List[RunHistoryEntryOut])
async def run_history():
    """[2-5] 누적 전체 이력 조회.
    RMS 는 종료된 run 이력을 별도 보관하지 않으므로(list_runs 는 RUN만 반환),
    MCS 가 run_done/run_failed EVT 를 누적해온 자체 이력을 반환한다.

    주의: MCS 재시작 시 이 이력은 초기화된다(인메모리 저장). 영구 보관이 필요하면
    DB 연동이 필요하다.
    """
    return list(state.run_history.values())
