# Phase 5 iPad 웹 대시보드 가이드 (security_dashboard)

## 1. 화면 구성 (iPad 가로)
| 영역 | 내용 |
|---|---|
| 상단 바 | 연결 상태, 순찰 상태(관찰 중이면 빨간 깜빡임), 배터리 전압, **🔔 알람 소리 켜기**, 시계 |
| 카메라 | `security_vision` 의 박스·이름 표시 영상 (MJPEG). 초록 = 등록자, 빨강 = 미등록자 |
| 지도 | Phase 1 지도 + 로봇 위치·방향(초록 화살표) + 순찰 지점(현재 지점 주황) + 주행 경로 + 확인 안 한 알람 위치(빨간 원) |
| 상태 | 순찰 사유, 현재 지점, 바퀴 수, 최근 감지, 오늘 감지 횟수 |
| 제어 | 순찰 시작 / 정지 / 복귀, 인식 켜기·끄기, 얼굴 DB 다시 읽기 |
| 알람 | 사건 목록 (스냅샷 썸네일, 횟수, 시간, 위치), 개별·전체 확인 |
| 알람 팝업 | 새 미등록자 사건 → 전체 화면 빨간 경고 + 사이렌 + 스냅샷. 얼굴 미확인 → 노란 팝업 + 짧은 알림음 |

### 알람 묶기 규칙
- 같은 종류(미등록자 / 얼굴 미확인) 감지가 **2분 이내**로 이어지면 하나의 사건으로 묶고 횟수(×N)만 늘린다
- 팝업과 사이렌은 **새 사건일 때만**. 확인을 눌러도 같은 사건이 이어지는 동안은 다시 울리지 않는다
- 등록자 감지는 사건을 만들지 않고 화면 아래에 "👋 이름 확인" 토스트만 띄운다

## 2. 구조
```
ROS 토픽 ──► ros_bridge (rclpy, 백그라운드 스레드) ──► Hub ──► SSE /api/stream ──► iPad
                                                    └─► MJPEG /stream.mjpg
iPad 버튼 ──► POST /api/... ──► ros_bridge ──► /patrol/*, /security/* 서비스
보안 이벤트 ──► SQLite (~/.patrol/dashboard.sqlite) 이력·사건 묶기
```
| 파일 | 역할 |
|---|---|
| `security_dashboard/app.py` | 웹 앱 (Starlette). 로그인, API, SSE, MJPEG, 스냅샷 |
| `security_dashboard/hub.py` | ROS 스레드 ↔ 웹 사이 상태 전달 |
| `security_dashboard/store.py` | 이벤트 이력·사건 묶기 (SQLite) |
| `security_dashboard/mapimg.py` | `/map` → PNG (OpenCV 불필요) |
| `security_dashboard/auth.py` | 비밀번호 로그인 (서명된 쿠키, 30일 유지) |
| `security_dashboard/ros_bridge.py` | ROS 구독·서비스 호출 |
| `security_dashboard/main.py` | `dashboard_node` 진입점 |
| `security_dashboard/demo.py` | **데모 모드** (ROS 없이 가짜 로봇) |
| `security_dashboard/static/` | `index.html`, `app.js`, `style.css` (빌드 도구 없음) |

계획서와 다른 점
- FastAPI 대신 그 기반인 **Starlette** 를 직접 사용: 설치할 것이 적고 기능 차이 없음
- WebSocket 대신 **SSE**(Server-Sent Events): 서버→iPad 한 방향 푸시면 충분하고, Safari 가 끊기면 자동 재연결. 명령은 일반 POST 요청

## 3. 먼저 데모로 화면 확인 (Mac, 로봇 불필요)
```bash
pip install starlette uvicorn python-multipart pillow numpy pyyaml   # 이미 있으면 생략
cd ros2_ws/src/security_dashboard
python3 -m security_dashboard.demo
#   데모 대시보드: http://192.168.x.x:8080  ← iPad Safari 에서 이 주소로 접속
```
- **순찰 시작**을 누르면 가짜 로봇이 지도 위를 돌고, 8초 뒤 첫 미등록자 알람이 뜬다 (이후 약 40초마다 무작위 감지)
- 옵션: `--password 1234`(로그인 화면 확인), `--event-interval 15`(알람 자주), `--autostart`, `--first-event no_face`
- Mac 방화벽이 막으면 "시스템 설정 → 네트워크 → 방화벽"에서 python 허용

