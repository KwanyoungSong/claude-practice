# 진행 현황 / 작업 인계 노트

> 마지막 갱신: 2026-12-20 · 기준 커밋: `5d82dc4` (main) · **Jetson 빌드 성공, Phase 0 점검 완료 → 다음은 Phase 1 지도 작성**
> 전체 계획: [`docs/PLAN.md`](PLAN.md) · 다음 작업을 시작할 때 이 문서부터 읽는다.

## 1. 한눈에 보기
| Phase | 내용 | 코드/설정 | 로봇 실행 검증 | 가이드 |
|---|---|---|---|---|
| 0 | 기반 점검 | ✅ 작성 | ✅ 2026-12-20 점검 완료 (udev 수정 후 센서 정상, 키보드 주행·실측은 남음) | [phase0_checklist.md](phase0_checklist.md) |
| 1 | SLAM 지도 작성 | ✅ 작성 | ⬜ 미실행 (지도 없음) | [phase1_mapping.md](phase1_mapping.md) |
| 2 | Nav2 자율주행 | ✅ 작성 (실측값 임시) | ⬜ 미실행 | [phase2_navigation.md](phase2_navigation.md) |
| 3 | 웨이포인트 순찰 | ✅ 작성 (상태머신 테스트 통과, Phase 6 에서 PAUSED 추가) | ⬜ 미실행 | [phase3_patrol.md](phase3_patrol.md) |
| 4 | 사람 감지 + 얼굴 인식 | ✅ 작성 (판정·DB 단위 테스트 22개 통과) | ⬜ 미실행 (라이브러리 설치 필요) | [phase4_vision.md](phase4_vision.md) |
| 5 | iPad 웹 대시보드 | ✅ 작성 (테스트 21개 통과, **데모 모드로 브라우저 동작 확인**) | ⬜ 미실행 (로봇 연동) | [phase5_dashboard.md](phase5_dashboard.md) |
| 6 | 통합·자동 시작 | ✅ 작성 (cmd_vel_guard·system_monitor 테스트 통과, 데모로 일시정지·비상정지 화면 확인) | ⬜ 미실행 | [phase6_integration.md](phase6_integration.md) |

**중요:** 지금까지 작성한 파일은 개발 PC(Mac, ROS 없음)에서 문법 검사만 통과했다 (Phase 3 상태머신, Phase 4 판정·얼굴 DB, Phase 5 웹 앱은 pytest 로 로직까지 검증. Phase 5 화면은 데모 모드 + 헤드리스 Chrome 으로 실제 렌더링·SSE·MJPEG·알람 팝업 확인). 2026-12-20 Jetson 에서 `colcon build --symlink-install` 성공 (`Summary: 5 packages finished`), Phase 0 점검 완료. 나머지 Phase 의 실제 실행은 아직이다. Mac 테스트 합계: patrol_manager 35 · security_vision 22 · security_dashboard 21 = **78개 통과**.

## 2. 확정된 결정사항
| 항목 | 결정 | 영향 |
|---|---|---|
| 하드웨어 | Yahboom ROSMASTER R2 (Ackermann 조향) + Jetson Orin Nano Super 8GB | 제자리 회전 불가 → Nav2 를 회전반경 기반으로 구성 |
| 소프트웨어 | JetPack 6.x / Ubuntu 22.04 / ROS 2 Humble, Yahboom 드라이버 재사용 | 직접 작성은 보안 로직(순찰·인식·대시보드)만 |
| 알람 채널 | **iPad 웹 대시보드** (Safari) | Telegram·이메일·스피커는 이후 확장 옵션. 웹이라 iPad 잠금 시 알람 불가 |
| 대시보드 기술 | **Starlette + SSE** (계획서는 FastAPI + WebSocket) | 설치 최소화, Safari 자동 재연결. 명령은 POST |
| 알람 묶기 | 같은 종류 감지가 2분 이내로 이어지면 사건 1건, 새 사건만 팝업·사이렌 | `dashboard_params.yaml` → `incident_window_sec` |
| 대시보드 비밀번호 | `~/.patrol/dashboard_password` 파일 (설정 파일에 쓰지 않음) | 비어 있으면 로그인 없음 |
| 수동 조작 | **Yahboom 공식 iOS 앱** | 앱과 Nav2 의 `/cmd_vel` 충돌 → Phase 6 `cmd_vel_guard` |
| 충돌 처리 방식 | twist_mux 대신 **cmd_vel_guard** (계획서와 다름): Nav2 → `/cmd_vel_nav2` → 가드 → `/cmd_vel`, 외부 명령 감지 시 순찰 일시정지·10초 후 재개 | 앱 토픽을 몰라도 동작. 리맵 확인은 `health_check.sh` |
| 비상정지 | 대시보드 ⛔ → 가드가 즉시 정지·중계 중단. 해제해도 자동 재개 안 함 | |
| 자동 시작 | systemd `security-patrol` + `~/.patrol/patrol.env` | `scripts/install_service.sh` |
| 인식 방식 | **얼굴 인식** (YOLO 사람 감지 → SCRFD 얼굴 → ArcFace 비교), 전부 Jetson 로컬 | 얼굴 DB·스냅샷은 `~/.patrol/` (저장소 밖) |
| 인식 노드 구조 | 감지+인식을 **한 노드**(`security_vision`)로 통합 (계획서는 2개) | 프레임 중복 전달 없음, 메모리 절약 |
| 미등록자 쿨다운 | 20초 (계획서 60초) | 미등록자가 계속 보이면 순찰 관찰이 이어지도록. 알람 묶기는 Phase 5 |
| 작업 방식 | 단계별로 파일 작성 → 사용자가 요청하면 `main` 에 커밋·push | — |

