from typing import Any, Dict

from ammr_protocol_common import ObjectId
from ammr_protocol_common.message_ids import ArmGripper, ArmSystem, ArmTask
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from .. import ammr_encode
from ..ammr_decode import AMMR_PROTOCOL_VERSION_LABEL, navigation_view, status_view
from ..deps import get_ammr_server
from ..schemas import (
    AMMR_ERROR_RESPONSES, AmmrBmsOut, AmmrHealthOut, AmmrNavigationOut, AmmrStatusOut, AmmrSystemOut, EmptyOut,
)
from ..state import state

router = APIRouter()
ERR = AMMR_ERROR_RESPONSES


# =========================================================================
# 1. AMR API — Web Front API pptx §1 그대로 (per-robot 엔드포인트)
# =========================================================================
def _amr_view(ammr_id: int) -> dict:
    if ammr_id not in state.ammr_robots:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"ammr_id={ammr_id} 데이터 없음"})
    return state.ammr_objects(ammr_id).get("amr", {})


@router.get("/{ammr_id}/amr/system", response_model=AmmrSystemOut, responses=ERR)
async def amr_system(ammr_id: int):
    """1-1. 로봇 연결 상태 및 소프트웨어 버전 조회."""
    r = state.ammr_robots.get(ammr_id)
    return {
        "robot_id": ammr_id,
        "version": AMMR_PROTOCOL_VERSION_LABEL,
        "connection": {
            "is_connected": state.ammr_is_connected(ammr_id),
            "last_heartbeat": (r or {}).get("last_heartbeat_ms"),
            "seq_num": (r or {}).get("seq_num"),
        },
    }


@router.get("/{ammr_id}/amr/navigation", response_model=AmmrNavigationOut, responses=ERR)
async def amr_navigation(ammr_id: int):
    """1-2. 실시간 로봇 위치 및 주행 상태 조회 (GET). 실시간 push 가 필요하면
    WS(`GET /{ammr_id}/amr/navigation/ws`)를 쓴다 — 둘 다 동일 스키마."""
    return navigation_view(_amr_view(ammr_id))


@router.get("/{ammr_id}/amr/status", response_model=AmmrStatusOut, responses=ERR)
async def amr_status(ammr_id: int):
    """1-3. 속도, 동작 모드, 위치 추정 상태 조회 (GET). WS는 `/{ammr_id}/amr/status/ws`."""
    return status_view(_amr_view(ammr_id))


@router.get("/{ammr_id}/amr/bms", response_model=AmmrBmsOut, responses=ERR)
async def amr_bms(ammr_id: int):
    """1-4. 배터리 잔량 조회."""
    amr = _amr_view(ammr_id)
    batt = amr.get("battery_status", {})
    chg = amr.get("charging_status", {})
    return {
        "battery_level": batt.get("battery_percent", 0.0),
        "charging_status": 1 if chg.get("charging") else 0,
    }


# =========================================================================
# 1-WS. AMR Navigation/Status 실시간 push — pptx "GET 또는 WS" 대응
# =========================================================================
# 연결 즉시 현재 캐시값을 1회 보내고, 이후 새 프레임이 들어올 때마다(ammr_server.py에서)
# push 한다. 클라이언트→서버 방향 메시지는 사용하지 않으므로 receive 는 연결 유지·종료
# 감지용으로만 쓴다.
@router.websocket("/{ammr_id}/amr/navigation/ws")
async def amr_navigation_ws(websocket: WebSocket, ammr_id: int):
    await websocket.accept()
    state.ws_subscribe("navigation", ammr_id, websocket)
    try:
        await websocket.send_json(navigation_view(state.ammr_objects(ammr_id).get("amr", {})))
        while True:
            await websocket.receive_text()  # 클라이언트가 아무것도 안 보내면 여기서 대기, 끊기면 예외
    except WebSocketDisconnect:
        pass
    finally:
        state.ws_unsubscribe("navigation", ammr_id, websocket)


@router.websocket("/{ammr_id}/amr/status/ws")
async def amr_status_ws(websocket: WebSocket, ammr_id: int):
    await websocket.accept()
    state.ws_subscribe("status", ammr_id, websocket)
    try:
        await websocket.send_json(status_view(state.ammr_objects(ammr_id).get("amr", {})))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        state.ws_unsubscribe("status", ammr_id, websocket)


# =========================================================================
# 5. Arm TX API — MCS -> ammr_client(0x1C 로봇팔) 명령 발신
# (pptx 에는 없는, 이번 정합 작업으로 신규 추가하는 구간. AMMR v0.4 §5.3 그대로.)
# =========================================================================
class GripperSetPositionReq(BaseModel):
    position: float
    speed: float = 0.1


class TaskCommandReq(BaseModel):
    cmd: int  # 0=START 1=STOP 2=PAUSE 3=RESUME (ammr_encode.TASK_CMD_*)


class MoveToPoseReq(BaseModel):
    x: float
    y: float
    z: float
    roll: float = 0.0
    pitch: float = 0.0
    yaw: float = 0.0
    speed: float = 0.1


