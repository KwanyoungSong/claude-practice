"""cmd_vel_guard 노드: Nav2 출력을 /cmd_vel 로 중계하고, Yahboom 앱 조작을 감지하면 순찰을 일시정지.

    sub  <nav_topic>  (기본 /cmd_vel_nav2)   Nav2 velocity_smoother 출력 (navigation.launch.py cmd_vel_out)
    sub  <out_topic>  (기본 /cmd_vel)        외부(앱) 명령 감지용
    pub  <out_topic>                         드라이버로 가는 최종 명령
    pub  /cmd_vel_guard/status               std_msgs/String JSON (대시보드 표시)
    srv  /cmd_vel_guard/estop                std_srvs/SetBool (비상정지)
    call /patrol/pause, /patrol/resume
"""
import json
import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import String
from std_srvs.srv import SetBool, Trigger

from .guard_logic import PAUSE, PUBLISH, RESUME, CmdVelGuard, GuardSettings


def to_vel(m: Twist):
    return (m.linear.x, m.linear.y, m.linear.z, m.angular.x, m.angular.y, m.angular.z)


def to_twist(v) -> Twist:
    t = Twist()
    (t.linear.x, t.linear.y, t.linear.z, t.angular.x, t.angular.y, t.angular.z) = v
    return t


class GuardNode(Node):
    def __init__(self):
        super().__init__('cmd_vel_guard')
        p = lambda n, v: self.declare_parameter(n, v).value  # noqa: E731
        nav_topic = p('nav_topic', '/cmd_vel_nav2')
        out_topic = p('out_topic', '/cmd_vel')
        self.guard = CmdVelGuard(GuardSettings(
            resume_after_sec=p('resume_after_sec', 10.0),
            auto_resume=p('auto_resume', True),
            ignore_zero_foreign=p('ignore_zero_foreign', True),
            nav_timeout_sec=p('nav_timeout_sec', 0.5),
            echo_window_sec=p('echo_window_sec', 1.0),
        ))
        self.pub = self.create_publisher(Twist, out_topic, 10)
        self.create_subscription(Twist, nav_topic, lambda m: self._run(self.guard.on_nav(to_vel(m), self._t())), 10)
        self.create_subscription(Twist, out_topic, self._on_out, 10)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.status_pub = self.create_publisher(String, '/cmd_vel_guard/status', latched)
        self.create_service(SetBool, '/cmd_vel_guard/estop', self._srv_estop)
        self.pause_cli = self.create_client(Trigger, '/patrol/pause')
        self.resume_cli = self.create_client(Trigger, '/patrol/resume')
        self.create_timer(0.05, lambda: self._run(self.guard.tick(self._t())))
        self.create_timer(1.0, self._publish_status)
        self.get_logger().info(f'{nav_topic} → {out_topic} 중계 시작 (외부 명령 감지 시 순찰 일시정지)')

    def _t(self):
        return time.monotonic()

    def _on_out(self, msg):
        before = self.guard.override
        self._run(self.guard.on_cmd_vel(to_vel(msg), self._t()))
        if self.guard.override and not before:
            self.get_logger().warn('외부 cmd_vel 감지 (Yahboom 앱 조작) → Nav2 전달 중단, 순찰 일시정지')

    def _srv_estop(self, req, res):
        self._run(self.guard.set_estop(bool(req.data), self._t()))
        res.success = True
        res.message = '비상정지' if req.data else '비상정지 해제 (순찰은 대시보드에서 재개)'
        self.get_logger().warn(res.message)
        return res

    def _run(self, actions):
        for a in actions:
            if a[0] == PUBLISH:
                self.pub.publish(to_twist(a[1]))
            elif a[0] == PAUSE:
                self._call(self.pause_cli)
            elif a[0] == RESUME:
                self.get_logger().info('앱 조작 종료 → 순찰 재개')
                self._call(self.resume_cli)
        if actions:
            self._publish_status()

    def _call(self, cli):
        if cli.service_is_ready():
            cli.call_async(Trigger.Request())   # 결과는 기다리지 않음 (순찰이 IDLE 이면 실패해도 무방)
        else:
            self.get_logger().warn(f'{cli.srv_name} 없음 (patrol_manager 미실행)')

    def _publish_status(self):
        self.status_pub.publish(String(data=json.dumps(self.guard.status(self._t()))))


def main():
    rclpy.init()
    node = GuardNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.pub.publish(Twist())   # 종료 시 정지 명령
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