## 3. 가정값 / 확인 필요 (TODO)
Phase 0 점검 전이라 아래는 **가정값**이다. 실측·점검 후 고친다.

| 항목 | 현재 가정 | 바꿀 곳 |
|---|---|---|
| 라이다 토픽 | ✅ `/scan` 확인 (RPLIDAR A1, 약 7.4 Hz, range_max 12 m) | launch 인자 `scan_topic`, `nav2_params.yaml` 의 costmap `scan.topic` |
| 로봇 기준 프레임 | ✅ `base_footprint` 확인 (TF: `odom → base_footprint → base_link → laser`, base_link 는 z 0.021 m 위) | launch 인자 `base_frame` (Nav2 는 일괄 치환됨) |
| 카메라 토픽 | `/camera/color/image_raw` (미확인: Phase 0 에서 카메라 미실행, `.bashrc` 의 `CAMERA_TYPE=astraplus`) | `vision_params.yaml` → `image_topic` |
| 얼굴 판정 임계값 | 등록 ≥ 0.45, 미등록 < 0.30 | `vision_params.yaml` → `match_threshold`/`unknown_threshold` (`phase4_vision.md` §5) |
| Jetson Python 환경 | torch·ultralytics·onnxruntime-gpu·insightface 미설치, numpy<2 필요 | `phase4_vision.md` §2 |
| 배터리 전압 토픽 | ✅ `/voltage` (std_msgs/Float32, 10 Hz) 확인 | `patrol_params.yaml` → `battery_topic` |
| 저전압 기준 | 10.5 V (3S 가정). 2026-12-20 점검 때 **10.4 V**, 약 10분 뒤 **10.1 V** (충전 필요) → 완충 전압·Yahboom 경고 전압 실측 후 결정 | `patrol_params.yaml` → `low_voltage` |
| 순찰 지점 | `start` 1개뿐 | `tools/record_waypoint.py --append` 로 수집 |
| 최소 회전반경 | 0.45 m | `nav2_params.yaml` → `minimum_turning_radius` |
| 차체 외곽 | 0.34 × 0.24 m (중심 원점) | `nav2_params.yaml` → 두 costmap `footprint` |
| 안전 최대 속도 | 0.30 m/s (추종 0.25) | `velocity_smoother.max_velocity`, `desired_linear_vel` |
| Yahboom 도커 사용 여부 | ✅ 도커 아님: 호스트 `~/yahboomcar_ros2_ws` (`.bashrc` 에서 source, `ROS_DOMAIN_ID=28`, `ROBOT_TYPE=r2`, `RPLIDAR_TYPE=a1`) | `patrol.env` 의 `DOCKER_CONTAINER` 는 비워 둠 |
| Yahboom 드라이버·카메라 launch 이름 | 드라이버+라이다: ✅ `yahboomcar_nav/laser_bringup_launch.py` (R2 bringup + sllidar + base_link→laser TF). 카메라: 미확인 | `patrol.env` 의 `ROBOT_LAUNCH`/`CAMERA_LAUNCH` (`패키지/파일`) |
| 드라이버 cmd_vel 토픽 | `/cmd_vel` (geometry_msgs/Twist, 드라이버 구독 확인. 드라이버가 구독하는 것인지는 health_check 로 재확인) | `system_params.yaml` → `cmd_vel_guard.out_topic` |
| 앱이 평소 0 을 계속 보내는지 | 미확인 (기본: 0 무시) | `system_params.yaml` → `ignore_zero_foreign` (`phase6_integration.md` §2) |
| Nav2 출력 리맵 동작 | 미확인 | `scripts/health_check.sh` [4] |
| iPad 접속 | 같은 Wi-Fi `http://<jetson-ip>:8080`, 외부는 Tailscale | `phase5_dashboard.md` §4·§6 |
| GitHub 저장소 공개 여부 | 미확인 | 공개면 `maps/` 를 `.gitignore` 에 추가 (집 구조 정보) |

