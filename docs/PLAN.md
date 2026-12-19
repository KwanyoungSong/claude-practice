# ROSMASTER R2 순찰·침입자 경고 로봇 구축 계획

## Context
- 하드웨어: Yahboom ROSMASTER R2 (Ackermann 조향 섀시) + Jetson Orin Nano Super 8GB, 조립 완료
- 목표: ① 라이다 SLAM으로 방 지도 작성 → ② 지도 위 웨이포인트 순찰 → ③ 카메라로 사람 감지 + 얼굴 인식 → ④ 미등록 사용자 발견 시 **iPad 웹 대시보드**에 알람 표시(스냅샷 + 위치 + 실시간 영상)
- 수동 조작: Yahboom 공식 iOS 앱(지도 작성 중 수동 주행, 비상 조작용)
- 현재 저장소(`claude-practice`)는 README만 있는 빈 상태 → 여기에 ROS 2 워크스페이스를 새로 만든다

## 전체 아키텍처
```
[Lidar] ─► slam_toolbox(지도작성) / AMCL(위치추정) ─► Nav2 ─► /cmd_vel ─► Yahboom base driver
[Camera] ─► person_detector(YOLOv8n TensorRT) ─► face_recognizer(SCRFD+ArcFace) ─► /security/event
patrol_manager(웨이포인트 순환, 이벤트 시 정지/회전 추적) ◄──┘
dashboard_server(FastAPI + WebSocket + MJPEG) ─► iPad Safari (지도, 로봇 위치, 영상, 알람 목록, 순찰 시작/정지)
```
- 소프트웨어 기반: JetPack 6.x(Ubuntu 22.04) + ROS 2 Humble (Yahboom 제공 이미지/도커의 드라이버·라이다·카메라 패키지 재사용)
- 직접 작성하는 것은 보안 로직(인식·순찰·대시보드)뿐, 섀시/센서 드라이버는 Yahboom 패키지를 그대로 사용

## 저장소 구조 (신규 생성)
```
ros2_ws/src/
  patrol_bringup/      # launch, Nav2 params(Ackermann용), 지도(maps/), 웨이포인트(yaml)
  patrol_manager/      # 순찰 상태머신 (Python, nav2_simple_commander 사용)
  security_vision/     # person_detector, face_recognizer 노드
  security_dashboard/  # FastAPI 웹서버 + 정적 웹페이지(iPad용)
  security_msgs/       # SecurityEvent.msg 등
tools/enroll_faces.py  # 등록 사용자 얼굴 임베딩 생성
docs/                  # 단계별 셋업 기록
```

## 단계별 계획

### Phase 0. 기반 점검 (1~2일)
1. Jetson 전원 모드 `MAXN SUPER` 설정, `jtop`으로 온도·전력 확인, 시스템 스왑 확보
2. Yahboom 이미지의 ROS 2 Humble 환경 확인 (도커 사용 여부, `ROS_DOMAIN_ID` 고정)
3. 하드웨어 단위 테스트
   - 라이다: `/scan` 토픽 주기·범위 확인 (RViz2/Foxglove)
   - 카메라: `/image_raw`(또는 depth 카메라 토픽) 확인
   - 섀시: Yahboom 앱 및 `teleop_twist_keyboard`로 전진·조향 확인, `/odom`·IMU 확인
4. TF 트리 확인: `map → odom → base_footprint → laser / camera_link` (`ros2 run tf2_tools view_frames`)
5. 개발 PC(Mac)↔Jetson 원격 개발 환경: SSH + VS Code Remote, Foxglove Studio로 시각화
- **완료 기준**: 키보드로 주행하면서 RViz에서 scan·odom이 정상으로 보임

### Phase 1. 지도 작성 (SLAM) (2~3일)
1. `slam_toolbox` (online_async) 실행, Yahboom 앱으로 천천히 수동 주행하며 방 전체 스캔
   - 팁: 0.2m/s 이하, 루프 클로저를 위해 시작점으로 돌아오기, 거울·유리면 주의
