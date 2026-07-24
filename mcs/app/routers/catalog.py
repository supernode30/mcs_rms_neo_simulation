from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..deps import call_rms, get_rms_client
from ..schemas import (
    RMS_ERROR_RESPONSES, ActionOut, EmptyOut, ScenarioOut, UnitOut, UnitWriteOut, ZoneOut,
)

router = APIRouter()
ERR = RMS_ERROR_RESPONSES


# ---------------------------------------------------------------------- action
class ActionCreate(BaseModel):
    name: str
    description: Optional[str] = None
    ctrl_value: Optional[int] = None


class ActionUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    ctrl_value: Optional[int] = None


@router.post("/actions", response_model=ActionOut, responses=ERR)
async def create_action(body: ActionCreate, rms=Depends(get_rms_client)):
    """[1-1] Action 등록."""
    return await call_rms(rms, "create_action", body.model_dump(exclude_none=True))


@router.get("/actions", response_model=List[ActionOut], responses=ERR)
async def list_actions(rms=Depends(get_rms_client)):
    """[1-2] Action 목록 조회."""
    return (await call_rms(rms, "list_actions"))["actions"]


@router.get("/actions/{action_id}", response_model=ActionOut, responses=ERR)
async def get_action(action_id: int, rms=Depends(get_rms_client)):
    """[1-3] 특정 Action 상세 조회."""
    return await call_rms(rms, "get_action", {"action_id": action_id})


@router.put("/actions/{action_id}", response_model=ActionOut, responses=ERR)
async def update_action(action_id: int, body: ActionUpdate, rms=Depends(get_rms_client)):
    """[1-4] 특정 Action 정보 수정."""
    args = {"action_id": action_id, **body.model_dump(exclude_none=True)}
    return await call_rms(rms, "update_action", args)


@router.delete("/actions/{action_id}", response_model=EmptyOut, responses=ERR)
async def delete_action(action_id: int, rms=Depends(get_rms_client)):
    """[1-14] Action 삭제 (참조 중이면 CONFLICT)."""
    return await call_rms(rms, "delete_action", {"action_id": action_id})


# ------------------------------------------------------------------------ unit
class UnitCreate(BaseModel):
    name: str
    move_zone: Optional[int] = None
    description: Optional[str] = None
    actions: Optional[List[int]] = None


class UnitUpdate(BaseModel):
    name: Optional[str] = None
    move_zone: Optional[int] = None
    description: Optional[str] = None
    actions: Optional[List[int]] = None


@router.post("/units", response_model=UnitWriteOut, responses=ERR)
async def create_unit(body: UnitCreate, rms=Depends(get_rms_client)):
    """[1-5] Unit 등록 (이동할 Zone + action 묶음).

    응답의 `actions` 는 방금 보낸 ID 배열 그대로 돌아온다(에코). 이름까지 포함된
    형태가 필요하면 바로 이어서 GET /units/{unit_id} 를 호출하면 된다.
    """
    return await call_rms(rms, "create_unit", body.model_dump(exclude_none=True))


@router.get("/units", response_model=List[UnitOut], responses=ERR)
async def list_units(rms=Depends(get_rms_client)):
    """[1-6] Unit 조회. `actions` 는 이름이 포함된 확장형."""
    return (await call_rms(rms, "list_units"))["units"]


@router.get("/units/{unit_id}", response_model=UnitOut, responses=ERR)
async def get_unit(unit_id: int, rms=Depends(get_rms_client)):
    """[1-7] 특정 Unit 상세 조회. `actions` 는 이름이 포함된 확장형(list_units 와 동일)."""
    return await call_rms(rms, "get_unit", {"unit_id": unit_id})


@router.put("/units/{unit_id}", response_model=UnitWriteOut, responses=ERR)
async def update_unit(unit_id: int, body: UnitUpdate, rms=Depends(get_rms_client)):
    """[1-8] Unit 정보 수정. 응답의 `actions` 는 create_unit 과 마찬가지로 ID 에코."""
    args = {"unit_id": unit_id, **body.model_dump(exclude_none=True)}
    return await call_rms(rms, "update_unit", args)


@router.delete("/units/{unit_id}", response_model=EmptyOut, responses=ERR)
async def delete_unit(unit_id: int, rms=Depends(get_rms_client)):
    """[1-14] Unit 삭제 (참조 중이면 CONFLICT)."""
    return await call_rms(rms, "delete_unit", {"unit_id": unit_id})


# -------------------------------------------------------------------- scenario
class ScenarioCreate(BaseModel):
    name: str
    description: Optional[str] = None
    units: Optional[List[int]] = None


class ScenarioUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    units: Optional[List[int]] = None


@router.post("/scenarios", response_model=ScenarioOut, responses=ERR)
async def create_scenario(body: ScenarioCreate, rms=Depends(get_rms_client)):
    """[1-9] Scenario 최종 등록 (unit 묶음). 응답의 `units` 는 항상 이름 포함 확장형."""
    return await call_rms(rms, "create_scenario", body.model_dump(exclude_none=True))


@router.get("/scenarios", response_model=List[ScenarioOut], responses=ERR)
async def list_scenarios(rms=Depends(get_rms_client)):
    """[1-10] Scenario 목록 조회."""
    return (await call_rms(rms, "list_scenarios"))["scenarios"]


@router.get("/scenarios/{scenario_id}", response_model=ScenarioOut, responses=ERR)
async def get_scenario(scenario_id: int, rms=Depends(get_rms_client)):
    """[1-11] 특정 Scenario 상세 조회."""
    return await call_rms(rms, "get_scenario", {"scenario_id": scenario_id})


@router.put("/scenarios/{scenario_id}", response_model=ScenarioOut, responses=ERR)
async def update_scenario(scenario_id: int, body: ScenarioUpdate, rms=Depends(get_rms_client)):
    """[1-12] Scenario 정보 수정."""
    args = {"scenario_id": scenario_id, **body.model_dump(exclude_none=True)}
    return await call_rms(rms, "update_scenario", args)


@router.delete("/scenarios/{scenario_id}", response_model=EmptyOut, responses=ERR)
async def delete_scenario(scenario_id: int, rms=Depends(get_rms_client)):
    """[1-14] Scenario 삭제."""
    return await call_rms(rms, "delete_scenario", {"scenario_id": scenario_id})


# ------------------------------------------------------------------- zone meta
class ZoneUpdate(BaseModel):
    type: Optional[str] = None
    label: Optional[str] = None


@router.put("/zones/{zone_no}", response_model=ZoneOut, responses=ERR)
async def set_zone(zone_no: int, body: ZoneUpdate, rms=Depends(get_rms_client)):
    """[1-13] Zone 메타 정보 수정 (type/label 만, 생성·삭제 없음, §4.3 set_zone)."""
    args = {"zone_no": zone_no, **body.model_dump(exclude_none=True)}
    return await call_rms(rms, "set_zone", args)
