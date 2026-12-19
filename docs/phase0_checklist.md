# Phase 0 점검 체크리스트 (ROSMASTER R2 + Jetson Orin Nano Super)

Jetson에서 `scripts/phase0_check.sh`를 실행하면 아래 항목 대부분을 자동으로 확인한다.
결과는 표의 "결과" 칸에 직접 기록한다.

## 1. 시스템
| 항목 | 명령 | 기대값 | 결과 |
|---|---|---|---|
| JetPack / L4T 버전 | `cat /etc/nv_tegra_release` | R36.x (JetPack 6.x) | |
| Ubuntu 버전 | `lsb_release -a` | 22.04 | |
| 전원 모드 | `sudo nvpmodel -q` | MAXN SUPER | |
| 클럭 고정 | `sudo jetson_clocks` | 실행 완료 | |
| 메모리/스왑 | `free -h` | 스왑 ≥ 8GB 권장 | |
| 디스크 여유 | `df -h /` | ≥ 20GB | |
| 온도·전력 | `jtop` (`sudo pip3 install jetson-stats`) | 부하 시 < 80℃ | |

## 2. ROS 2 환경
| 항목 | 명령 | 기대값 | 결과 |
|---|---|---|---|
| ROS 배포판 | `echo $ROS_DISTRO` | humble | |
| 도커 사용 여부 | `docker ps` | Yahboom 컨테이너 사용 시 이름 기록 | |
| ROS_DOMAIN_ID | `echo $ROS_DOMAIN_ID` | 고정값 (예: 30), Mac과 동일하게 | |
| Yahboom 패키지 | `ros2 pkg list \| grep -i yahboom` | 드라이버·bringup 패키지 존재 | |
| Nav2 / slam_toolbox | `ros2 pkg list \| grep -E "nav2_bringup\|slam_toolbox"` | 둘 다 존재 | |

## 3. 센서·섀시 (Yahboom bringup 실행 후)
| 항목 | 명령 | 기대값 | 결과 |
|---|---|---|---|
| 라이다 모델 | 라벨/Yahboom 문서 확인 | 예: RPLIDAR A1 / S2, YDLIDAR 등 | |
| `/scan` 주기 | `ros2 topic hz /scan` | 5~15 Hz | |
| 카메라 토픽 | `ros2 topic list \| grep -i image` | RGB (+depth) 토픽 존재 | |
| 카메라 주기 | `ros2 topic hz <image 토픽>` | ≥ 15 Hz | |
| `/odom` | `ros2 topic hz /odom` | ≥ 20 Hz, 전진 시 x 증가 | |
| IMU | `ros2 topic list \| grep -i imu` | 존재 | |
| 배터리 전압 토픽 | `ros2 topic list \| grep -i -E "volt\|batt"` | 토픽 이름 기록 | |
| 수동 주행 | `ros2 run teleop_twist_keyboard teleop_twist_keyboard` | 전진·조향 정상 | |
| Yahboom 앱 주행 | iPad 앱 | 정상 | |

## 4. TF 트리
| 항목 | 명령 | 기대값 | 결과 |
|---|---|---|---|
| 프레임 구조 | `ros2 run tf2_tools view_frames` | `odom → base_footprint(base_link) → laser, camera_link` | |
| 라이다 방향 | RViz2에서 LaserScan 표시 | 로봇 정면 벽이 +x 방향에 표시 | |

## 5. 차체 실측 (Nav2 설정에 필요)
| 항목 | 측정값 |
|---|---|
| 차체 길이 × 폭 (m) | |
| 휠베이스 (m) | |
| 최소 회전반경 (m) — 최대 조향으로 원 주행 후 지름/2 | |
| 최대 안전 속도 (m/s) | |
| 라이다 장착 위치 (base 기준 x, y, z) | |

## 6. 원격 개발 환경 (Mac)
- [ ] `ssh <user>@<jetson-ip>` 접속 확인, SSH 키 등록
- [ ] VS Code Remote-SSH로 Jetson 폴더 열기
- [ ] Foxglove Studio 연결 (`ros2 launch foxglove_bridge foxglove_bridge_launch.xml`) → `/scan`, `/odom` 시각화

## 완료 기준
키보드/앱으로 주행하면서 RViz(또는 Foxglove)에서 scan·odom·TF가 정상으로 보인다.
위 3·5번 표의 값(토픽 이름, 회전반경 등)은 Phase 1~3 설정 파일에 그대로 반영한다.