2. `map_saver_cli`로 `patrol_bringup/maps/home.yaml/.pgm` 저장, 필요 시 GIMP로 노이즈 정리
3. 지도에 금지 구역(케이블, 계단 등) 정의 → Nav2 Keepout filter 마스크 준비
- **완료 기준**: 벽 선이 겹침 없이 깔끔한 지도 저장

### Phase 2. 자율주행 (Nav2) (3~5일) — 가장 튜닝이 많은 단계
1. `map_server` + `AMCL` 로 위치 추정, 초기 위치 설정 검증
2. **Ackermann 차량에 맞춘 Nav2 설정** (일반 차동구동 기본값을 쓰면 안 됨)
   - Planner: `SmacPlannerHybrid` (최소 회전반경 = R2 실측값, `motion_model: DUBIN` 또는 `REEDS_SHEPP`로 후진 허용)
   - Controller: `RegulatedPurePursuitController` (`use_rotate_to_heading: false`, 후진 허용 설정)
   - footprint는 실제 차체 크기 + 여유 2~3cm
   - 좁은 방이면 회전반경 때문에 갈 수 없는 지점이 생김 → 웨이포인트를 넓은 공간에 배치
3. RViz에서 `Nav2 Goal`로 단일 목표 이동 → 복구 동작(back up) 검증
- **완료 기준**: 방 안 임의 목표 10회 중 9회 이상 충돌 없이 도착

### Phase 3. 순찰 (2~3일)
1. `patrol_bringup/config/waypoints.yaml`에 순찰 지점(x, y, yaw) 정의 (RViz 클릭으로 좌표 수집)
2. `patrol_manager` 노드: `nav2_simple_commander.BasicNavigator.followWaypoints()` 기반 상태머신
   - 상태: `IDLE → PATROLLING → INVESTIGATING(이벤트 시 정지·대상 방향으로 회전) → PATROLLING`, `DOCKING/IDLE`(배터리 낮음)
   - 각 지점에서 N초 정지 후 제자리 스캔(Ackermann이라 소폭 전후진으로 방향 전환)
   - 서비스: `/patrol/start`, `/patrol/stop`, `/patrol/status` 토픽
   - 배터리 전압(Yahboom 드라이버 토픽) 임계치 이하 시 시작점 복귀
3. 스케줄 순찰(예: 매 30분) 옵션
- **완료 기준**: 1시간 연속 순찰 무중단

### Phase 4. 사람 감지 + 얼굴 인식 (4~6일)
1. `person_detector`: YOLOv8n(또는 v11n) → TensorRT FP16 엔진 변환, `person` 클래스만, 5~10 FPS 목표
2. `face_recognizer`: 사람 bbox 내에서 SCRFD로 얼굴 검출 → ArcFace(InsightFace `buffalo_s`) 임베딩 → 등록 DB와 코사인 유사도 비교
   - ONNX Runtime GPU(TensorRT EP)로 Jetson에서 전부 로컬 처리 (외부 전송 없음)
3. `tools/enroll_faces.py`: 사용자당 정면·좌우·조명 다른 사진 10~20장 → 평균 임베딩을 `faces_db/*.npy` 저장
4. **오탐 방지 판정 로직** (핵심)
   - 얼굴이 일정 크기 이상 보일 때만 판정, 3~5프레임 연속 결과로 다수결
   - `registered`(유사도 ≥ 임계값) / `unknown`(얼굴 보였지만 불일치) / `no_face`(사람은 있으나 얼굴 안 보임) 3분류
   - `unknown` 확정 시에만 경고, `no_face`는 로봇이 INVESTIGATING으로 접근·회전해 재시도
   - 같은 사람 반복 알람 억제(쿨다운 60초)
5. `SecurityEvent.msg`: timestamp, type, confidence, 로봇 pose(map 좌표), snapshot 경로
- **완료 기준**: 등록자 20회 시도 오경보 ≤1회, 미등록자 감지율 ≥90% (조명 좋은 조건)

