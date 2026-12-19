#!/usr/bin/env bash
# Phase 1: 지도 저장 — mapping.launch.py 실행 중에 별도 터미널에서 실행
# 사용법: bash scripts/save_map.sh [지도이름]   (기본값: home)
#
# 생성 파일 (ros2_ws/src/patrol_bringup/maps/):
#   <이름>.pgm / <이름>.yaml     Nav2 map_server 용 지도 (Phase 2 에서 사용)
#   <이름>.posegraph / .data     slam_toolbox 포즈 그래프 (나중에 지도 이어서 그리기용)
set -euo pipefail

NAME="${1:-home}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MAP_DIR="$ROOT/ros2_ws/src/patrol_bringup/maps"
mkdir -p "$MAP_DIR"

if [ -e "$MAP_DIR/$NAME.yaml" ]; then
  BACKUP="$MAP_DIR/backup_$(date +%Y%m%d_%H%M%S)"
  mkdir -p "$BACKUP"
  mv "$MAP_DIR/$NAME".* "$BACKUP"/
  echo "기존 지도를 $BACKUP 으로 옮겼습니다."
fi

echo "[1/2] 점유 격자 지도 저장 → $MAP_DIR/$NAME.{pgm,yaml}"
ros2 run nav2_map_server map_saver_cli -f "$MAP_DIR/$NAME" \
  --ros-args -p save_map_timeout:=10000.0

echo "[2/2] slam_toolbox 포즈 그래프 저장 → $MAP_DIR/$NAME.posegraph"
ros2 service call /slam_toolbox/serialize_map slam_toolbox/srv/SerializePoseGraph \
  "{filename: '$MAP_DIR/$NAME'}"

echo
ls -lh "$MAP_DIR/$NAME".*
echo "완료. 지도 이미지 확인: $MAP_DIR/$NAME.pgm"