### 3-1. Jetson 환경 메모 (2026-12-20 확인)
| 항목 | 내용 |
|---|---|
| 저장소 위치 | `/home/jetson/Rosmaster/claude-practice` (NEXT_SESSION.md 의 `~/claude-practice` 와 다름) |
| JetPack / OS | R36.4.3 (JetPack 6.2) / Ubuntu 22.04.5, 전원 모드 MAXN_SUPER |
| USB 시리얼 | 라이다 CP2102(`10c4:ea60`) → `ttyUSB0` = `/dev/rplidar`, 보드 CH340(`1a86:7523`) → `ttyUSB1` = `/dev/myserial` |
| udev 수정 | `/etc/udev/rules.d/myserial.rules` 가 라이다에도 `myserial` 을 붙여 드라이버가 라이다 포트를 열었음 (전압·IMU 0, `/scan` 없음). `myserial.rules.bak` 으로 이름 변경 → 해결. 보드 규칙 `serial.rules` 는 유지 |
| `rosmaster_main.py` | Yahboom 앱용 프로그램이 부팅 시 자동 실행되어 보드 포트를 씀 → ROS 사용 전 `pkill -f rosmaster_main.py` (자동 시작 비활성화는 Phase 6 에서 결정) |
| ROS apt 키 | `packages.ros.org` 서명 키 만료(EXPKEYSIG F42ED6FBAB17C654)로 apt 설치 불가였음 → rosdistro `ros.key`(같은 키 ID, 2030년까지)로 `/usr/share/keyrings/ros-archive-keyring.gpg` 교체 (기존 키는 `.bak-20261220`) |
| Foxglove | ✅ `ros-humble-foxglove-bridge` 3.6.3 설치. `foxglove_bridge_launch.xml`(포트 8765) 그대로라 `mapping.launch.py` 수정 불필요. Mac 연결: `ws://192.168.50.148:8765` |
| 미설치 | `twist_mux`(사용 안 함) |
| 점검 보고서 | `phase0_report_20261220_1522.txt` (저장소 루트, 커밋 대상 아님) |

