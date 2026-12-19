#!/usr/bin/env python3
"""Phase 2 완료 기준 테스트: 지정한 목표들을 차례로 이동해 도착 성공률을 기록한다.

navigation.launch.py 실행 + 초기 위치 설정이 끝난 상태에서 실행한다.

    python3 tools/nav_goal_test.py                                  # waypoints.yaml 사용, 10회
    python3 tools/nav_goal_test.py --trials 20 --initial 0 0 0      # 초기 위치도 지정
    python3 tools/nav_goal_test.py --goals my_goals.yaml

결과는 nav_test_<시각>.csv 로 저장된다.
"""
import argparse
import csv
import math
import time
from pathlib import Path

import rclpy
import yaml
from geometry_msgs.msg import PoseStamped
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult

DEFAULT_GOALS = (Path(__file__).resolve().parent.parent
                 / 'ros2_ws/src/patrol_bringup/config/waypoints.yaml')


def make_pose(nav, x, y, yaw):
    p = PoseStamped()
    p.header.frame_id = 'map'
    p.header.stamp = nav.get_clock().now().to_msg()
    p.pose.position.x = float(x)
    p.pose.position.y = float(y)
    p.pose.orientation.z = math.sin(yaw / 2.0)
    p.pose.orientation.w = math.cos(yaw / 2.0)
    return p


def load_goals(path):
    data = yaml.safe_load(Path(path).read_text())
    wps = data['patrol']['waypoints']
    if len(wps) < 2:
        raise SystemExit(f'{path} 에 웨이포인트를 2개 이상 넣어 주세요 (현재 {len(wps)}개).')
    return wps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--goals', default=str(DEFAULT_GOALS))
    ap.add_argument('--trials', type=int, default=10)
    ap.add_argument('--timeout', type=float, default=120.0, help='목표당 제한 시간(초)')
    ap.add_argument('--initial', type=float, nargs=3, metavar=('X', 'Y', 'YAW'),
                    help='초기 위치 설정 (생략 시 RViz/Foxglove 에서 직접 설정)')
    args = ap.parse_args()

    goals = load_goals(args.goals)
    rclpy.init()
    nav = BasicNavigator()
    if args.initial:
        nav.setInitialPose(make_pose(nav, *args.initial))
    nav.waitUntilNav2Active()

    rows, ok = [], 0
    for i in range(args.trials):
        g = goals[i % len(goals)]
        nav.goToPose(make_pose(nav, g['x'], g['y'], g.get('yaw', 0.0)))
        t0 = time.time()
        while not nav.isTaskComplete():
            if time.time() - t0 > args.timeout:
                nav.cancelTask()
                break
            time.sleep(0.2)
        result = nav.getResult()
        dt = time.time() - t0
        success = result == TaskResult.SUCCEEDED
        ok += success
        rows.append([i + 1, g.get('name', ''), g['x'], g['y'], result.name, f'{dt:.1f}'])
        print(f'[{i + 1}/{args.trials}] {g.get("name", "")}: {result.name} ({dt:.1f}s)')

    out = Path(f'nav_test_{time.strftime("%Y%m%d_%H%M")}.csv')
    with out.open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['trial', 'name', 'x', 'y', 'result', 'sec'])
        w.writerows(rows)
    rate = ok / args.trials * 100
    print(f'\n성공 {ok}/{args.trials} ({rate:.0f}%) — 기준 90% {"통과" if rate >= 90 else "미달"}')
    print(f'결과 저장: {out}')
    rclpy.shutdown()  # Nav2 자체는 계속 실행 상태로 둔다


if __name__ == '__main__':
    main()
