#!/usr/bin/env bash
# Phase 0 자동 점검 스크립트 — Jetson(또는 Yahboom ROS 2 컨테이너) 안에서 실행
# 사용법: bash scripts/phase0_check.sh [결과파일]
# Yahboom bringup(섀시·라이다·카메라)을 먼저 실행한 상태여야 3번 항목이 의미 있다.

OUT="${1:-phase0_report_$(date +%Y%m%d_%H%M).txt}"
exec > >(tee "$OUT") 2>&1

section() { printf '\n===== %s =====\n' "$1"; }
run() { printf '\n$ %s\n' "$*"; timeout 15 bash -c "$*" || echo "(실패 또는 시간 초과)"; }

section "1. 시스템"
run "cat /etc/nv_tegra_release"
run "lsb_release -ds"
run "sudo -n nvpmodel -q 2>/dev/null || echo 'sudo 필요: sudo nvpmodel -q 로 직접 확인'"
run "free -h"
run "df -h /"
run "cat /sys/devices/virtual/thermal/thermal_zone*/temp | awk '{printf \"%.1f C\\n\", \$1/1000}'"

section "2. ROS 2 환경"
run "echo ROS_DISTRO=\$ROS_DISTRO ROS_DOMAIN_ID=\${ROS_DOMAIN_ID:-미설정} RMW=\${RMW_IMPLEMENTATION:-기본}"
run "command -v docker >/dev/null && docker ps --format '{{.Names}}\t{{.Image}}' || echo 'docker 없음'"
if ! command -v ros2 >/dev/null; then
  echo "ros2 명령이 없습니다. ROS 환경(source /opt/ros/humble/setup.bash 또는 Yahboom 컨테이너)에서 다시 실행하세요."
  exit 1
fi
run "ros2 pkg list | grep -i -E 'yahboom|rosmaster' || echo 'Yahboom 패키지 이름 확인 필요'"
run "ros2 pkg list | grep -E '^(nav2_bringup|slam_toolbox|nav2_simple_commander|twist_mux|foxglove_bridge)$'"

section "3. 토픽·센서"
run "ros2 topic list"
for t in /scan /odom; do
  run "timeout 6 ros2 topic hz $t --window 20 | tail -n 3"
done
IMG=$(ros2 topic list 2>/dev/null | grep -i -E 'image_raw$|color/image' | head -n 1)
if [ -n "$IMG" ]; then
  run "timeout 6 ros2 topic hz $IMG --window 20 | tail -n 3"
else
  echo "카메라 이미지 토픽을 찾지 못했습니다 — 카메라 launch 확인"
fi
run "ros2 topic list | grep -i -E 'imu|volt|batt'"
run "ros2 topic echo /scan --once --field range_max"

section "4. TF"
run "timeout 8 ros2 run tf2_ros tf2_echo odom base_footprint 2>&1 | head -n 6 || true"
run "timeout 8 ros2 run tf2_ros tf2_echo odom base_link 2>&1 | head -n 6 || true"
echo "전체 트리: ros2 run tf2_tools view_frames  (frames.pdf 생성)"

echo
echo "보고서 저장: $OUT"
