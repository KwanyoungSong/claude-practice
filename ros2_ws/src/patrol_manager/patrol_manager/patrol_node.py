"""patrol_manager 노드: PatrolStateMachine 을 Nav2 NavigateToPose 액션에 연결한다.

토픽/서비스
    sub  /security/event   security_msgs/SecurityEvent   (Phase 4 face_recognizer 가 발행)
    sub  <battery_topic>   std_msgs/Float32              (Yahboom 드라이버 전압, 기본 /voltage)
    pub  /patrol/status    std_msgs/String (JSON, transient_local) → Phase 5 대시보드
    srv  /patrol/start, /patrol/stop, /patrol/return_home   std_srvs/Trigger
    srv  /patrol/pause, /patrol/resume                      std_srvs/Trigger (cmd_vel_guard 가 앱 조작 시 호출)
    act  navigate_to_pose  nav2_msgs/NavigateToPose (client)
"""
import json
import time

import rclpy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import Float32, String
from std_srvs.srv import Trigger

from .state_machine import Cancel, Navigate, PatrolStateMachine, Settings
from .waypoints import load_config, yaw_to_quaternion

try:
    from security_msgs.msg import SecurityEvent
except ImportError:  # Phase 4 전이라도 순찰은 동작하도록
    SecurityEvent = None


class PatrolNode(Node):
    def __init__(self):
        super().__init__('patrol_manager')
        p = self.declare_parameter
        waypoints_file = p('waypoints_file', '').value
        battery_topic = p('battery_topic', '/voltage').value
        event_topic = p('event_topic', '/security/event').value
        tick_hz = p('tick_hz', 5.0).value
        autostart = p('autostart', False).value
        settings = Settings(
            low_voltage=p('low_voltage', 10.5).value,
            low_battery_hold_sec=p('low_battery_hold_sec', 15.0).value,
            unknown_hold_sec=p('unknown_hold_sec', 30.0).value,
            no_face_hold_sec=p('no_face_hold_sec', 10.0).value,
        )
        if not waypoints_file:
            raise RuntimeError('waypoints_file 파라미터가 필요합니다')
        self.cfg = load_config(waypoints_file)
        self.sm = PatrolStateMachine(self.cfg, settings)
        self.get_logger().info(
            f'웨이포인트 {len(self.cfg.waypoints)}개 로드: '
            + ', '.join(w.name for w in self.cfg.waypoints) + f' (home={self.cfg.home.name})')

        self.nav = ActionClient(self, NavigateToPose, 'navigate_to_pose')
        self._goal_handle = None
        self._goal_seq = 0          # 취소된 이전 목표의 결과를 무시하기 위한 번호

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.status_pub = self.create_publisher(String, '/patrol/status', latched)
        self._last_status = None

        self.create_service(Trigger, '/patrol/start', self._srv_start)
        self.create_service(Trigger, '/patrol/stop', self._srv(lambda: self.sm.stop()))
        self.create_service(Trigger, '/patrol/return_home', self._srv(lambda: self.sm.return_home()))
        self.create_service(Trigger, '/patrol/pause', self._srv(lambda: self.sm.pause()))
        self.create_service(Trigger, '/patrol/resume', self._srv(lambda: self.sm.resume()))

        if battery_topic:
            self.create_subscription(Float32, battery_topic, self._on_battery, 10)
        if SecurityEvent is not None and event_topic:
            self.create_subscription(SecurityEvent, event_topic, self._on_event, 10)
        else:
            self.get_logger().warn('security_msgs 없음 — 보안 이벤트 없이 순찰만 동작')

        self.create_timer(1.0 / tick_hz, self._tick)
        self.create_timer(1.0, lambda: self._publish_status(force=True))
        self._autostart = autostart

    # ------------------------------------------------------------------ 콜백
    def _now(self):
        return time.monotonic()

    def _tick(self):
        if self._autostart and self.nav.server_is_ready():
            self._autostart = False
            ok, msg = self.sm.start(self._now())
            self.get_logger().info(f'autostart: {msg}')
        self.sm.tick(self._now())
        self._execute()

    def _srv_start(self, _req, res):
        if not self.nav.server_is_ready():
            res.success, res.message = False, 'Nav2(navigate_to_pose) 가 아직 준비되지 않았습니다'
            return res
        res.success, res.message = self.sm.start(self._now())
        self._execute()
        return res

    def _srv(self, fn):
        def handler(_req, res):
            res.success, res.message = fn()
            self._execute()
            return res
        return handler

    def _on_battery(self, msg):
        self.sm.on_battery(float(msg.data), self._now())

    def _on_event(self, msg):
        before = self.sm.state
        self.sm.on_event(msg.type, self._now(), msg.person_name)
        if self.sm.state != before:
            self.get_logger().warn(f'보안 이벤트 type={msg.type} → {self.sm.state.value}')
        self._execute()

    # ------------------------------------------------------------------ 명령 실행
    def _execute(self):
        for cmd in self.sm.pop_commands():
            if isinstance(cmd, Cancel):
                self._cancel()
            elif isinstance(cmd, Navigate):
                self._navigate(cmd.target)
        self._publish_status()

    def _cancel(self):
        self._goal_seq += 1
        if self._goal_handle is not None:
            self._goal_handle.cancel_goal_async()
            self._goal_handle = None

    def _navigate(self, wp):
        self._cancel()
        seq = self._goal_seq
        if not self.nav.server_is_ready():
            self.get_logger().error('navigate_to_pose 서버 없음 — 순찰을 정지합니다')
            self.sm.stop('nav2_unavailable')
            self.sm.pop_commands()  # stop 이 낸 Cancel 은 이미 처리됨
            return

        goal = NavigateToPose.Goal()
        pose = PoseStamped()
        pose.header.frame_id = 'map'
        pose.header.stamp = self.get_clock().now().to_msg()
        pose.pose.position.x, pose.pose.position.y = wp.x, wp.y
        q = yaw_to_quaternion(wp.yaw)
        (pose.pose.orientation.x, pose.pose.orientation.y,
         pose.pose.orientation.z, pose.pose.orientation.w) = q
        goal.pose = pose
        self.get_logger().info(f'→ {wp.name} ({wp.x:.2f}, {wp.y:.2f}, yaw {wp.yaw:.2f})')
        self.nav.send_goal_async(goal).add_done_callback(lambda f: self._on_goal_response(f, seq))

    def _on_goal_response(self, future, seq):
        handle = future.result()
        if seq != self._goal_seq:          # 이미 취소·교체된 목표
            if handle.accepted:
                handle.cancel_goal_async()
            return
        if not handle.accepted:
            self.get_logger().warn('Nav2 가 목표를 거부했습니다')
            self.sm.on_nav_result(False, self._now())
            return self._execute()
        self._goal_handle = handle
        handle.get_result_async().add_done_callback(lambda f: self._on_result(f, seq))

    def _on_result(self, future, seq):
        if seq != self._goal_seq:
            return
        self._goal_handle = None
        status = future.result().status
        ok = status == GoalStatus.STATUS_SUCCEEDED
        if not ok:
            self.get_logger().warn(f'주행 실패 (status={status})')
        self.sm.on_nav_result(ok, self._now())
        self._execute()

    def _publish_status(self, force=False):
        st = self.sm.status()
        if force or st != self._last_status:
            if st != self._last_status:
                self.get_logger().info(f'[{st["state"]}] {st["reason"]}')
            self._last_status = st
            self.status_pub.publish(String(data=json.dumps(st, ensure_ascii=False)))


def main():
    rclpy.init()
    node = PatrolNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node._cancel()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
