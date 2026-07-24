# MCS <-> RMS / MCS <-> AMMR 전체 시스템

```
full_system/
  rms_mock/                RMS 목서버 (v1.6, TCP:5009) — v_amr 에 실제 목표를 보내고 도착을 폴링
  mcs/                      MCS 서버 (FastAPI, HTTP:8000) — RMS + AMMR 양쪽과 연동 (변경 없음)
  ros2_ws/src/
    ammr_protocol_common/    AMMR 프로토콜 공용 라이브러리 (ament_python, rclpy 비의존)
    ammr_client/              AMMR client (ament_python, rclpy 노드 + 로컬 검증용 sim 둘 다 포함)
    v_amr/                    가짜 AMR — fake 모드(ROS2 불필요) / real 모드(실제 Nav2 브릿지)
  guide.html                 이 저장소의 아키텍처/API/빌드 가이드 (HTML)
```

`ammr_client`·`v_amr` 는 실제로는 ROS2 humble 노드이므로 `ros2_ws/src/` 아래 colcon
워크스페이스 레이아웃으로 옮겼다. `ammr_protocol_common` 도 같은 워크스페이스의
형제 패키지로 두면 colcon 이 알아서 다 빌드/설치해준다(경로를 직접 안 챙겨도 됨).

## v_amr: fake ↔ real 모드

RMS 는 v_amr 을 **HTTP(목표 좌표 전송) + Hills UDP(도착 폴링)** 로만 상대하고,
내부가 fake 든 real 이든 전혀 신경 쓰지 않는다. 그래서:

- **fake 모드**(`v_amr_fake`, ROS2 불필요) — 선형보간으로 이동을 흉내낸다. RMS 쪽
  전체 로직(목표 전송·도착 폴링·배터리 반영·시나리오 실행)을 이 모드로 100%
  검증할 수 있다(아래 "검증 상태" 참고).
- **real 모드**(`v_amr_bridge`, ROS2 humble 필요) — 실제 Nav2 시뮬레이션의
  `/amcl_pose`·`/cmd_vel`·`/navigate_to_pose` 를 그대로 Hills UDP 로 노출한다.
  fake 모드와 완전히 같은 인터페이스라 **RMS 쪽은 코드를 하나도 안 고치고
  이 모드로 교체만 하면 된다.**

## 빌드 및 실행

**상세 절차·아키텍처 다이어그램·API 문서·확장 가이드는 `guide.html` 을 열어서 확인.**

요약:

```bash
# 1) RMS 목서버
python3 rms_mock/server.py &

# 2) v_amr — 둘 중 하나
pip install -e ros2_ws/src/v_amr
v_amr_fake --auth-hex 00000000000000000000000000000000 --move-speed 0.4 &
#  (실제 Nav2 환경이면 대신: colcon build 후 `ros2 run v_amr v_amr_bridge`)

# 3) MCS 서버 — ammr_protocol_common 만 필요(순수 파이썬, ROS2 불필요)
pip install -e ros2_ws/src/ammr_protocol_common
python3 -m uvicorn mcs.app.main:app --host 0.0.0.0 --port 8000 &

# 4-A) AMMR client — ROS2 없이 로컬 검증(SimNodeAdapter)
pip install -e ros2_ws/src/ammr_client
ammr_client_sim --auth-hex 00000000000000000000000000000000

# 4-B) AMMR client — 실제 ROS2 humble 환경 (colcon)
cd ros2_ws && colcon build --symlink-install && source install/setup.bash
ros2 run ammr_client ammr_client_node --ros-args -p auth_hex:='"00000000000000000000000000000000"'
```

## 검증 상태

- MCS<->RMS, MCS<->AMMR(0x1B/0x1C 인터록, pptx의 AMR Web API 4종) 전부 이 환경에서
  4개 프로세스를 실제로 띄워 실측 완료.
- RMS <-> v_amr(fake) 실제 목표 전송 + 도착 폴링 + 배터리(속력 비례 소모) + 시나리오
  전체 실행(주행-작업-주행-작업, action 은 ctrl_value(ms) 그대로 대기)까지 이
  환경에서 TCP 클라이언트로 직접 왕복시켜 확인 완료.
- `v_amr_bridge`/`ammr_client_node`(실제 rclpy 노드)는 이 환경에 ROS2 humble 이
  없어 구조/문법만 확인했고 런타임 검증은 못했다. fake/sim 모드로 동일한 로직을
  이미 전체 검증했으므로, 실배포 시엔 ROS2 연결 부분만 실 환경에서 확인하면 된다.
