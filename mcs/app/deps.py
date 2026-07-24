from fastapi import HTTPException, Request

from .rms_client import RmsClientError

# RMS §6 오류 코드 -> HTTP 상태코드 매핑
_STATUS_MAP = {
    "BAD_REQUEST": 400,
    "NOT_FOUND": 404,
    "CONFLICT": 409,
    "ROBOT_BUSY": 409,
    "UPPER_BUSY": 409,
    "STATE_UNAVAILABLE": 409,
    "CONTROL_UNAVAILABLE": 503,
    "CONTROL_TIMEOUT": 504,
    "INTERNAL": 500,
}


def get_rms_client(request: Request):
    return request.app.state.rms_client


def get_ammr_server(request: Request):
    return request.app.state.ammr_server


async def call_rms(rms_client, command: str, args: dict | None = None):
    """RMS REQ 호출 후 RmsClientError 를 적절한 HTTP 상태코드로 변환해 raise."""
    try:
        return await rms_client.request(command, args or {})
    except RmsClientError as e:
        status = _STATUS_MAP.get(e.code, 400)
        raise HTTPException(status_code=status, detail={"code": e.code, "message": e.message})
