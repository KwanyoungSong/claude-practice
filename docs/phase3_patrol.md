# Phase 3 순찰 가이드 (patrol_manager)

Phase 2 에서 Nav2 단일 목표 이동이 되는 상태에서 진행한다.

## 1. 구성
| 파일 | 역할 |
|---|---|
| `patrol_manager/state_machine.py` | 순찰 상태머신 (ROS 없음, 단위 테스트 있음) |
| `patrol_manager/patrol_node.py` | 상태머신 ↔ Nav2 `navigate_to_pose` 액션, 서비스·토픽 연결 |
| `patrol_bringup/config/waypoints.yaml` | 순찰 지점·정지 시간·반복 여부 |
| `patrol_bringup/config/patrol_params.yaml` | 배터리 토픽·저전압 기준·보안 이벤트 대응 시간 |
| `patrol_bringup/launch/patrol.launch.py` | Nav2 + patrol_manager 한 번에 실행 |
| `tools/record_waypoint.py` | 로봇 현재 위치를 웨이포인트로 기록 |

### 상태
| 상태 | 의미 | 다음 |
|---|---|---|
| `IDLE` | 대기 | `/patrol/start` → NAVIGATING |
| `NAVIGATING` | 지점으로 이동 중 | 도착 → DWELLING / 실패 → 재시도(`max_retries`) 후 다음 지점 |
| `DWELLING` | 지점에서 정지 (`dwell_sec`) | 시간 끝 → 다음 지점 |
| `INVESTIGATING` | 보안 이벤트로 정지·관찰 | 시간 끝 → 같은 지점부터 재개 |
| `RETURNING` | home 으로 복귀 | 도착 → IDLE |

- 미등록자(UNKNOWN): 주행 취소 후 `unknown_hold_sec`(30초) 관찰, 관찰 중 재감지 시 연장
- 얼굴 미확인(NO_FACE): `no_face_hold_sec`(10초) 정지. 그사이 등록자로 확인되면 바로 재개
- 배터리 전압이 `low_voltage` 미만으로 `low_battery_hold_sec` 이상 지속 → home 복귀, 이후 시작 거부
- 한 바퀴 동안 한 지점도 도착하지 못하면 `all_waypoints_failed` 로 정지 (위치 추정 이상 의심)
- Nav2 가 꺼져 있으면 `nav2_unavailable` 로 정지

> Phase 4 전에는 보안 이벤트가 없으므로 이동·정지·반복·배터리 복귀만 동작한다.
> 테스트용 가짜 이벤트는 §5 참고.

## 2. 순찰 지점 수집
1. 터미널①: Yahboom bringup / 터미널②: `ros2 launch patrol_bringup navigation.launch.py`
2. 초기 위치 설정 (RViz 2D Pose Estimate)
3. 터미널③: `python3 tools/record_waypoint.py --append`
4. Yahboom 앱으로 로봇을 지점에 세우고 **카메라가 감시할 방향**으로 맞춘 뒤 이름 입력 → Enter
5. 3~6곳 기록 후 `q` → `config/waypoints.yaml` 열어서 확인 (기존 `start` 지점 정리)

배치 요령
- 회전반경 때문에 벽·가구에서 0.5m 이상 떨어진 넓은 곳
- 문, 창문, 현관 등 사람이 들어올 곳을 카메라가 바라보게 `yaw` 설정
- 지점 순서는 한 방향으로 도는 순서로 (왔다 갔다 하면 후진이 많아짐)

## 3. 빌드·실행
```bash
cd ~/claude-practice/ros2_ws
colcon build --symlink-install --packages-select security_msgs patrol_manager patrol_bringup
source install/setup.bash

ros2 launch patrol_bringup patrol.launch.py use_foxglove:=true
# 초기 위치 설정 후
ros2 service call /patrol/start std_srvs/srv/Trigger
ros2 topic echo /patrol/status          # JSON 상태 (Phase 5 대시보드가 사용)
ros2 service call /patrol/stop std_srvs/srv/Trigger
ros2 service call /patrol/return_home std_srvs/srv/Trigger
```
- 항상 같은 곳에서 켠다면: `nav2_params.yaml` 의 `amcl.set_initial_pose: true` + `patrol.launch.py autostart:=true`

## 4. 배터리 토픽 확인 (TODO)
```bash
ros2 topic list | grep -i -E "volt|batt"
ros2 topic info /voltage             # 타입이 std_msgs/msg/Float32 인지
ros2 topic echo /voltage --once      # 만충 전압 확인
```
`patrol_params.yaml` 의 `battery_topic`, `low_voltage` 를 실제 값으로 수정.
타입이 Float32 가 아니면 알려주세요 (노드 수정 필요). 감시를 끄려면 `battery_topic: ""`.

## 5. 테스트
### 개발 PC (ROS 불필요)
```bash
cd ros2_ws/src/patrol_manager && python3 -m pytest test -q
```
### 로봇
| 시나리오 | 방법 | 기대 결과 |
|---|---|---|
| 기본 순찰 | `/patrol/start` | 지점 순서대로 이동, 각 지점 `dwell_sec` 정지, 반복 |
| 정지 | `/patrol/stop` | 즉시 정지, IDLE |
| 복귀 | `/patrol/return_home` | home 으로 이동 후 IDLE |
| 막힌 지점 | 지점 하나를 상자로 막기 | 재시도 후 건너뛰고 다음 지점 |
| 가짜 미등록자 | 아래 명령 | 즉시 정지 → 30초 후 같은 지점부터 재개 |
| 저전압 | `low_voltage` 를 현재 전압보다 높게 임시 설정 | 15초 후 home 복귀 |

가짜 보안 이벤트:
```bash
ros2 topic pub --once /security/event security_msgs/msg/SecurityEvent "{type: 1}"   # UNKNOWN
ros2 topic pub --once /security/event security_msgs/msg/SecurityEvent "{type: 2}"   # NO_FACE
```

## 완료 기준
1시간 연속 순찰 무중단: `ros2 bag record /patrol/status /amcl_pose /cmd_vel` 로 기록 후 `all_waypoints_failed`·`return_failed` 가 없는지 확인
