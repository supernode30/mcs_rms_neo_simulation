# v_amr

가짜 AMR. Hills AMR 컨트롤러 API v1.2 (UDP) 를 흉내낸다. **두 가지 모드**를 완전히
같은 HTTP + Hills UDP 인터페이스로 제공한다 — RMS 쪽 코드는 어느 모드를 쓰든
손댈 필요가 없다.

| 모드 | 진입점 | ROS2 필요 | 이동 방식 |
|---|---|---|---|
| fake | `v_amr_fake` | 불필요 | 선형보간으로 흉내 (검증 완료) |
| real | `v_amr_bridge` | 필요 | 실제 Nav2 시뮬레이션 그대로 노출 (구조만 확인, 런타임 미검증) |

## 인터페이스 (fake/real 공통)

- **HTTP `GET /cmd/target_pose?robot_id=&x=&y=&heading=`** — RMS 가 목표 좌표를
  보내는 곳. 응답은 `[MCS SUCCESS] Sent TARGET_POSE to robot {id} (x:.. y:.. heading:..)`.
- **UDP 17804 (상태조회)** — 0x1D 내비게이션 상태, 0x17 로봇 운용 상태. Hills API
  v1.2 그대로.
- **UDP 17800 (변수조작)** — 0x00 쓰기 / 0x01 읽기. `UPPR_ACT_CMD`/`UPPR_ACT_STAT` 등.

## 실행

```bash
# fake 모드 (ROS2 없이, 이 환경에서 전체 검증 완료)
v_amr_fake --auth-hex 00000000000000000000000000000000 --move-speed 0.4

# real 모드 (실제 ROS2 humble + Nav2 시뮬레이션 필요)
ros2 run v_amr v_amr_bridge --ros-args -p ...  # colcon build 후
```

## real 모드가 구독/발행하는 토픽

- `/amcl_pose` (`geometry_msgs/msg/PoseWithCovarianceStamped`) — 위치
- `/cmd_vel` (`geometry_msgs/msg/Twist`) — 속도 (배터리 소모 속도 계산에도 사용)
- `/navigate_to_pose/_action/status` (`action_msgs/msg/GoalStatusArray`) — 이동 상태
  (status=2 EXECUTING → Hills 이동중, status=4 SUCCEEDED → Hills 완료)
- `/navigate_to_pose` 액션 (`nav2_msgs/action/NavigateToPose`) — 목표 전송

## 배터리 모델

정지 상태에서도 서서히 감소하고, 주행 속력(`/cmd_vel` 크기)에 비례해서 더 빠르게
감소한다 (`v_amr/common.py` 의 `BATTERY_DRAIN_IDLE_PER_SEC`/`BATTERY_DRAIN_SPEED_COEFF`
로 튜닝 가능).

## heading ↔ 쿼터니언 변환

`heading` 은 yaw(rad)로 가정한다. `z = sin(yaw/2)`, `w = cos(yaw/2)` (roll=pitch=0).
사용자가 제공한 예시(`heading=3.13` → `z≈0.99, w≈0.006`)로 역산 검증했다.

## 알려진 제약

- `v_amr_bridge`(real 모드)는 이 개발 환경에 ROS2 humble 이 없어 구조·문법만
  확인했고 런타임 검증은 못했다. 특히 HTTP 스레드에서 rclpy 액션 클라이언트를
  직접 호출하는 부분(`ros2_bridge_node.py` 주석 참고)은 실 ROS2 환경에서
  한 번 확인이 필요하다.
- fake 모드는 내부 위치가 (0,0)에서 시작한다 — RMS 가 알고 있는 시작 zone 과
  자동으로 동기화되지 않는다(실제 로봇은 amcl 이 알아서 처리하므로 문제되지 않음).
