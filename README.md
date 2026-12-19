# ROSMASTER R2 순찰·침입자 경고 로봇

Yahboom ROSMASTER R2 + Jetson Orin Nano Super 8GB (ROS 2 Humble)

라이다 SLAM으로 방 지도를 만들고, 웨이포인트를 순찰하다가 등록되지 않은 사람의 얼굴을 인식하면 iPad 웹 대시보드에 알람을 띄웁니다.

> 📌 진행 현황·다음 작업: [`docs/PROGRESS.md`](docs/PROGRESS.md) · 전체 계획: [`docs/PLAN.md`](docs/PLAN.md)

## 구조
```
ros2_ws/src/
  patrol_bringup/      launch, Nav2(Ackermann) 설정, 지도, 웨이포인트
  patrol_manager/      순찰 상태머신
  security_vision/     사람 감지 + 얼굴 인식
  security_dashboard/  iPad용 웹 대시보드
  security_msgs/       SecurityEvent.msg
scripts/                  점검·지도 저장·실행·자동 시작·상태 점검 스크립트
docs/phase0_checklist.md  Phase 0 체크리스트
tools/                    지점 기록·Nav2 테스트·얼굴 등록 도구
```

## 진행 단계
- [ ] Phase 0 기반 점검 → `docs/phase0_checklist.md`
- [ ] Phase 1 SLAM 지도 작성 (slam_toolbox) → `docs/phase1_mapping.md`
- [ ] Phase 2 Nav2 자율주행 (Hybrid-A* + Regulated Pure Pursuit) → `docs/phase2_navigation.md`
- [ ] Phase 3 웨이포인트 순찰 → `docs/phase3_patrol.md`
- [ ] Phase 4 사람 감지 + 얼굴 인식 → `docs/phase4_vision.md`
- [ ] Phase 5 iPad 웹 대시보드 → `docs/phase5_dashboard.md` (데모: `python3 -m security_dashboard.demo`)
- [ ] Phase 6 통합·자동 시작 → `docs/phase6_integration.md`

## 빌드·실행 (Jetson)
```bash
cd ros2_ws
colcon build --symlink-install
source install/setup.bash
ros2 launch patrol_bringup security_patrol.launch.py   # 전체 실행
bash ../scripts/health_check.sh                       # 점검
bash ../scripts/install_service.sh                    # 부팅 시 자동 시작
```
iPad: `http://<jetson-ip>:8080`
