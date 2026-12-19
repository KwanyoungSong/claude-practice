#!/usr/bin/env bash
# 전체 시스템 점검 — security_patrol.launch.py 실행 중에 별도 터미널에서 (ROS 환경 source 후)
#   bash scripts/health_check.sh [대시보드 포트]
PORT="${1:-8080}"
PASS=0; FAIL=0; WARN=0
ok()   { echo "  ✅ $*"; PASS=$((PASS+1)); }
bad()  { echo "  ❌ $*"; FAIL=$((FAIL+1)); }
warn() { echo "  ⚠️  $*"; WARN=$((WARN+1)); }

command -v ros2 >/dev/null || { echo "ros2 없음: ROS 환경을 source 하세요"; exit 1; }

echo "[1] 노드"
NODES=$(timeout 10 ros2 node list 2>/dev/null)
for n in patrol_manager cmd_vel_guard system_monitor security_dashboard bt_navigator amcl controller_server; do
  echo "$NODES" | grep -q "/$n\$" && ok "$n" || bad "$n 없음"
done
echo "$NODES" | grep -q "/security_vision\$" && ok "security_vision" || warn "security_vision 없음 (vision:=false 이면 정상)"

echo "[2] 센서 토픽 주기"
for t in /scan /odom; do
  HZ=$(timeout 6 ros2 topic hz "$t" --window 10 2>/dev/null | awk '/average rate/ {print $3; exit}')
  [ -n "$HZ" ] && ok "$t ${HZ}Hz" || bad "$t 수신 없음"
done

echo "[3] 상태 토픽"
for t in /patrol/status /system/status /cmd_vel_guard/status; do
  timeout 5 ros2 topic echo "$t" --once >/dev/null 2>&1 && ok "$t" || bad "$t 수신 없음"
done
STATUS=$(timeout 5 ros2 topic echo /system/status --once --field data 2>/dev/null | head -1)
echo "$STATUS" | grep -q '"warnings": \[\]' || { [ -n "$STATUS" ] && warn "시스템 경고: $STATUS"; }

echo "[4] cmd_vel 배선 (Nav2 → /cmd_vel_nav2 → guard → /cmd_vel)"
# -v 출력은 노드마다 "Node name: X" 다음에 "Endpoint type: PUBLISHER|SUBSCRIPTION" 이 온다
pubs_of() { timeout 5 ros2 topic info "$1" -v 2>/dev/null \
  | awk '/Node name:/ {n=$3} /Endpoint type: PUBLISHER/ {print n}' | sort -u | tr '\n' ' '; }
PUB_NAV=$(pubs_of /cmd_vel_nav2)
PUB_OUT=$(pubs_of /cmd_vel)
echo "$PUB_NAV" | grep -q velocity_smoother && ok "/cmd_vel_nav2 발행: $PUB_NAV" \
  || bad "/cmd_vel_nav2 에 velocity_smoother 없음 (발행자: ${PUB_NAV:-없음}) — 리맵 실패, docs/phase6_integration.md §3"
if echo "$PUB_OUT" | grep -q velocity_smoother; then
  bad "/cmd_vel 에 velocity_smoother 가 직접 발행 중 — 가드 우회됨"
elif echo "$PUB_OUT" | grep -q cmd_vel_guard; then
  ok "/cmd_vel 발행: $PUB_OUT (cmd_vel_guard + Yahboom 앱 쪽 노드)"
else
  bad "/cmd_vel 에 cmd_vel_guard 발행자 없음 (발행자: ${PUB_OUT:-없음})"
fi

echo "[5] 서비스"
SRVS=$(timeout 10 ros2 service list 2>/dev/null)
for s in /patrol/start /patrol/pause /patrol/resume /cmd_vel_guard/estop; do
  echo "$SRVS" | grep -q "^$s\$" && ok "$s" || bad "$s 없음"
done

echo "[6] 대시보드 http://localhost:$PORT"
CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://localhost:$PORT/api/state")
case "$CODE" in
  200) ok "응답 200 (로그인 없음)";;
  401) ok "응답 401 (비밀번호 설정됨)";;
  *)   bad "응답 ${CODE:-없음}";;
esac
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
[ -n "$IP" ] && echo "     iPad: http://$IP:$PORT"

echo
echo "결과: 통과 $PASS · 실패 $FAIL · 경고 $WARN"
[ "$FAIL" -eq 0 ]
