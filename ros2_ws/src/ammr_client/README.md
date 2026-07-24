# AMMR client

MCS 가 호스팅하는 AMMR TCP 서버(기본 포트 7000)에 단일 연결로 접속해서,
object_id 로 다중화된 0x1A(메인제어기) / 0x1B(AMR) / 0x1C(로봇팔) 세 오브젝트를
동시에 처리하는 브릿지 프로세스.

## 구성

```
ammr_client/
  client_app.py          진입점
  tcp_client.py           MCS 로의 TCP 연결 관리 (재접속/heartbeat)
  ros_adapter.py          SimNodeAdapter(로컬 검증용) / Ros2NodeAdapter(실배포용)
  sim_hardware.py         SimMainController/SimArm — ROS2 없이 파이프라인 검증용 대역
  handlers/
    base_handler.py        공통 인터페이스 (send_to_mcs / handle_inbound)
    dispatcher.py           object_id 기준 라우팅
    amr/handler.py           0x1B — Hills UDP 브릿지 (실제 AMR 직접 폴링)
    amr/protocol_mapping.py   Hills 응답 -> AMMR payload 인코딩
    main_controller/handler.py       0x1A
    main_controller/rx_bindings.py    MCS -> 메인제어기
    main_controller/tx_bindings.py    메인제어기 -> MCS
    main_controller/protocol_mapping.py
    arm/handler.py                    0x1C
    arm/rx_bindings.py                 MCS -> 로봇팔
    arm/tx_bindings.py                  로봇팔 -> MCS
    arm/protocol_mapping.py
  udp_bridge/hills_udp_client.py    Hills AMR 컨트롤러 API v1.2 UDP 클라이언트
```

## 실행

```bash
# PYTHONPATH 에 저장소 루트(ammr_protocol_common 을 담고 있는 상위 디렉토리)가 포함되어야 함
export PYTHONPATH=/path/to/repo

python3 ammr_client/client_app.py \
    --mcs-host 127.0.0.1 --mcs-port 7000 \
    --amr-udp-host 127.0.0.1 --amr-status-port 17804 --amr-var-port 17800 \
    --auth-hex 00000000000000000000000000000000
```

MCS(AMMR 서버)와 v_amr(또는 실제 AMR)이 먼저 떠 있어야 한다.

## 0x1A / 0x1C — ROS2 관련 중요 사항

이 환경에는 ROS2 humble 이 설치되어 있지 않아(네트워크 제약), `Ros2NodeAdapter` 는
**실배포용으로 작성만 해뒀고 이 환경에서 실행 검증은 하지 못했다**. 대신
`SimNodeAdapter` + `sim_hardware.py` (`SimMainController`, `SimArm`) 로 실제 ROS2
없이 0x1A/0x1C 인코딩·디코딩·이벤트 흐름 전체를 끝까지 검증했다(아래 "검증 완료"
참고).

실제 v_mc/v_arm ROS2 패키지를 붙일 때는:
1. `client_app.py` 에서 `SimNodeAdapter` 대신 `Ros2NodeAdapter(ros_node)` 를 사용
2. `ros_adapter.py` 의 `Ros2NodeAdapter._TOPIC_MSG_TYPES`(현재는 std_msgs/String
   + JSON 직렬화 최소 구현)를 v_mc/v_arm 의 실제 `.msg` 타입에 맞게 교체
3. 토픽 이름(`main_controller/task_start` 등)은 `rx_bindings.py`/`tx_bindings.py`
   에 정의된 것을 그대로 쓰거나 실제 패키지 토픽명에 맞춰 조정

## 0x1A/0x1C payload 스키마 관련 주의

`message_ids.py` 에는 0x1B(AMR)/0x1C(로봇팔)는 payload 바이트 레이아웃이 상세히
적혀있지만, 0x1A(메인제어기)의 TASK/CONFIG 메시지는 msg_id 만 확정되어 있고
payload 상세 스키마가 명세에 없다. `handlers/main_controller/protocol_mapping.py`
에 있는 스키마는 최소 동작을 위한 **가정**이며(주석 표시), 실제 v0.4/v02 명세가
payload 를 확정하면 이 파일만 교체하면 된다.

## 검증 완료 항목 (이 환경에서 실제로 실행)

- [x] v_amr(UDP) <-> AmrHandler(Hills 브릿지) <-> TCP <-> MCS AMMR 서버 <-> REST API
      전체 파이프라인 실측 (battery/pose/velocity/nav_state 등 정상 디코딩)
- [x] UPPR_ACT_CMD 쓰기 -> AmrHandler 엣지 감지 -> SimArm 작업 트리거 ->
      UPPR_ACT_STAT(WORKING→DONE) 자동 갱신 -> MCS arm 캐시에 task_status 반영
- [x] 0x1A TASK_START -> SimMainController -> task_status/task_result AMMR 전송
      (단위 테스트)
- [x] 0x1C GRIPPER_CLOSE -> SimArm -> gripper_status AMMR 전송 -> MCS 디코더로
      역디코딩 일치 확인 (단위 테스트)
- [x] heartbeat(0x1A) -> MCS AMMR 서버의 즉시 HEARTBEAT_ACK 응답 (half-open 감지용)
