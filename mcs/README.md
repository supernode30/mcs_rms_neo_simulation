# MCS Server (FastAPI)

RMS(:5009) 와 TCP 로 상시 연결하며, 아래 REST API 를 프론트/운영 도구에 제공한다.
내부적으로 모든 요청은 RMS API v1.6 REQ/RES 로 변환되어 전달된다.

## 실행

```bash
pip install -r requirements.txt --break-system-packages   # 또는 venv 사용
export RMS_HOST=127.0.0.1
export RMS_PORT=5009
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

RMS 목서버(`../rms_mock/server.py`)를 먼저 켜두어야 정상 접속된다.
접속 전에도 MCS 서버 자체는 기동되며, backoff(1s→최대5s)로 계속 재접속을 시도한다.

## 디렉토리 구조

```
mcs/
  app/
    main.py          FastAPI 앱, RMS 이벤트 처리, 재동기화
    rms_client.py     RMS TCP 클라이언트 (프레임 인코딩/디코딩, single-outstanding)
    state.py          AMR 캐시 / run 이력 / 이벤트 로그 (인메모리)
    deps.py           RMS 오류코드 -> HTTP 상태코드 매핑
    logutil.py        컬러 JSON 로그 유틸
    routers/
      system.py       /api/system/*  (health, heartbeat, events, 루트)
      amr.py          /api/amr/*     (제어, 조회)
      catalog.py      /api/catalog/* (action/unit/scenario/zone CRUD)
      run.py          /api/run/*     (시나리오 실행/추적)
      policy.py        /api/policy/*  (배터리/실행 정책)
```

## API 목록

원 요구사항의 curl 목록과 1:1 대응한다.

| 그룹 | Method | Path | RMS 커맨드 |
|---|---|---|---|
| 카탈로그 | POST/GET/PUT/DELETE | `/api/catalog/actions[/{id}]` | *_action |
| 카탈로그 | POST/GET/PUT/DELETE | `/api/catalog/units[/{id}]` | *_unit |
| 카탈로그 | POST/GET/PUT/DELETE | `/api/catalog/scenarios[/{id}]` | *_scenario |
| 카탈로그 | PUT | `/api/catalog/zones/{zone_no}` | set_zone |
| run | POST | `/api/run/start` | run_scenario |
| run | GET | `/api/run/{run_id}` | get_run |
| run | GET | `/api/run/active/list` | list_runs |
| run | POST | `/api/run/{run_id}/cancel` | cancel_run |
| run | GET | `/api/run/history/all` | (MCS 자체 누적 이력) |
| amr | POST | `/api/amr/{id}/move` \| `/halt` \| `/suspend` \| `/resume` \| `/charge` | 동명 커맨드 |
| amr | GET | `/api/amr` \| `/api/amr/{id}` \| `/api/amr/zones/list` | list_amrs / get_amr / list_zones |
| amr | GET | `/api/amr/{id}/cached` | (MCS 내부 캐시, RMS 호출 없음) |
| policy | GET/PUT | `/api/policy/charge` | get_policy / set_policy |
| policy | GET/PUT | `/api/policy/run-config` | get_run_config / set_run_config |
| system | GET | `/api/system/health` | (MCS+RMS 소켓 상태) |
| system | POST | `/api/system/heartbeat` | heartbeat |
| system | GET | `/api/system/events` | (최근 500건 이벤트 로그) |
| system | GET | `/` | (엔트리 루트) |

## 오류 코드 매핑 (§6 -> HTTP)

| RMS code | HTTP |
|---|---|
| BAD_REQUEST | 400 |
| NOT_FOUND | 404 |
| CONFLICT / ROBOT_BUSY / UPPER_BUSY / STATE_UNAVAILABLE | 409 |
| CONTROL_UNAVAILABLE | 503 |
| CONTROL_TIMEOUT | 504 |
| INTERNAL | 500 |

## 로그

RMS 로 보내는 REQ, 받는 RES/EVT 를 색상 구분 + pretty JSON 으로 콘솔에 출력한다
(`app/logutil.py`). REQ=시안, RES 성공=초록/실패=빨강, EVT=마젠타.
