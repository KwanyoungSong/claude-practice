#!/usr/bin/env python3
"""순찰 지점 좌표 수집: 로봇을 원하는 위치·방향에 세우고 Enter → waypoints.yaml 형식으로 출력.

navigation.launch.py 실행 + 위치 추정(AMCL)이 맞춰진 상태에서 실행한다.
로봇은 Yahboom 앱으로 옮긴다.

    python3 tools/record_waypoint.py
    python3 tools/record_waypoint.py --append   # waypoints.yaml 에 바로 추가

종료: q 입력 또는 Ctrl+C
"""
import argparse
import math
import threading
from pathlib import Path

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile

WAYPOINTS = (Path(__file__).resolve().parent.parent
             / 'ros2_ws/src/patrol_bringup/config/waypoints.yaml')


class PoseListener(Node):
    def __init__(self):
        super().__init__('record_waypoint')
        self.pose = None
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', self._cb, qos)

    def _cb(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        self.pose = (p.x, p.y, yaw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--append', action='store_true', help=f'{WAYPOINTS.name} 끝에 추가')
    args = ap.parse_args()

    rclpy.init()
    node = PoseListener()
    threading.Thread(target=rclpy.spin, args=(node,), daemon=True).start()

    lines = []
    print('로봇을 지점에 세운 뒤 지점 이름을 입력하고 Enter (q = 종료)')
    try:
        while True:
            name = input('이름> ').strip()
            if name == 'q':
                break
            if node.pose is None:
                print('  /amcl_pose 를 아직 받지 못했습니다. 초기 위치 설정을 확인하세요.')
                continue
            x, y, yaw = node.pose
            name = name or f'wp{len(lines) + 1}'
            line = f'    - {{name: {name}, x: {x:.2f}, y: {y:.2f}, yaw: {yaw:.2f}}}'
            lines.append(line)
            print(line)
    except (KeyboardInterrupt, EOFError):
        print()

    if lines:
        print('\n# waypoints.yaml 의 waypoints: 아래에 붙여넣기\n' + '\n'.join(lines))
        if args.append:
            with WAYPOINTS.open('a') as f:
                f.write('\n'.join(lines) + '\n')
            print(f'\n{WAYPOINTS} 에 {len(lines)}개 추가했습니다. 파일을 열어 확인하세요.')
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
    main()
