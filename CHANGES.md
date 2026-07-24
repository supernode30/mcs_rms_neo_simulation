# 이번 작업 변경 요약

## 1. MCS ↔ ammr_client — 0x1C(로봇팔) TX 추가 (신규)

지금까지 `ammr_server.py`는 ammr_client가 보내는 상태(RX)만 받았고, MCS→ammr_client로
명령을 보내는 코드가 전혀 없었습니다. 이번에 로봇팔(0x1C) 방향 TX를 추가했습니다.

- `mcs/app/state.py` — robot_id별 TCP writer 보관(`ammr_writers`), WS 구독자 registry
  (`ammr_ws_clients`) 추가.
- `mcs/app/ammr_server.py` — 프레임 수신 시 writer 자동 등록/해제, `send_command()` 메서드
  추가(TX 프레임 전송), navigation/status 관련 프레임 수신 시 WS 브로드캐스트.
- `mcs/app/ammr_encode.py` **(신규 파일)** — MCS→ARM TX payload 인코더
  (GRIPPER_OPEN/CLOSE/SET_POSITION, TASK_COMMAND, MOVE_TO_POSE, VERSION_REQUEST).
- `mcs/app/routers/ammr.py` — TX용 POST 엔드포인트 6개 추가
  (`/{id}/arm/gripper/open|close|position`, `/task_command`, `/move_to_pose`, `/version_request`).
- `mcs/app/deps.py` — `get_ammr_server()` 의존성 추가.
- `mcs/app/main.py` — `app.state.ammr_server` 노출.

## 2. MCS — WebSocket 엔드포인트 추가 (pptx "GET 또는 WS" 대응)

- `mcs/app/ammr_decode.py` — `navigation_view()`/`status_view()` 공용 뷰 빌더 추가(GET과 WS가
  동일 로직 재사용), `NAVIGATION_TRIGGER_MSGS`/`STATUS_TRIGGER_MSGS` 상수 추가.
- `mcs/app/routers/ammr.py` —
  `GET /api/ammr/{id}/amr/navigation` → 이제 `navigation_view()` 재사용
  `GET /api/ammr/{id}/amr/status` → 이제 `status_view()` 재사용
  `WS /api/ammr/{id}/amr/navigation/ws` **(신규)** — 접속 즉시 현재값 1회 push, 이후 실시간 push
  `WS /api/ammr/{id}/amr/status/ws` **(신규)** — 동일

기존 GET 엔드포인트는 응답 스키마가 그대로라 기존 three.js 프론트(`mapview.js` 등)는
아무 수정 없이 계속 동작합니다.

## 3. RMS mock — 변수 채널 헬퍼 함수 추가 (미배선 상태로 대기)

- `rms_mock/vamr_client.py` — `var_write`/`var_read`, `pack_uppr_act_cmd`/`unpack_uppr_act_stat`,
  `write_uppr_act_cmd`/`read_uppr_act_stat`/`poll_uppr_act_stat_until_done` 추가.

**주의**: 이 함수들은 `rms_mock/server.py`의 `_execute_run`에 아직 연결돼 있지 않습니다
(여전히 `ctrl_value` ms만큼 `sleep`하는 기존 방식). 이번 작업 범위(MCS↔RMS, MCS↔ammr_client
두 채널 검증)에는 불필요해서 일부러 배선하지 않았습니다 — 나중에 실제 로봇 연동 단계에서
`_execute_run`의 ACTION 단계를 이 함수들로 교체하면 됩니다. 유닛1에서 멈추는 `move_zone`
검증 누락 버그도 아직 그대로 남아있습니다(별도 논의 항목).

## 4. 통합 테스트 (실제로 서버 띄워서 확인함)

`mcs/app/main.py`를 실제로 기동하고, 가짜 클라이언트로 TCP:7000에 직접 접속해서 확인:
1. 미접속 시 `GET .../navigation` → 404, `POST .../gripper/open` → 503(AMMR_NOT_CONNECTED)
2. 프레임 1개 수신 → writer 자동 등록 → 이후 GET/POST 정상 동작(200)
3. WS 접속 시 즉시 현재 캐시값 1회 push, 새 프레임 수신 시 실시간 push 확인

## 5. Godot Phase 1/2 — 별도 `godot/` 폴더

`godot/README.md` 참고.

## 정정 사항

이전 답변에서 "Godot은 왼손좌표계"라고 안내했는데 **틀렸습니다.** Godot 4는 three.js와
동일하게 오른손좌표계(Y-up, -Z가 정면)라서, 좌표변환식이 걱정했던 것보다 단순합니다
(`RosTransform.gd` 참고).