## 4. 파일 지도
```
docs/PLAN.md                     전체 계획 (승인본)
docs/PROGRESS.md                 이 문서
docs/NEXT_SESSION.md             로봇 연동 첫날 순서 (빌드 → Phase 0 → 실측 → 지도)
docs/phase0_checklist.md         Phase 0 점검표
docs/phase1_mapping.md           Phase 1 지도 작성 가이드
docs/phase2_navigation.md        Phase 2 Nav2 가이드 + 튜닝 표
docs/phase3_patrol.md            Phase 3 순찰 가이드
docs/phase4_vision.md            Phase 4 설치·등록·임계값 조정·테스트
docs/phase5_dashboard.md         Phase 5 화면·데모·설치·iPad 설정·API
docs/phase6_integration.md       Phase 6 전체 구성·cmd_vel 가드·자동 시작·점검·최종 시나리오
scripts/phase0_check.sh          Jetson 환경·센서·TF 자동 점검 → phase0_report_*.txt
scripts/save_map.sh              지도 저장 (pgm/yaml + posegraph, 기존 지도 백업)
scripts/run_patrol.sh            전체 시스템 실행 (systemd 가 호출, ~/.patrol/patrol.env 읽음)
scripts/install_service.sh       systemd 서비스 설치/제거 (--dry-run, --uninstall)
scripts/health_check.sh          실행 중 전체 점검 (노드·센서·cmd_vel 배선·서비스·대시보드)
tools/nav_goal_test.py           목표 반복 이동 성공률 테스트 → nav_test_*.csv
tools/record_waypoint.py         로봇 현재 위치(/amcl_pose)를 웨이포인트로 기록
tools/enroll_faces.py            얼굴 촬영(capture)·등록(build)·목록(list)·삭제(remove)
ros2_ws/src/
  patrol_bringup/                (ament_cmake) launch/config/maps/behavior_trees 설치
    launch/mapping.launch.py       slam_toolbox (+ RViz/Foxglove 옵션)
    launch/navigation.launch.py    AMCL + Nav2 bringup (base_frame 치환, Ackermann BT)
    launch/patrol.launch.py        navigation + patrol_manager (+ vision:=true)
    launch/vision.launch.py        security_vision 단독
    launch/dashboard.launch.py     security_dashboard 단독 (patrol.launch.py 에서는 기본 실행)
    launch/security_patrol.launch.py  ★ 전체 (드라이버·카메라 include, guard, monitor, rosbag)
    config/slam_toolbox_mapping.yaml
    config/nav2_params.yaml        SmacPlannerHybrid + RPP, Spin 없음
    config/waypoints.yaml          순찰 지점·dwell·loop·retries·schedule (현재 start 1개뿐)
    config/patrol_params.yaml      배터리 토픽·저전압·보안 이벤트 대응 시간
    config/vision_params.yaml      카메라 토픽·모델·임계값·투표·쿨다운·저장 경로
    config/dashboard_params.yaml   포트·DB·알람 묶기 시간·보관 기간
    config/system_params.yaml      cmd_vel_guard·system_monitor
    behavior_trees/navigate_ackermann.xml
  security_msgs/                 SecurityEvent.msg (REGISTERED/UNKNOWN/NO_FACE)
  patrol_manager/                (ament_python) 순찰 노드
    state_machine.py               ROS 무관 상태머신 (IDLE/NAVIGATING/DWELLING/INVESTIGATING/RETURNING/PAUSED)
    patrol_node.py                 Nav2 NavigateToPose 액션 클라이언트, /patrol/* 서비스, /patrol/status JSON
    waypoints.py                   waypoints.yaml 로딩
    guard_logic.py / cmd_vel_guard.py   앱 조작 감지·중계·비상정지 (로직은 ROS 무관)
    sysinfo.py / system_monitor.py      CPU·메모리·온도·디스크, rosbag 정리
    test/                          pytest (Mac 에서 실행 가능)
  security_vision/               (ament_python) 사람 감지 + 얼굴 인식 노드
    decision.py                    프레임 판정 + 투표·쿨다운 (ROS/GPU 무관)
    face_db.py                     얼굴 임베딩 DB (numpy)
    models.py                      YOLO(TensorRT)·InsightFace 래퍼
    vision_node.py                 /security/event, /security/annotated/compressed, /security/vision_status
    test/                          pytest (Mac 에서 실행 가능)
  security_dashboard/            (ament_python) iPad 웹 대시보드
    app.py                         Starlette 웹 앱 (로그인, API, SSE, MJPEG, 스냅샷)
    hub.py / store.py              ROS↔웹 상태 전달 / SQLite 이벤트·사건 묶기
    mapimg.py / auth.py            지도 PNG 변환 / 비밀번호 쿠키 인증
    ros_bridge.py / main.py        ROS 구독·서비스 호출 / dashboard_node 진입점
    demo.py                        ROS 없는 데모 모드 (python3 -m security_dashboard.demo)
    static/                        index.html, app.js, style.css
    test/                          pytest (Mac 에서 실행 가능)
```

## 5. 다음 작업 (순서대로)
### 사용자가 로봇에서 할 일
1. ~~Jetson 에서 저장소 받기 및 빌드~~ ✅ 2026-12-20
   ```bash
   git clone https://github.com/KwanyoungSong/claude-practice.git   # 이미 있으면 git pull
   cd claude-practice/ros2_ws && colcon build --symlink-install && source install/setup.bash
   ```