async def _send_or_503(ammr_server, ammr_id: int, object_id: int, category: int, msg_id: int,
                        payload: bytes = b"") -> dict:
    ok = await ammr_server.send_command(ammr_id, object_id, category, msg_id, payload)
    if not ok:
        raise HTTPException(status_code=503, detail={
            "code": "AMMR_NOT_CONNECTED",
            "message": f"ammr_id={ammr_id} 에 해당하는 ammr_client 연결이 없습니다",
        })
    return {}


@router.post("/{ammr_id}/arm/gripper/open", response_model=EmptyOut, responses=ERR)
async def arm_gripper_open(ammr_id: int, ammr_server=Depends(get_ammr_server)):
    """5-1. GRIPPER_OPEN(0x0201) 전송."""
    return await _send_or_503(ammr_server, ammr_id, ObjectId.ARM, ArmGripper.CATEGORY,
                               ArmGripper.GRIPPER_OPEN, ammr_encode.encode_gripper_open())


@router.post("/{ammr_id}/arm/gripper/close", response_model=EmptyOut, responses=ERR)
async def arm_gripper_close(ammr_id: int, ammr_server=Depends(get_ammr_server)):
    """5-2. GRIPPER_CLOSE(0x0202) 전송."""
    return await _send_or_503(ammr_server, ammr_id, ObjectId.ARM, ArmGripper.CATEGORY,
                               ArmGripper.GRIPPER_CLOSE, ammr_encode.encode_gripper_close())


@router.post("/{ammr_id}/arm/gripper/position", response_model=EmptyOut, responses=ERR)
async def arm_gripper_set_position(ammr_id: int, body: GripperSetPositionReq, ammr_server=Depends(get_ammr_server)):
    """5-3. GRIPPER_SET_POSITION(0x0204) 전송."""
    return await _send_or_503(ammr_server, ammr_id, ObjectId.ARM, ArmGripper.CATEGORY,
                               ArmGripper.GRIPPER_SET_POSITION,
                               ammr_encode.encode_gripper_set_position(body.position, body.speed))


@router.post("/{ammr_id}/arm/task_command", response_model=EmptyOut, responses=ERR)
async def arm_task_command(ammr_id: int, body: TaskCommandReq, ammr_server=Depends(get_ammr_server)):
    """5-4. TASK_COMMAND(0x0401) 전송 — START/STOP/PAUSE/RESUME."""
    return await _send_or_503(ammr_server, ammr_id, ObjectId.ARM, ArmTask.CATEGORY,
                               ArmTask.TASK_COMMAND, ammr_encode.encode_task_command(body.cmd))


@router.post("/{ammr_id}/arm/move_to_pose", response_model=EmptyOut, responses=ERR)
async def arm_move_to_pose(ammr_id: int, body: MoveToPoseReq, ammr_server=Depends(get_ammr_server)):
    """5-5. MOVE_TO_POSE(0x0405, 문서상 명칭 MOVE_TO_TARGET) 전송."""
    return await _send_or_503(ammr_server, ammr_id, ObjectId.ARM, ArmTask.CATEGORY, ArmTask.MOVE_TO_POSE,
                               ammr_encode.encode_move_to_pose(body.x, body.y, body.z,
                                                                body.roll, body.pitch, body.yaw, body.speed))


@router.post("/{ammr_id}/arm/version_request", response_model=EmptyOut, responses=ERR)
async def arm_version_request(ammr_id: int, ammr_server=Depends(get_ammr_server)):
    """5-6. VERSION_REQUEST(0x0101) 전송 — 응답(VERSION_INFO)은 기존 RX 캐시로 확인."""
    return await _send_or_503(ammr_server, ammr_id, ObjectId.ARM, ArmSystem.CATEGORY,
                               ArmSystem.VERSION_REQUEST, ammr_encode.encode_version_request())


# =========================================================================
# 디버그/확장용 — object 캐시 원본 그대로 조회 (pptx 범위 밖, 개발 편의용)
# =========================================================================
@router.get("/health", response_model=AmmrHealthOut)
async def ammr_health():
    """AMMR client 접속 여부 + 누적 수신 프레임 수 + 연결된 로봇 id 목록."""
    return {
        "ammr_connected": state.ammr_connected,
        "frames_total": state.ammr_frame_count,
        "robots": {str(rid): state.ammr_is_connected(rid) for rid in state.ammr_robots},
    }


@router.get("/{ammr_id}/status", response_model=Dict[str, Dict[str, Any]])
async def ammr_all_objects(ammr_id: int):
    """0x1A(메인제어기)/0x1B(AMR)/0x1C(로봇팔) 전체 캐시 원본 (디버그용, 스키마 미고정)."""
    if ammr_id not in state.ammr_robots:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"ammr_id={ammr_id} 데이터 없음"})
    return state.ammr_objects(ammr_id)


@router.get("/{ammr_id}/main_controller", response_model=Dict[str, Any])
async def ammr_main_controller_status(ammr_id: int):
    """0x1A(메인제어기) 최신 상태 원본 (디버그용, 스키마 미고정)."""
    return state.ammr_objects(ammr_id).get("main_controller", {}) if ammr_id in state.ammr_robots else {}


@router.get("/{ammr_id}/arm", response_model=Dict[str, Any])
async def ammr_arm_status(ammr_id: int):
    """0x1C(로봇팔) 최신 상태 원본 (디버그용, 스키마 미고정)."""
    return state.ammr_objects(ammr_id).get("arm", {}) if ammr_id in state.ammr_robots else {}
