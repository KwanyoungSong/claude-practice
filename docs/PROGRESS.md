# 진행 현황 / 작업 인계 노트

> 마지막 갱신: 2026-12-19 · 기준 커밋: `4aa6300` (main) + Phase 5 작업
> 전체 계획: [`docs/PLAN.md`](PLAN.md) · 다음 작업을 시작할 때 이 문서부터 읽는다.

## 1. 한눈에 보기
| Phase | 내용 | 코드/설정 | 로봇 실행 검증 | 가이드 |
|---|---|---|---|---|
| 0 | 기반 점검 | ✅ 작성 | ⬜ 미실행 | [phase0_checklist.md](phase0_checklist.md) |
| 1 | SLAM 지도 작성 | ✅ 작성 | ⬜ 미실행 (지도 없음) | [phase1_mapping.md](phase1_mapping.md) |
| 2 | Nav2 자율주행 | ✅ 작성 (실측값 임시) | ⬜ 미실행 | [phase2_navigation.md](phase2_navigation.md) |
| 3 | 웨이포인트 순찰 | ✅ 작성 (상태머신 단위 테스트 16개 통과) | ⬜ 미실행 | [phase3_patrol.md](phase3_patrol.md) |
| 4 | 사람 감지 + 얼굴 인식 | ✅ 작성 (판정·DB 단위 테스트 22개 통과) | ⬜ 미실행 (라이브러리 설치 필요) | [phase4_vision.md](phase4_vision.md) |
| 5 | iPad 웹 대시보드 | ✅ 작성 (테스트 21개 통과, **데모 모드로 브라우저 동작 확인**) | ⬜ 미실행 (로봇 연동) | [phase5_dashboard.md](phase5_dashboard.md) |
| 6 | 통합·자동 시작 | ⬜ | ⬜ | — |

**중요:** 지금까지 작성한 파일은 개발 PC(Mac, ROS 없음)에서 문법 검사만 통과했다 (Phase 3 상태머신, Phase 4 판정·얼굴 DB, Phase 5 웹 앱은 pytest 로 로직까지 검증. Phase 5 화면은 데모 모드 + 헤드리스 Chrome 으로 실제 렌더링·SSE·MJPEG·알람 팝업 확인). Jetson 에서 `colcon build` 와 실제 실행은 아직 한 번도 하지 않았다.

## 2. 확정된 결정사항
| 항목 | 결정 | 영향 |
|---|---|---|
| 하드웨어 | Yahboom ROSMASTER R2 (Ackermann 조향) + Jetson Orin Nano Super 8GB | 제자리 회전 불가 → Nav2 를 회전반경 기반으로 구성 |
| 소프트웨어 | JetPack 6.x / Ubuntu 22.04 / ROS 2 Humble, Yahboom 드라이버 재사용 | 직접 작성은 보안 로직(순찰·인식·대시보드)만 |
| 알람 채널 | **iPad 웹 대시보드** (Safari) | Telegram·이메일·스피커는 이후 확장 옵션. 웹이라 iPad 잠금 시 알람 불가 |
| 대시보드 기술 | **Starlette + SSE** (계획서는 FastAPI + WebSocket) | 설치 최소화, Safari 자동 재연결. 명령은 POST |
| 알람 묶기 | 같은 종류 감지가 2분 이내로 이어지면 사건 1건, 새 사건만 팝업·사이렌 | `dashboard_params.yaml` → `incident_window_sec` |
| 대시보드 비밀번호 | `~/.patrol/dashboard_password` 파일 (설정 파일에 쓰지 않음) | 비어 있으면 로그인 없음 |
| 수동 조작 | **Yahboom 공식 iOS 앱** | 앱과 Nav2 의 `/cmd_vel` 충돌 → Phase 6 에서 `twist_mux` |
| 인식 방식 | **얼굴 인식** (YOLO 사람 감지 → SCRFD 얼굴 → ArcFace 비교), 전부 Jetson 로컬 | 얼굴 DB·스냅샷은 `~/.patrol/` (저장소 밖) |
| 인식 노드 구조 | 감지+인식을 **한 노드**(`security_vision`)로 통합 (계획서는 2개) | 프레임 중복 전달 없음, 메모리 절약 |
| 미등록자 쿨다운 | 20초 (계획서 60초) | 미등록자가 계속 보이면 순찰 관찰이 이어지도록. 알람 묶기는 Phase 5 |
| 작업 방식 | 단계별로 파일 작성 → 사용자가 요청하면 `main` 에 커밋·push | — |

## 3. 가정값 / 확인 필요 (TODO)
Phase 0 점검 전이라 아래는 **가정값**이다. 실측·점검 후 고친다.