2. ~~Yahboom bringup 실행 후 `bash scripts/phase0_check.sh`~~ ✅ 2026-12-20 (남은 것: 배터리 충전, `teleop_twist_keyboard` 주행 확인. `foxglove_bridge` 설치 ✅)
3. 차체 실측: 최소 회전반경, 외곽 크기, `base_footprint` 원점 위치 (`docs/phase2_navigation.md` §1)
4. 지도 작성: `ros2 launch patrol_bringup mapping.launch.py` → `bash scripts/save_map.sh home`
5. Nav2 테스트: `navigation.launch.py` → `tools/record_waypoint.py --append` 로 지점 3~5개 → `tools/nav_goal_test.py`
6. 순찰 테스트: `patrol.launch.py` → `/patrol/start`, 배터리 토픽 확인 (`docs/phase3_patrol.md` §4·§5)
7. 인식 준비: Python 라이브러리 설치·YOLO 엔진 변환 → 얼굴 등록 → 임계값 조정 (`docs/phase4_vision.md` §2~§6)
8. 대시보드: (지금 바로 가능) Mac 에서 데모로 iPad 화면 확인 → Jetson 에 starlette·uvicorn 설치 → 비밀번호 파일 → iPad 홈 화면 추가 (`docs/phase5_dashboard.md`)
9. 통합: `security_patrol.launch.py` → `scripts/health_check.sh` → 앱 동작 확인(§2) → `install_service.sh` → 최종 시나리오 12개 (`docs/phase6_integration.md` §7)

### Claude 에게 요청할 일
- (2·3 결과 전달 시) 토픽·프레임·실측값을 설정 파일에 반영
- (빌드/실행 오류 시) 로그를 붙여 넣고 수정 요청
- 로봇에서 나온 값·로그로 설정 반영과 오류 수정 (이제부터는 대부분 이 작업)
- (선택) 대시보드 화면 수정, 확장 기능 (`phase6_integration.md` §8: Telegram 푸시, TTS 경고, 야간, 자동 충전, 일정)

## 6. 다음 세션 시작 방법
**로봇 연동 첫날 순서·명령·붙여넣을 것은 [`NEXT_SESSION.md`](NEXT_SESSION.md)** 에 정리돼 있다.

Claude Code 에서 이 저장소를 열고 예를 들어:
- "NEXT_SESSION.md 보고 로봇 연동 시작할게. 빌드 결과 붙여넣을게" + 출력
- "PROGRESS.md 보고 health_check 결과 붙여넣을게, 실패 항목 고쳐줘" + 출력
- "Telegram 알림 추가해줘"
- "phase0 결과 붙여넣을게, 설정에 반영해줘" + 보고서 내용
- "실측값: 회전반경 0.5m, 길이 0.32 폭 0.22, 원점은 뒷바퀴 축" 

작업이 끝날 때마다 이 문서의 §1 표, §3 TODO, 기준 커밋을 갱신한다.

## 7. 작업 이력
| 날짜 | 커밋 | 내용 |
|---|---|---|
| 2026-12-19 | `4fd76c6` | ROS 2 워크스페이스 골격, Phase 0 점검 스크립트·체크리스트 |
| 2026-12-19 | `33605b7` | Phase 1 slam_toolbox 설정, mapping launch, 지도 저장 스크립트 |
| 2026-12-19 | `f4e563b` | Phase 2 Nav2 (Ackermann) 설정, 행동 트리, navigation launch, 목표 테스트 도구 |
| 2026-12-19 | `f2f7697` | 인계 문서 (PROGRESS.md, PLAN.md, CLAUDE.md) |
| 2026-12-19 | `de51cec` | patrol_manager 상태머신·노드·테스트, patrol launch, 웨이포인트 기록 도구 |
| 2026-12-19 | `cc3b81b` | security_vision 판정·얼굴 DB·모델·노드·테스트, vision launch, 얼굴 등록 도구 |
| 2026-12-19 | `9edc681` | security_dashboard 웹 앱·SSE·MJPEG·알람 묶기·로그인·데모 모드·iPad UI·테스트, dashboard launch |
| 2026-12-19 | `68324bd` | cmd_vel_guard·system_monitor·PAUSED, security_patrol launch, systemd·health check 스크립트, 대시보드 일시정지·비상정지·시스템 표시 |
| 2026-12-19 | `be8582c` | 로봇 연동 첫날 가이드 (NEXT_SESSION.md) |
| 2026-12-20 | `5d82dc4` | Jetson 빌드 성공, udev 규칙 수정(myserial 중복), Phase 0 점검 결과 반영 |
| 2026-12-20 | (이 커밋) | ROS apt 키 교체, foxglove_bridge 3.6.3 설치, 배터리 10.1 V 기록 |
