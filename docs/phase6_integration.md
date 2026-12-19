# Phase 6 통합·자동 시작 가이드

## 1. 전체 구성
```
                    ┌──────────── security_patrol.launch.py ─────────────┐
 Yahboom 드라이버 ◄── /cmd_vel ◄── cmd_vel_guard ◄── /cmd_vel_nav2 ◄── Nav2 ◄── patrol_manager
 (robot_launch)          ▲            │ 외부 명령 감지 → /patrol/pause·resume        ▲
 Yahboom iOS 앱 ─────────┘            └─ /cmd_vel_guard/status                  /security/event
 카메라 (camera_launch) ─────────────────────────────► security_vision ──────────────┘
 security_dashboard (iPad :8080) · system_monitor (/system/status) · rosbag(record:=true)
```
| 노드 | 패키지 | 역할 |
|---|---|---|
| `cmd_vel_guard` | patrol_manager | Nav2 → 드라이버 중계, **Yahboom 앱 조작 감지 시 순찰 일시정지**, 비상정지, Nav2 끊김 시 정지 |
| `system_monitor` | patrol_manager | CPU·메모리·온도·디스크 → `/system/status`, 오래된 rosbag 삭제 |
| `patrol_manager` | patrol_manager | 새 상태 `PAUSED`, 서비스 `/patrol/pause`, `/patrol/resume` |
| 대시보드 | security_dashboard | 일시정지/재개, **⛔ 비상정지** 버튼, "📱 앱 조작 중" 표시, 온도·CPU·메모리 표시 |

## 2. Yahboom 앱과 Nav2 충돌 처리 (계획서의 twist_mux 대신)
twist_mux 는 명령마다 **다른 토픽**이 필요한데, Yahboom 앱은 드라이버와 같은 `/cmd_vel` 로 보낼 가능성이 높고 바꾸기 어렵다. 그래서:
1. Nav2 출력을 `/cmd_vel_nav2` 로 돌린다 (`navigation.launch.py cmd_vel_out:=/cmd_vel_nav2`)
2. `cmd_vel_guard` 가 `/cmd_vel_nav2` → `/cmd_vel` 로 중계하면서 `/cmd_vel` 도 지켜본다
3. **자기가 보내지 않은 0 이 아닌 명령**(= 앱 조작)이 오면 → Nav2 중계 중단 + 순찰 일시정지
4. 앱 조작이 10초(`resume_after_sec`) 없으면 → 중계 재개 + 순찰 재개 (멈췄던 지점부터)

| 상황 | 동작 |
|---|---|
| 순찰 중 앱으로 조작 | 즉시 일시정지, 대시보드 "📱 앱 조작 중", 앱 명령만 드라이버로 |
| 앱 조작 끝 | 10초 후 자동 재개 |
| 대시보드 ⛔ 비상정지 | 즉시 정지 명령 + 중계 중단 + 일시정지. **해제해도 자동 재개 안 함** (▶ 재개 버튼) |
| Nav2 가 죽음 | 0.5초 후 정지 명령 1회 (마지막 명령으로 계속 달리는 것 방지) |
| 가드 노드 종료 | 종료 직전 정지 명령 |

### 확인해야 할 것 (TODO, 로봇에서)
```bash
# (a) 앱을 연결만 하고 손대지 않을 때 /cmd_vel 에 0 이 계속 오는지
ros2 topic echo /cmd_vel
# (b) Yahboom 드라이버가 구독하는 토픽이 /cmd_vel 인지
ros2 topic info /cmd_vel -v | grep -A3 SUBSCRIPTION
```
- (a) 0 이 계속 오면 `system_params.yaml` 의 `ignore_zero_foreign: true` 유지 (기본값)
- 앱이 **0 이 아닌 값을 계속** 보낸다면 가드가 늘 일시정지 상태가 된다 → 알려주세요 (앱 쪽 토픽 분리 필요)
- 드라이버 토픽이 다르면 `out_topic` 수정

## 3. Nav2 출력 리맵 확인 (중요)
`navigation.launch.py` 는 런치 전역 리맵으로 velocity_smoother 출력(`cmd_vel_smoothed`)을 `/cmd_vel_nav2` 로 보낸다.
```bash
ros2 topic info /cmd_vel_nav2 -v | grep -B4 PUBLISHER   # velocity_smoother 가 보여야 함
ros2 topic info /cmd_vel -v | grep -B4 PUBLISHER        # velocity_smoother 가 보이면 안 됨
```
`scripts/health_check.sh` 가 자동으로 확인한다. 실패하면 Nav2 가 가드를 우회하고 있는 것이니 알려주세요.
- 메모리를 아끼려고 `use_composition:=True` 를 쓰는 경우 이 확인을 꼭 다시 한다 (기본값은 False)

