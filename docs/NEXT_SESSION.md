# 로봇 연동 첫날 — 다시 시작하는 방법

> 상태 (2026-12-19): Phase 0~6 코드는 모두 작성·push 완료 (`68324bd`). **Jetson 에서는 아직 한 번도 빌드·실행하지 않음.**
> 첫날 목표: **빌드 성공 → Phase 0 점검 → 차체 실측 → (여유 있으면) 지도 작성.** 순찰·인식은 그다음.

## 0. Claude Code 다시 열기 (Mac)
```bash
cd ~/aiproject/claude-practice
claude
```
첫 메시지 예:
> **"NEXT_SESSION.md 보고 로봇 연동 시작할게. 빌드 결과 붙여넣을게"** + 터미널 출력

Claude 는 `CLAUDE.md` → `docs/PROGRESS.md` 를 읽고 이어서 작업한다. 결과는 **터미널 출력을 그대로 복사해 붙여 넣으면** 된다 (요약하지 말고 오류 부분 전체).

## 1. Jetson 에 코드 받기·빌드 (약 10~20분)
Jetson 에 SSH 로 접속한 뒤 (Yahboom 이 도커를 쓴다면 **ROS 가 있는 컨테이너 안에서**):
```bash
cd ~
git clone https://github.com/KwanyoungSong/claude-practice.git    # 이미 있으면: cd claude-practice && git pull
cd ~/claude-practice/ros2_ws
source /opt/ros/humble/setup.bash
sudo apt update
rosdep install --from-paths src --ignore-src -y -r                # Nav2·slam_toolbox 등 의존 패키지
colcon build --symlink-install 2>&1 | tee ~/build_log.txt
source install/setup.bash
```
- 성공: 마지막에 `Summary: 5 packages finished`
- 실패: `~/build_log.txt` 의 오류 부분을 Claude 에 붙여 넣기 → **📋 붙여넣을 것 ①**

## 2. Phase 0 점검 (약 15분)
터미널 1 — Yahboom 드라이버·라이다·카메라 실행 (Yahboom 매뉴얼의 bringup 명령. 모르면 아래로 찾기):
```bash
ros2 pkg list | grep -i -E 'yahboom|lidar|laser|astra|orbbec|camera'
ls $(ros2 pkg prefix <위에서 나온 패키지>)/share/<패키지>/launch
```
터미널 2 — 점검:
```bash
cd ~/claude-practice && source ros2_ws/install/setup.bash
bash scripts/phase0_check.sh
```
→ `phase0_report_날짜.txt` 전체 내용 + **실행한 bringup 명령** → **📋 붙여넣을 것 ②**

(Mac 으로 파일 가져오기: Mac 터미널에서 `scp <user>@<jetson-ip>:~/claude-practice/phase0_report_*.txt ~/Desktop/`)

## 3. 차체 실측 (줄자, 약 10분) — `docs/phase2_navigation.md` §1
| 항목 | 재는 방법 | 값 |
|---|---|---|
| 차체 길이 × 폭 | 범퍼 끝~끝 (m) | |
| `base_footprint` 원점 | 뒷바퀴 축 중앙인지 차체 중앙인지 (Phase 0 보고서의 TF 로 확인) | |
| 최소 회전반경 | 핸들 최대로 꺾고 천천히 한 바퀴 → 바닥 원 지름 ÷ 2 | |
| 배터리 전압 | 완충 시 / Yahboom 저전압 경고 시 | |

→ 표 채워서 → **📋 붙여넣을 것 ③**. Claude 가 `nav2_params.yaml`·`patrol_params.yaml` 등에 반영한다.

## 4. (여유 있으면) 지도 작성 — `docs/phase1_mapping.md`
②·③ 반영본을 `git pull` 한 뒤:
```bash
ros2 launch patrol_bringup mapping.launch.py use_foxglove:=true     # Yahboom 앱으로 천천히 한 바퀴
bash scripts/save_map.sh home
```
지도 이미지(`maps/home.pgm`) 캡처 → 겹침·끊김이 있으면 Claude 에 보여 주기.

## 5. 그날 작업 마무리
- Claude 에 **"오늘 결과 PROGRESS.md 에 반영하고 커밋·push 해줘"**
- 다음 날 Jetson 에서 `git pull` 로 시작

## 미리 알아 두면 좋은 것
| 상황 | 대처 |
|---|---|
| Yahboom 이 도커 컨테이너 사용 | 저장소를 컨테이너가 보는 경로(마운트 폴더)에 clone. 컨테이너 이름도 Claude 에 알려 주기 |
| `rosdep` 이 일부 패키지를 못 찾음 | 무시하고(`-r`) 빌드 진행, 빌드 오류가 나면 그때 붙여 넣기 |
| 빌드 중 Jetson 멈춤 | `colcon build --symlink-install --parallel-workers 2` |
| Mac 에서 화면만 먼저 보기 | `cd ros2_ws/src/security_dashboard && python3 -m security_dashboard.demo --autostart --app-demo 20` → `http://localhost:8080` (iPad 는 `http://<mac-ip>:8080`) |
| 아직 순서가 남은 것 | Nav2 → 순찰 → 인식(라이브러리 설치) → 대시보드 → 통합: `docs/PROGRESS.md` §5 |
