# Phase 2 자율주행 가이드 (Nav2, Ackermann)

## 0. 준비
```bash
sudo apt install ros-humble-navigation2 ros-humble-nav2-bringup   # 이미 있으면 생략
cd ~/claude-practice/ros2_ws
colcon build --symlink-install --packages-select patrol_bringup
source install/setup.bash
```
Phase 1 지도(`patrol_bringup/maps/home.yaml`)가 있어야 한다.

## 1. 실측 → 설정 반영 (먼저 할 것)
`config/nav2_params.yaml` 의 `TODO(실측)` 항목을 실제 값으로 바꾼다. 현재는 임시값이다.

| 항목 | 측정 방법 | 반영 위치 | 임시값 |
|---|---|---|---|
| 최소 회전반경 | 조향 끝까지 꺾고 저속으로 한 바퀴 → 바닥에 그려진 원의 지름 ÷ 2 (뒷바퀴 축 중심 기준) | `planner_server.GridBased.minimum_turning_radius` (실측 + 0.05) | 0.45 m |
| 차체 외곽 | 범퍼·라이다 포함 최외곽, `base_footprint` 원점(보통 뒷바퀴 축 중심 또는 차체 중심) 기준 | 두 costmap 의 `footprint` | 0.34 × 0.24 m |
| 안전 최대 속도 | 앱으로 주행하며 실내에서 안전한 속도 | `velocity_smoother.max_velocity[0]`, `FollowPath.desired_linear_vel` | 0.30 / 0.25 m/s |

> `base_footprint` 원점이 뒷바퀴 축이면 footprint 는 앞쪽으로 길게(예: x 범위 -0.05 ~ 0.29) 잡아야 한다.
> `ros2 run tf2_ros tf2_echo base_footprint laser` 로 라이다 위치를 보면 원점 위치를 가늠할 수 있다.

## 2. 실행 (터미널 2개)
| 터미널 | 명령 |
|---|---|
| ① 섀시·라이다 | Yahboom bringup launch |
| ② Nav2 | `ros2 launch patrol_bringup navigation.launch.py use_foxglove:=true` |

- 기준 프레임이 `base_link` 이면 `base_frame:=base_link`
- 다른 지도: `map:=/절대경로/xxx.yaml`
- **mapping.launch.py 와 동시에 실행하지 않는다** (둘 다 `map → odom` TF 를 발행)

## 3. 초기 위치 설정
- RViz: **2D Pose Estimate** 로 지도 위 로봇 위치·방향 클릭
- Foxglove: 3D 패널에서 `/initialpose` 발행
- 또는 항상 같은 곳(시작점)에서 켠다면 `nav2_params.yaml` 의 `amcl.set_initial_pose: true` + `initial_pose` 설정
- 확인: 라이다 점이 지도의 벽과 겹치면 성공. 안 맞으면 천천히 조금 주행하면 수렴한다

## 4. 단일 목표 테스트
1. RViz **Nav2 Goal** (Foxglove 는 `/goal_pose` 발행)로 1~2m 앞 넓은 곳 지정
2. 확인 항목
   - [ ] 경로(`/plan`)가 회전반경을 지키는 부드러운 곡선으로 그려진다
   - [ ] 장애물 앞에서 감속·정지한다
   - [ ] 막히면 후진(BackUp) 후 재시도한다 (제자리 회전은 하지 않음)
   - [ ] 도착 후 정지한다

## 5. 완료 기준 테스트 (10회 중 9회)
1. `config/waypoints.yaml` 에 서로 떨어진 넓은 지점 3~5개 입력 (RViz **Publish Point** 로 좌표 확인)
2. 실행:
```bash
python3 tools/nav_goal_test.py --trials 10
```
3. `nav_test_*.csv` 와 마지막 줄 성공률 확인 → 90% 이상이면 Phase 2 완료

## 6. 튜닝 가이드
| 증상 | 조정 |
|---|---|
| 경로를 못 찾음 (`No valid path`) | 목표를 넓은 곳으로, `minimum_turning_radius` 재확인, `inflation_radius` 축소(0.45→0.35) |
| 경로는 있는데 실제로 못 돎 (벽에 붙음) | `minimum_turning_radius` 키우기 — 실측보다 작으면 이 증상 |
| 지그재그·흔들림 | `lookahead_dist`/`min_lookahead_dist` 키우기 |
| 코너를 크게 벗어남 | `lookahead_dist` 줄이기, `desired_linear_vel` 낮추기 |
| 후진을 너무 자주 함 | `reverse_penalty` 키우기(2.0→3.0), 후진 완전 금지는 `motion_model_for_search: DUBIN` + `allow_reversing: false` |
| 목표 근처에서 빙빙 돎 | `yaw_goal_tolerance` 키우기 (0.5→0.8) |
| 위치 추정이 튐 | `alpha1~4` 줄이기(0.2→0.1), 지도 재작성 |
| Jetson CPU 과부하 | `controller_frequency` 20→10, costmap `update_frequency` 낮추기 |
| 조향이 반대로 감 / 회전 방향 이상 | Yahboom 드라이버의 `cmd_vel` 해석 확인 (angular.z 부호), Phase 0 teleop 결과와 비교 |

## 7. 이후 (Phase 2b, 선택)
- 금지 구역: Phase 1 에서 만든 `keepout_mask.yaml` 로 Nav2 Keepout Filter 추가
- `cmd_vel` 우선순위(`twist_mux`)는 Phase 6 에서 Yahboom 앱과 함께 구성