## 4. 전체 실행
```bash
cd ~/claude-practice/ros2_ws
colcon build --symlink-install && source install/setup.bash

# Yahboom 드라이버·카메라를 따로 띄운 상태라면
ros2 launch patrol_bringup security_patrol.launch.py
# 한 번에 (패키지/파일 이름은 Phase 0 에서 확인한 실제 값으로)
ros2 launch patrol_bringup security_patrol.launch.py \
    robot_launch:=<yahboom 패키지>/<드라이버 launch 파일> camera_launch:=<카메라 패키지>/<launch 파일>
```
| 인자 | 기본 | 설명 |
|---|---|---|
| `robot_launch`, `camera_launch` | 비움 | `패키지/파일` 형식. 비우면 따로 실행 |
| `vision` | true | 사람 감지 + 얼굴 인식 |
| `dashboard` | true | iPad 대시보드 |
| `guard` | true | cmd_vel_guard (false 면 Nav2 가 `/cmd_vel` 로 직접) |
| `monitor` | true | system_monitor |
| `record` | false | rosbag 기록 `~/.patrol/bags` (영상 제외, 10분 분할, 3일 후 자동 삭제) |
| `autostart` | false | Nav2 준비되면 바로 순찰 (항상 같은 곳에서 켤 때 + `amcl.set_initial_pose: true`) |
| `map`, `base_frame`, `use_foxglove` | | Phase 1~2 와 동일 |

## 5. 부팅 시 자동 시작 (systemd)
```bash
bash scripts/install_service.sh --dry-run   # 만들 파일 미리 보기
bash scripts/install_service.sh             # 설치 (sudo 비밀번호 필요)
nano ~/.patrol/patrol.env                   # ROBOT_LAUNCH, CAMERA_LAUNCH, LAUNCH_ARGS, ROS_DOMAIN_ID 수정
sudo systemctl start security-patrol
journalctl -u security-patrol -f            # 로그
```
| 명령 | 내용 |
|---|---|
| `sudo systemctl restart security-patrol` | 설정 바꾼 뒤 재시작 |
| `sudo systemctl stop security-patrol` | 정지 (지도 작성 등 수동 작업 전) |
| `sudo systemctl disable security-patrol` | 자동 시작 끄기 |
| `bash scripts/install_service.sh --uninstall` | 서비스 제거 |

- 비정상 종료 시 10초 후 자동 재시작 (`Restart=on-failure`)
- 부팅 직후 USB 장치 대기 `BOOT_DELAY=15`초
- **Yahboom ROS 가 도커 안에 있다면**: `DOCKER_CONTAINER=<컨테이너 이름>` 설정, 저장소가 컨테이너 안 같은 경로에 마운트돼 있어야 함. 이 구성은 환경마다 달라서 처음 한 번은 수동으로 확인 필요
- 지도 작성(Phase 1)·얼굴 등록(Phase 4) 때는 서비스를 먼저 멈춘다 (카메라·라이다 중복 사용 방지)

## 6. 점검
```bash
bash scripts/health_check.sh        # 노드·센서·상태 토픽·cmd_vel 배선·서비스·대시보드
```
결과 예: `결과: 통과 21 · 실패 0 · 경고 0`

시스템 상태는 대시보드 상단(🌡 온도 · CPU · MEM)에도 표시되고, 경고가 있으면 빨간색이 된다.
| 경고 | 기준 (`system_params.yaml`) | 조치 |
|---|---|---|
| 온도 | 80°C | 방열판·팬 확인, `vision_params.yaml` 의 `process_fps` 낮추기 |
| 메모리 | 90% | 스왑 확인, `face_det_size`/`yolo_imgsz` 480 |
| 디스크 | 5GB 미만 | `~/.patrol/bags`, `~/.patrol/snapshots` 정리 |

## 7. 최종 시나리오 테스트 (전체 완료 기준)
| # | 시나리오 | 기대 결과 | 결과 |
|---|---|---|---|
| 1 | Jetson 전원 ON (아무것도 안 함) | 1~2분 내 iPad 대시보드 접속, 지도·로봇 위치 표시 | |
| 2 | 대시보드 ▶ 순찰 시작 | 지점 순서대로 이동·정지·반복 | |
| 3 | 등록자가 카메라 앞을 지나감 | "👋 이름 확인" 토스트만, 순찰 계속 | |
| 4 | 미등록자(협조자) 등장 | 5초 내 로봇 정지 + iPad 사이렌·팝업·스냅샷 | |
| 5 | 미등록자가 1분간 머묾 | 알람 1건(×N), 로봇 관찰 계속 | |
| 6 | 미등록자 떠남 | 30초 후 같은 지점부터 순찰 재개 | |
| 7 | 순찰 중 Yahboom 앱으로 조작 | 즉시 "📱 앱 조작 중" + 일시정지, 앱으로만 움직임 | |
| 8 | 앱 조작 멈춤 | 10초 후 순찰 자동 재개 | |
| 9 | ⛔ 비상정지 → 해제 → ▶ 재개 | 즉시 정지, 해제 후에도 정지, 재개 누르면 순찰 | |
| 10 | 배터리 저전압 (임계값 임시 상향) | home 복귀 후 대기 | |
| 11 | 1시간 연속 (`record:=true`) | 중단·`all_waypoints_failed` 없음, 온도 경고 없음 | |
| 12 | Jetson 재부팅 | 자동으로 다시 시작 | |

## 8. 이후 확장 (선택)
| 기능 | 내용 |
|---|---|
| 잠금 화면 알림 | Telegram 봇으로 스냅샷 푸시 (iPad·휴대폰이 잠겨 있어도 수신) |
| 음성 경고 | 미등록자 감지 시 로봇 스피커로 TTS 경고 |
| 야간 감시 | IR 조명·카메라, 어두울 때 임계값 별도 |
| 자동 충전 | 충전 도크 + Nav2 docking, 저전압 시 도크로 복귀 |
| 일정 | 외출 시간대에만 순찰, 대시보드에서 일정 설정 |
