# RMS Mock Server

Hills RMS 외부 연동 시스템 API 명세서 **v1.6** (TCP :5009) 을 기준으로 구현한
테스트용 가짜 RMS 서버. 실제 RMS 장비 없이 MCS<->RMS 연동을 검증하기 위한 용도이며,
실제 RMS 가 아니다.

## 구현 범위

| 명세 절 | 내용 |
|---|---|
| §2 | 통신 패킷 프레임 (8바이트 헤더: STX·VER·RESERVED·LENGTH + JSON body) |
| §3 | 메시지 구조 (REQ/RES/EVT) |
| §4.1 | AMR 제어: heartbeat·move_to_zone·halt·suspend·resume·charge |
| §4.2 | 조회: list_amrs·get_amr·list_zones |
| §4.3 | 카탈로그 CRUD: action·unit·scenario·zone |
| §4.4 | run 실행: run_scenario·cancel_run·get_run·list_runs |
| §4.5 | 정책/실행설정: get_policy·set_policy·get_run_config·set_run_config |
| §5 | 이벤트: amr_status·charge_needed·charge_done·run_done·run_failed |
| §6 | 오류 코드: BAD_REQUEST·NOT_FOUND·CONFLICT·ROBOT_BUSY·UPPER_BUSY·STATE_UNAVAILABLE·CONTROL_UNAVAILABLE·CONTROL_TIMEOUT·INTERNAL |

## 주행 시뮬레이션 — v_amr 실동 연동

더 이상 고정 타이머가 아니다. `move_to_zone`/`run_scenario` 의 MOVE 단계에서:

1. zone 번호를 실제 좌표(`ZONE_POSES`, m/rad)로 변환
2. `v_amr` 에 `GET /cmd/target_pose?robot_id=&x=&y=&heading=` 로 목표 전송
   (`vamr_client.py`)
3. `v_amr` 의 Hills UDP 0x1D(내비게이션 상태)를 반복 폴링해서 완료(4)/실패(5)를
   직접 감지 — 타임아웃은 `RUN_CONFIG["zone_arrival_timeout"]`
4. 도착 후 0x17(로봇 운용 상태)로 실측 배터리를 읽어 `AMRS[amr_id]["battery"]` 갱신

ACTION(상부 작업) 단계만 여전히 타이머 시뮬레이션이며, 고정값이 아니라
**각 action 의 `ctrl_value`(ms)를 그대로 대기시간으로 사용**한다
(1000 = 1초, 2000 = 2초 …).

RMS<->v_amr 은 내부적으로만 맞으면 되는 구간이라(실제 로봇 연동 시엔 별도 관리)
포트는 자유롭게 정했다 — 환경변수로 조정 가능:

| 환경변수 | 기본값 | 설명 |
|---|---|---|
| `V_AMR_HOST` | `127.0.0.1` | v_amr 호스트 |
| `V_AMR_HTTP_PORT` | `8080` | 목표좌표 전송용 HTTP 포트 |
| `V_AMR_STATUS_PORT` | `17804` | Hills UDP 상태조회 포트 |
| `V_AMR_AUTH_HEX` | `00`×32 | v_amr 과 동일한 인증코드(hex) |

## 시드 데이터

기동 시 아래 카탈로그가 자동 등록된다. zone 좌표는 사용자가 제공한 실제 Nav2
좌표 4개를 그대로 썼다.

- action 1: `lift_up`(ctrl_value=1000ms) / action 2: `lift_down`(ctrl_value=2000ms)
- zone 1(-0.78, 2.78, standby) · 2(-4.0, -1.9, Pickup A) · 3(1.82, -3.05, Dropoff B) · 4(-3.0, -7.12, Zone D)
- unit 1: `pickup_A` (zone 2 이동 + action 1) / unit 2: `dropoff_B` (zone 3 이동 + action 2)
- scenario 1: `pickup_and_dropoff` (unit 1 → unit 2)
- AMR 1대(amr_id=1)

## 실행

```bash
# v_amr(fake 또는 real)이 먼저 떠 있어야 함
python3 server.py
# RMS 목서버 기동: 0.0.0.0:5009
```

## 로그

REQ(수신) / RES(송신) / EVT(송신) 를 색상 구분 + pretty JSON 으로 콘솔에 출력한다
(`logutil.py`). REQ=노랑, RES 성공=초록/실패=빨강, EVT=마젠타.