### Phase 5. iPad 웹 대시보드 (3~4일)
1. `security_dashboard`: FastAPI 서버를 ROS 2 노드(rclpy) 안에서 실행
   - `/stream.mjpg`: 카메라 영상(감지 bbox 오버레이)
   - `/ws`: WebSocket으로 로봇 pose, 순찰 상태, 배터리, 보안 이벤트 실시간 푸시
   - `/api/patrol/start|stop`, `/api/events`(이력, SQLite 저장), `/api/faces`(등록 관리)
2. 프론트엔드: 단일 HTML + JS(빌드 도구 없이), iPad Safari 가로 화면 기준 레이아웃
   - 지도 이미지 위 로봇 위치·순찰 경로 표시, 알람 발생 시 화면 붉게 + 소리 + 스냅샷 카드
   - Safari 오디오는 사용자 터치 후 재생 가능 → "알람 활성화" 버튼 필요
   - iPad 홈 화면에 추가(PWA)해서 전용 앱처럼 사용
3. 접근: 같은 Wi-Fi 내 `http://<jetson-ip>:8080`, 간단한 비밀번호 인증 / 외부 접속이 필요하면 Tailscale
- **완료 기준**: iPad에서 순찰 시작 → 미등록자 등장 → 5초 이내 대시보드 알람

### Phase 6. 통합·안정화 (지속)
1. `patrol_bringup/launch/security_patrol.launch.py` 하나로 전체 기동, systemd 서비스로 부팅 시 자동 시작
2. **Yahboom 앱과 충돌 관리**: 앱과 Nav2가 동시에 `/cmd_vel` 발행 시 충돌 → `twist_mux`로 우선순위 (앱 수동 조작 > Nav2), 앱 조작 시 순찰 자동 일시정지
3. 로그·rosbag 기록, 열/메모리 모니터링(동시 실행 시 8GB 한계 확인)
4. 확장 옵션(이후): 로봇 스피커 TTS 경고, Telegram 푸시, 야간 IR 조명, 자동 충전 도킹

## 리스크 및 대응
| 리스크 | 대응 |
|---|---|
| Ackermann 회전반경으로 좁은 공간 주행 실패 | Hybrid-A* + 후진 허용, 웨이포인트를 넓은 곳에 배치 |
| 메모리/연산 부족 (SLAM+Nav2+YOLO+얼굴인식) | 순찰 중엔 지도작성 노드 끔, TensorRT FP16, 감지 FPS 제한, 얼굴 인식은 사람 감지 시에만 |
| 얼굴 인식 오경보 | 다중 프레임 투표, 3분류 판정, 임계값을 실제 환경 데이터로 조정 |
| 개인정보 | 모든 처리 로컬, 스냅샷 보관 기간 제한(예: 7일 자동 삭제), 대시보드 인증 |

## 검증 방법 (단계별 종단 테스트)
- Phase 0: `ros2 topic hz /scan /odom /image_raw`, RViz에서 TF 확인
- Phase 1~2: 저장된 지도로 Nav2 목표 10회 도착 성공률 기록
- Phase 3: 1시간 연속 순찰 rosbag 기록 후 실패 이벤트 확인
- Phase 4: 등록자/미등록자 시나리오 표(조명·거리·각도별) 작성해 오탐/미탐률 측정
- Phase 5~6: iPad에서 전체 시나리오 — 부팅 → 순찰 시작 → 미등록자 등장 → 알람·스냅샷 → 순찰 재개

## 바로 다음 작업 (승인 후)
1. 이 저장소에 `ros2_ws/` 골격과 `docs/phase0_checklist.md` 생성
2. Jetson에서 실행할 Phase 0 점검 명령 모음 스크립트 작성 (Yahboom 이미지의 패키지명·라이다 모델 확인 후 맞춤 조정)
