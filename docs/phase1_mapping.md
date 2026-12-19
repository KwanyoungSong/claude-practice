# Phase 1 지도 작성 가이드 (slam_toolbox)

## 0. 준비 (최초 1회, Jetson)
```bash
sudo apt install ros-humble-slam-toolbox ros-humble-nav2-map-server ros-humble-nav2-bringup \
                 ros-humble-foxglove-bridge          # 이미 있으면 생략
cd ~/claude-practice/ros2_ws
colcon build --symlink-install --packages-select patrol_bringup
source install/setup.bash
```
> Yahboom 도커 컨테이너를 쓰는 경우 위 명령은 컨테이너 안에서 실행하고, 저장소 폴더를 컨테이너에 마운트한다.

## 1. 실행 순서 (터미널 3개)
| 터미널 | 명령 |
|---|---|
| ① 섀시·라이다 | Yahboom bringup launch (Phase 0 에서 확인한 명령) |
| ② SLAM | `ros2 launch patrol_bringup mapping.launch.py use_foxglove:=true` |
| ③ 저장 | 지도 완성 후 `bash scripts/save_map.sh home` |

- 기준 프레임이 `base_link` 이면: `mapping.launch.py base_frame:=base_link`
- 라이다 토픽이 다르면: `scan_topic:=/<토픽명>`
- Mac 에서 Foxglove Studio → `ws://<jetson-ip>:8765` 연결 → **Map(`/map`)**, **LaserScan(`/scan`)**, **TF** 패널 추가

## 2. 주행 요령 (Yahboom 앱)
1. 시작 위치를 정하고(나중에 순찰 시작점/충전 위치) 표시해 둔다
2. **0.2 m/s 이하**로 천천히, 조향은 부드럽게. 급회전은 스캔 매칭을 깨뜨린다
3. 벽을 따라 방 둘레를 먼저 한 바퀴 → 그다음 가운데 공간
4. 마지막에 **시작점으로 돌아와** 1~2초 정지 → 루프 클로저로 지도 보정
5. 지도에 벽이 두 겹으로 보이면: 해당 지점으로 다시 천천히 지나가거나, 처음부터 다시

주의
- 거울·유리문·검은 가구는 라이다가 잘 못 본다 → 지도에서 나중에 수동 보정
- 사람·반려동물이 움직이지 않을 때 작업
- 문은 순찰 때와 같은 상태(열림/닫힘)로 두기

## 3. 저장 결과 확인
`ros2_ws/src/patrol_bringup/maps/` 에 생성:
| 파일 | 용도 |
|---|---|
| `home.pgm`, `home.yaml` | Phase 2 Nav2 `map_server` 가 사용하는 지도 |
| `home.posegraph`, `home.data` | slam_toolbox 로 지도를 이어서 그리거나 수정할 때 |

확인 항목
- [ ] 벽 선이 한 줄로 깔끔하다 (두 겹·휘어짐 없음)
- [ ] 방 전체가 닫힌 윤곽으로 보인다
- [ ] `home.yaml` 의 `resolution: 0.05`, `origin` 값이 들어 있다

## 4. 지도 다듬기 (선택)
- GIMP 등으로 `home.pgm` 열기: 검정=벽, 흰색=빈 공간, 회색=미탐색
- 라이다 노이즈 점은 흰색으로, 유리문·계단 등 가면 안 되는 곳은 검정으로 칠한다
- **금지 구역(Keepout)**: `home.pgm` 을 `keepout_mask.pgm` 으로 복사 → 금지 구역만 검정, 나머지 흰색 → Phase 2 Keepout filter 에서 사용 (`home.yaml` 도 `keepout_mask.yaml` 로 복사 후 `image:` 수정)

## 5. 개인정보 메모
지도 파일은 집 구조 정보다. GitHub 저장소가 공개(public)라면 `maps/` 를 `.gitignore` 에 추가하는 것을 권장.

## 완료 기준
벽 선이 겹침 없이 깔끔한 `home.pgm/yaml` 저장 → Phase 2(Nav2) 진행
