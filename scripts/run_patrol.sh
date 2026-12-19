#!/usr/bin/env bash
# 전체 순찰 시스템 실행 (systemd 서비스가 호출, 직접 실행도 가능)
#   bash scripts/run_patrol.sh
# 설정: ~/.patrol/patrol.env  (scripts/install_service.sh 가 처음에 만들어 줌)
set -eo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$HOME/.patrol/patrol.env"
if [ -f "$ENV_FILE" ]; then
  set -a; . "$ENV_FILE"; set +a
fi

if [ "${BOOT_DELAY:-0}" -gt 0 ]; then
  echo "USB 장치(라이다·카메라) 준비 대기 ${BOOT_DELAY}s"
  sleep "$BOOT_DELAY"
fi

ARGS="${LAUNCH_ARGS:-}"
[ -n "${ROBOT_LAUNCH:-}" ]  && ARGS="$ARGS robot_launch:=$ROBOT_LAUNCH"
[ -n "${CAMERA_LAUNCH:-}" ] && ARGS="$ARGS camera_launch:=$CAMERA_LAUNCH"

ROS_SETUP="${ROS_SETUP:-/opt/ros/humble/setup.bash}"
WS_SETUP="${WS_SETUP:-$REPO/ros2_ws/install/setup.bash}"
CMD="source '$ROS_SETUP' && source '$WS_SETUP' && exec ros2 launch patrol_bringup security_patrol.launch.py $ARGS"

echo "ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-0}  args: $ARGS"
if [ -n "${DOCKER_CONTAINER:-}" ]; then
  # Yahboom 도커 컨테이너 안에서 실행 (저장소가 컨테이너의 같은 경로에 마운트돼 있어야 함)
  exec docker exec -i -e ROS_DOMAIN_ID "$DOCKER_CONTAINER" bash -c "$CMD"
else
  exec bash -c "$CMD"
fi
