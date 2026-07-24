"""MCS REST API 응답 스키마 (Pydantic response_model).

목적: FastAPI 자동 문서(/docs)가 실제 응답 모양을 정확히 보여주게 해서, 프론트엔드
개발자가 pptx 예시와 실제 응답이 다른 부분(예: unit 의 읽기/쓰기 응답 모양 차이)을
추측하지 않고 스키마로 바로 확인할 수 있게 한다.

핵심 원칙:
- 조회(GET) 응답은 항상 이름이 포함된 확장형(*Out) — 프론트가 추가 조회 없이
  바로 표시할 수 있게.
- 등록/수정(POST/PUT) 응답은 보낸 그대로 ID 배열을 돌려주는 축약형(*WriteOut) —
  pptx 예시와 동일하며, 방금 보낸 값을 그대로 확인하는 용도이므로 이름까지
  다시 조회할 필요가 없다는 의미로 구분해뒀다.
  (scenario 는 write 응답도 항상 확장형이라 별도 WriteOut 이 없다 — RMS 목서버
  구현이 실제로 그렇게 되어 있다.)
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ============================================================================
# 공통 오류 응답 — RMS 경유 엔드포인트가 실패하면 항상 이 모양 (§6 오류코드)
# ============================================================================
class ErrorBody(BaseModel):
    code: str = Field(..., description="NOT_FOUND / CONFLICT / ROBOT_BUSY / UPPER_BUSY / "
                                        "STATE_UNAVAILABLE / CONTROL_UNAVAILABLE / CONTROL_TIMEOUT / "
                                        "BAD_REQUEST / INTERNAL 중 하나")
    message: str


class ErrorResponse(BaseModel):
    detail: ErrorBody


RMS_ERROR_RESPONSES: Dict[int, dict] = {
    400: {"model": ErrorResponse, "description": "BAD_REQUEST — 인자 누락/오류"},
    404: {"model": ErrorResponse, "description": "NOT_FOUND — 대상 없음"},
    409: {"model": ErrorResponse, "description": "CONFLICT / ROBOT_BUSY / UPPER_BUSY / STATE_UNAVAILABLE"},
    503: {"model": ErrorResponse, "description": "CONTROL_UNAVAILABLE — RMS 연결 끊김"},
    504: {"model": ErrorResponse, "description": "CONTROL_TIMEOUT — RMS 응답 타임아웃"},
}

AMMR_ERROR_RESPONSES: Dict[int, dict] = {
    404: {"model": ErrorResponse, "description": "NOT_FOUND — 해당 ammr_id 로 수신된 데이터 없음"},
}


# ============================================================================
# 카탈로그: action
# ============================================================================
class ActionOut(BaseModel):
    action_id: int
    name: str
    description: str = ""
    ctrl_value: int = 0


class ActionRef(BaseModel):
    """Unit/Scenario 조회 응답에 중첩되는 축약형(id+name)."""
    action_id: int
    name: str


# ============================================================================
# 카탈로그: unit
# ============================================================================
class UnitOut(BaseModel):
    """GET(목록/단건) 응답 — actions 는 항상 이름 포함 확장형."""
    unit_id: int
    name: str
    move_zone: Optional[int] = None
    description: str = ""
    actions: List[ActionRef] = []


class UnitWriteOut(BaseModel):
    """POST/PUT 응답 — actions 는 보낸 그대로 ID 배열(에코). pptx 예시와 동일."""
    unit_id: int
    name: str
    move_zone: Optional[int] = None
    description: str = ""
    actions: List[int] = []


# ============================================================================
# 카탈로그: scenario (읽기/쓰기 모두 확장형으로 일관됨)
# ============================================================================
class UnitRef(BaseModel):
    unit_id: int
    name: str
    move_zone: Optional[int] = None
    actions: List[ActionRef] = []


class ScenarioOut(BaseModel):
    scenario_id: int
    name: str
    description: str = ""
    units: List[UnitRef] = []


# ============================================================================
# 카탈로그: zone
# ============================================================================
class ZoneOut(BaseModel):
    zone_no: int
    type: str
    label: str
    x: float
    y: float
    heading: float = 0.0


class EmptyOut(BaseModel):
    """DELETE 등 빈 객체 응답."""
    model_config = {"extra": "allow"}


# ============================================================================
# AMR 제어 (RMS 경유, /api/amr/*)
# ============================================================================
class AmrOut(BaseModel):
    amr_id: int
    status: str = Field(..., description="MOV=이동 · WAIT=상부작업대기 · STP=정지 · ERR=에러")
    battery: int
    zone_no: int
    active_run_name: str = ""


# ============================================================================
# Run (/api/run/*)
# ============================================================================
class RunStartOut(BaseModel):
    run_id: int


class RunDetailOut(BaseModel):
    run_id: int
    amr_id: int
    scenario_id: int
    state: str = Field(..., description="RUN/DONE/FAIL/CNCL/INTR")
    step_index: int
    total: int
    started_at: Optional[str] = None
    fail_code: Optional[str] = None
    fail_detail: Optional[str] = None


class RunHistoryEntryOut(BaseModel):
    """MCS 가 EVT 를 누적해서 자체 보관하는 이력 — RMS의 get_run 과 달리 MCS가
    아는 필드만 채워지므로 run_id 외에는 전부 Optional 이다."""
    run_id: int
    amr_id: Optional[int] = None
    scenario_id: Optional[int] = None
    state: Optional[str] = None
    fail_code: Optional[str] = None
    fail_detail: Optional[str] = None
    reason: Optional[str] = None


# ============================================================================
# 정책 (/api/policy/*)
# ============================================================================
class ChargePolicyOut(BaseModel):
    low_battery_threshold: int
    full_charge_threshold: int
    critical_threshold: int
    charge_timeout: int
    auto_resume: bool


class RunConfigOut(BaseModel):
    action_max_retries: int
    action_retry_delay: float
    task_timeout: int
    zone_arrival_timeout: int
    action_step_timeout: int


# ============================================================================
# 시스템 (/api/system/*)
# ============================================================================
class HealthOut(BaseModel):
    mcs: str
    rms_connected: bool
    rms_host: str
    rms_port: int
    last_error: Optional[str] = None


class HeartbeatOut(BaseModel):
    ok: bool
    rtt_ms: float


# ============================================================================
# AMMR 실시간 (/api/ammr/*) — Web Front API pptx §1 그대로
# ============================================================================
class AmmrConnectionOut(BaseModel):
    is_connected: bool
    last_heartbeat: Optional[int] = None
    seq_num: Optional[int] = None


class AmmrSystemOut(BaseModel):
    robot_id: int
    version: str
    connection: AmmrConnectionOut


class AmmrPoseOut(BaseModel):
    x: float
    y: float
    theta: float


class AmmrNavigationOut(BaseModel):
    status_code: int
    pose: AmmrPoseOut
    plan: list[list[float]] = []  # v0.5: [[x,y], ...] Nav2 /plan 좌표(map 프레임)


class AmmrStatusOut(BaseModel):
    linear_velocity: float
    angular_velocity: float
    operation_mode: int
    localization_status: int


class AmmrBmsOut(BaseModel):
    battery_level: float
    charging_status: int


class AmmrHealthOut(BaseModel):
    ammr_connected: bool
    frames_total: int
    robots: Dict[str, bool]