## 4. Jetson 설치·실행
```bash
# Ubuntu 22.04 apt 의 starlette/uvicorn 은 너무 오래돼서 pip 사용
python3 -m pip install "starlette>=0.37" "uvicorn>=0.29" python-multipart "numpy<2"

cd ~/claude-practice/ros2_ws
colcon build --symlink-install --packages-select security_msgs security_dashboard patrol_bringup
source install/setup.bash

# 대시보드만
ros2 launch patrol_bringup dashboard.launch.py
# 전체 (Nav2 + 순찰 + 대시보드[기본 켜짐] + 인식)
ros2 launch patrol_bringup patrol.launch.py vision:=true
```
iPad Safari → `http://<jetson-ip>:8080` (Jetson IP 는 `hostname -I`)

### 비밀번호 설정 (권장)
설정 파일은 Git 에 올라가므로 비밀번호는 별도 파일에 둔다.
```bash
mkdir -p ~/.patrol && printf '%s' '원하는비밀번호' > ~/.patrol/dashboard_password && chmod 600 ~/.patrol/dashboard_password
```
노드를 다시 시작하면 로그인 화면이 나온다. 비밀번호를 바꾸면 기존 로그인은 모두 풀린다.

## 5. iPad 설정
1. Safari 로 접속 → 공유 버튼 → **홈 화면에 추가** → 전체 화면 앱처럼 사용
2. 열 때마다 **🔔 알람 소리 켜기**를 한 번 누른다 (iOS 는 화면을 터치하기 전에는 소리를 낼 수 없음)
3. 설정 → 디스플레이 및 밝기 → 자동 잠금 **안 함** (감시용으로 켜 둘 때). 충전기 연결 권장
4. 무음 스위치/집중 모드가 켜져 있어도 웹 소리는 날 수 있지만, 볼륨은 올려 둔다

> 한계: 웹 페이지라서 iPad 가 잠기거나 Safari 가 백그라운드로 가면 알람이 울리지 않는다.
> 잠금 상태에서도 받으려면 Phase 6 확장 옵션(Telegram 푸시 등)을 추가한다.

## 6. 외부(집 밖)에서 접속 (선택)
공유기 포트포워딩은 하지 말 것 (인증이 단순함). 대신 **Tailscale**:
Jetson 과 iPad 에 Tailscale 설치 → 같은 계정 로그인 → `http://<jetson-tailscale-ip>:8080`

## 7. API (참고)
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/state` | 현재 상태 전체 |
| GET | `/api/stream` | SSE: `state`, `patrol`, `vision`, `pose`, `path`, `waypoints`, `map_meta`, `event`, `incident`, `heartbeat` |
| GET | `/stream.mjpg` | 카메라 MJPEG |
| GET | `/api/map.png` | 지도 |
| POST | `/api/patrol/{start\|stop\|return_home}` | 순찰 제어 |
| POST | `/api/vision/{enable\|disable\|reload}` | 인식 제어 |
| GET | `/api/events?limit=&type=` | 이벤트 이력 |
| GET | `/api/incidents?unacked=1` | 사건 목록 |
| POST | `/api/incidents/{id}/ack`, `/api/incidents/ack_all` | 확인 처리 |
| GET | `/api/faces` | 등록 사용자 |

## 8. 테스트
### 개발 PC
```bash
cd ros2_ws/src/security_dashboard && python3 -m pytest test -q
```
### 로봇 — 완료 기준: iPad 에서 순찰 시작 → 미등록자 등장 → 5초 이내 알람
| 확인 | 방법 |
|---|---|
| 연결 | 상단 "● 연결됨", Jetson 노드를 껐다 켜면 자동 재연결 |
| 지도 | Nav2 실행 후 지도·로봇 화살표 표시, 로봇을 움직이면 화살표가 따라옴 |
| 영상 | `vision:=true` 일 때 카메라 표시 |
| 제어 | 시작/정지/복귀 버튼 → 로봇 반응, 상태 배지 변경 |
| 알람 | 미등록자(협조자)가 카메라 앞에 섬 → 팝업·사이렌까지 걸린 시간 측정 (목표 5초 이내) |
| 묶기 | 1분 동안 서 있으면 알람 1건, 횟수만 증가 |
| 로그인 | 비밀번호 설정 후 다른 기기로 접속 → 로그인 화면 |