| 항목 | 현재 가정 | 바꿀 곳 |
|---|---|---|
| 라이다 토픽 | `/scan` | launch 인자 `scan_topic`, `nav2_params.yaml` 의 costmap `scan.topic` |
| 로봇 기준 프레임 | `base_footprint` | launch 인자 `base_frame` (Nav2 는 일괄 치환됨) |
| 카메라 토픽 | `/camera/color/image_raw` | `vision_params.yaml` → `image_topic` |
| 얼굴 판정 임계값 | 등록 ≥ 0.45, 미등록 < 0.30 | `vision_params.yaml` → `match_threshold`/`unknown_threshold` (`phase4_vision.md` §5) |
| Jetson Python 환경 | torch·ultralytics·onnxruntime-gpu·insightface 미설치, numpy<2 필요 | `phase4_vision.md` §2 |
| 배터리 전압 토픽 | `/voltage` (std_msgs/Float32) | `patrol_params.yaml` → `battery_topic` |
| 저전압 기준 | 10.5 V (3S 가정) | `patrol_params.yaml` → `low_voltage` |
| 순찰 지점 | `start` 1개뿐 | `tools/record_waypoint.py --append` 로 수집 |
| 최소 회전반경 | 0.45 m | `nav2_params.yaml` → `minimum_turning_radius` |
| 차체 외곽 | 0.34 × 0.24 m (중심 원점) | `nav2_params.yaml` → 두 costmap `footprint` |
| 안전 최대 속도 | 0.30 m/s (추종 0.25) | `velocity_smoother.max_velocity`, `desired_linear_vel` |
| Yahboom 도커 사용 여부 | 미확인 | Phase 0 |
| iPad 접속 | 같은 Wi-Fi `http://<jetson-ip>:8080`, 외부는 Tailscale | `phase5_dashboard.md` §4·§6 |
| GitHub 저장소 공개 여부 | 미확인 | 공개면 `maps/` 를 `.gitignore` 에 추가 (집 구조 정보) |

## 4. 파일 지도
```
docs/PLAN.md                     전체 계획 (승인본)
docs/PROGRESS.md                 이 문서
docs/phase0_checklist.md         Phase 0 점검표
docs/phase1_mapping.md           Phase 1 지도 작성 가이드
docs/phase2_navigation.md        Phase 2 Nav2 가이드 + 튜닝 표
docs/phase3_patrol.md            Phase 3 순찰 가이드
docs/phase4_vision.md            Phase 4 설치·등록·임계값 조정·테스트
docs/phase5_dashboard.md         Phase 5 화면·데모·설치·iPad 설정·API
scripts/phase0_check.sh          Jetson 환경·센서·TF 자동 점검 → phase0_report_*.txt
scripts/save_map.sh              지도 저장 (pgm/yaml + posegraph, 기존 지도 백업)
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
    config/slam_toolbox_mapping.yaml
    config/nav2_params.yaml        SmacPlannerHybrid + RPP, Spin 없음
    config/waypoints.yaml          순찰 지점·dwell·loop·retries·schedule (현재 start 1개뿐)
    config/patrol_params.yaml      배터리 토픽·저전압·보안 이벤트 대응 시간
    config/vision_params.yaml      카메라 토픽·모델·임계값·투표·쿨다운·저장 경로
    config/dashboard_params.yaml   포트·DB·알람 묶기 시간·보관 기간
    behavior_trees/navigate_ackermann.xml
  security_msgs/                 SecurityEvent.msg (REGISTERED/UNKNOWN/NO_FACE)
  patrol_manager/                (ament_python) 순찰 노드
    state_machine.py               ROS 무관 상태머신 (IDLE/NAVIGATING/DWELLING/INVESTIGATING/RETURNING)
    patrol_node.py                 Nav2 NavigateToPose 액션 클라이언트, /patrol/* 서비스, /patrol/status JSON
    waypoints.py                   waypoints.yaml 로딩
    test/test_state_machine.py     pytest (Mac 에서 실행 가능)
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
1. Jetson 에서 저장소 받기 및 빌드
   ```bash
   git clone https://github.com/KwanyoungSong/claude-practice.git   # 이미 있으면 git pull
   cd claude-practice/ros2_ws && colcon build --symlink-install && source install/setup.bash
   ```
2. Yahboom bringup 실행 후 `bash scripts/phase0_check.sh` → `phase0_report_*.txt` 확보
3. 차체 실측: 최소 회전반경, 외곽 크기, `base_footprint` 원점 위치 (`docs/phase2_navigation.md` §1)
4. 지도 작성: `ros2 launch patrol_bringup mapping.launch.py` → `bash scripts/save_map.sh home`
5. Nav2 테스트: `navigation.launch.py` → `tools/record_waypoint.py --append` 로 지점 3~5개 → `tools/nav_goal_test.py`
6. 순찰 테스트: `patrol.launch.py` → `/patrol/start`, 배터리 토픽 확인 (`docs/phase3_patrol.md` §4·§5)
7. 인식 준비: Python 라이브러리 설치·YOLO 엔진 변환 → 얼굴 등록 → 임계값 조정 (`docs/phase4_vision.md` §2~§6)
8. 대시보드: (지금 바로 가능) Mac 에서 데모로 iPad 화면 확인 → Jetson 에 starlette·uvicorn 설치 → 비밀번호 파일 → iPad 홈 화면 추가 (`docs/phase5_dashboard.md`)

### Claude 에게 요청할 일
- (2·3 결과 전달 시) 토픽·프레임·실측값을 설정 파일에 반영
- (빌드/실행 오류 시) 로그를 붙여 넣고 수정 요청
- Phase 6 통합: 전체 기동 launch, systemd 자동 시작, `twist_mux`(Yahboom 앱 우선), 로그·rosbag, 리소스 모니터링
- (선택) 데모로 본 대시보드 화면 수정 요청

## 6. 다음 세션 시작 방법
Claude Code 에서 이 저장소를 열고 예를 들어:
- "PROGRESS.md 보고 이어서 Phase 6 진행해줘"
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
| 2026-12-19 | (Phase 5 커밋) | security_dashboard 웹 앱·SSE·MJPEG·알람 묶기·로그인·데모 모드·iPad UI·테스트, dashboard launch |
