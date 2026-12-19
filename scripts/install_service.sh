#!/usr/bin/env bash
# 부팅 시 순찰 시스템 자동 시작 (systemd) 설치/제거 — Jetson 에서 실행
#   bash scripts/install_service.sh --dry-run    # 만들 파일 내용만 보기
#   bash scripts/install_service.sh              # 설치 (sudo 필요)
#   bash scripts/install_service.sh --uninstall  # 제거
set -euo pipefail

NAME=security-patrol
UNIT=/etc/systemd/system/$NAME.service
REPO="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$HOME/.patrol/patrol.env"
MODE="${1:-install}"

if [ "$MODE" = "--uninstall" ]; then
  sudo systemctl disable --now "$NAME" 2>/dev/null || true
  sudo rm -f "$UNIT"
  sudo systemctl daemon-reload
  echo "제거 완료 ($ENV_FILE 은 남겨 둠)"
  exit 0
fi

read -r -d '' ENV_TEMPLATE <<EOF || true
# 순찰 시스템 설정 (scripts/run_patrol.sh 가 읽음). 수정 후: sudo systemctl restart $NAME
ROS_SETUP=/opt/ros/humble/setup.bash
WS_SETUP=$REPO/ros2_ws/install/setup.bash
ROS_DOMAIN_ID=30
# security_patrol.launch.py 인자 (예: vision:=true autostart:=true record:=true)
LAUNCH_ARGS="vision:=true autostart:=false record:=false"
# Yahboom 드라이버·카메라 launch "패키지/파일" — Phase 0 에서 확인한 이름. 비우면 따로 실행해야 함
ROBOT_LAUNCH=""
CAMERA_LAUNCH=""
# Yahboom ROS 가 도커 컨테이너 안에 있으면 컨테이너 이름
DOCKER_CONTAINER=""
# 부팅 직후 USB 장치 준비 대기(초)
BOOT_DELAY=15
EOF

read -r -d '' UNIT_CONTENT <<EOF || true
[Unit]
Description=ROSMASTER R2 security patrol (ROS 2)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$REPO
ExecStart=$REPO/scripts/run_patrol.sh
Restart=on-failure
RestartSec=10
# SIGINT 로 종료해야 ros2 launch 가 노드를 정상 종료 (cmd_vel_guard 가 정지 명령 발행)
KillSignal=SIGINT
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
EOF

if [ "$MODE" = "--dry-run" ]; then
  echo "===== $ENV_FILE (없을 때만 생성) ====="; echo "$ENV_TEMPLATE"
  echo; echo "===== $UNIT ====="; echo "$UNIT_CONTENT"
  exit 0
fi

[ -f "$REPO/ros2_ws/install/setup.bash" ] || { echo "먼저 colcon build 하세요 ($REPO/ros2_ws)"; exit 1; }
chmod +x "$REPO/scripts/run_patrol.sh"
mkdir -p "$HOME/.patrol"
if [ ! -f "$ENV_FILE" ]; then
  echo "$ENV_TEMPLATE" > "$ENV_FILE"
  echo "설정 파일 생성: $ENV_FILE  ← ROBOT_LAUNCH 등을 먼저 채우세요"
fi
echo "$UNIT_CONTENT" | sudo tee "$UNIT" > /dev/null
sudo systemctl daemon-reload
sudo systemctl enable "$NAME"
echo
echo "설치 완료 (다음 부팅부터 자동 시작)"
echo "  지금 시작:   sudo systemctl start $NAME"
echo "  상태:        systemctl status $NAME"
echo "  로그:        journalctl -u $NAME -f"
echo "  자동 시작 끄기: sudo systemctl disable $NAME"
