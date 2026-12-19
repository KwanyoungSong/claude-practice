"""ROS 2 ↔ 대시보드 허브 연결 노드.

구독: /patrol/status, /security/vision_status, /security/event, /security/annotated/compressed,
      /map, /plan, /system/status, /cmd_vel_guard/status, TF(map→base_frame, 실패 시 /amcl_pose)
서비스 호출: /patrol/start|stop|return_home|pause|resume, /security/set_enabled, /security/reload_faces,
            /cmd_vel_guard/estop
"""
import json
import math
import threading
import time
from pathlib import Path

import yaml
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import OccupancyGrid, Path as NavPath
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String
from std_srvs.srv import SetBool, Trigger
from tf2_ros import Buffer, TransformListener

from .app import snapshot_url
from .mapimg import encode_png, map_meta, occupancy_to_image

try:
    from security_msgs.msg import SecurityEvent
except ImportError:
    SecurityEvent = None


def _yaw(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class RosBridge(Node):
    """store 는 파라미터(db_path)를 읽은 뒤 main 에서 넣는다 (spin 시작 전)."""

    def __init__(self, hub, store=None):
        super().__init__('security_dashboard')
        self.hub, self.store = hub, store
        p = lambda n, v: self.declare_parameter(n, v).value  # noqa: E731
        self.snapshot_dir = p('snapshot_dir', '~/.patrol/snapshots')
        self.base_frame = p('base_frame', 'base_footprint')
        self.pose_hz = p('pose_hz', 5.0)
        waypoints_file = p('waypoints_file', '')
        self.params = {n: p(n, v) for n, v in {
            'host': '0.0.0.0', 'port': 8080, 'password': '', 'db_path': '~/.patrol/dashboard.sqlite',
            'face_db_dir': '~/.patrol/faces_db', 'incident_window_sec': 120.0,
            'event_retention_days': 30.0, 'max_stream_fps': 10.0,
        }.items()}

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        map_qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(String, '/patrol/status', self._json_cb('patrol'), latched)
        self.create_subscription(String, '/security/vision_status', self._json_cb('vision'), latched)
        self.create_subscription(String, '/system/status', self._json_cb('system'), latched)
        self.create_subscription(String, '/cmd_vel_guard/status', self._json_cb('guard'), latched)
        self.create_subscription(CompressedImage, '/security/annotated/compressed',
                                 lambda m: hub.set_frame(bytes(m.data)), qos_profile_sensor_data)
        self.create_subscription(OccupancyGrid, '/map', self._on_map, map_qos)
        self.create_subscription(NavPath, '/plan', self._on_path, 10)
        self.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', self._on_amcl, latched)
        if SecurityEvent is not None:
            self.create_subscription(SecurityEvent, '/security/event', self._on_event, 10)
        else:
            self.get_logger().warn('security_msgs 없음 — 보안 이벤트를 받을 수 없습니다')

        self.clients = {
            'start': self.create_client(Trigger, '/patrol/start'),
            'stop': self.create_client(Trigger, '/patrol/stop'),
            'return_home': self.create_client(Trigger, '/patrol/return_home'),
            'pause': self.create_client(Trigger, '/patrol/pause'),
            'resume': self.create_client(Trigger, '/patrol/resume'),
            'estop': self.create_client(SetBool, '/cmd_vel_guard/estop'),
            'reload': self.create_client(Trigger, '/security/reload_faces'),
            'set_enabled': self.create_client(SetBool, '/security/set_enabled'),
        }

        self.tf = Buffer()
        self.tf_listener = TransformListener(self.tf, self)
        self._tf_ok = False
        self._map_version = 0
        self.create_timer(1.0 / self.pose_hz, self._update_pose)
        self.create_timer(3600.0, self._cleanup)

        if waypoints_file:
            self._load_waypoints(waypoints_file)

    # ------------------------------------------------------------------ 구독 콜백
    def _json_cb(self, kind):
        def cb(msg):
            try:
                self.hub.publish(kind, json.loads(msg.data))
            except json.JSONDecodeError:
                self.get_logger().warn(f'{kind} JSON 해석 실패')
        return cb

    def _on_map(self, msg):
        info = msg.info
        img = occupancy_to_image(msg.data, info.width, info.height)
        self._map_version += 1
        self.hub.set_map(encode_png(img), map_meta(
            info.width, info.height, info.resolution,
            info.origin.position.x, info.origin.position.y, self._map_version))
        self.get_logger().info(f'지도 수신 {info.width}x{info.height} @ {info.resolution}m')

    def _on_path(self, msg):
        pts = [[round(ps.pose.position.x, 2), round(ps.pose.position.y, 2)] for ps in msg.poses]
        step = max(1, len(pts) // 200)   # 전송량 제한
        self.hub.publish('path', pts[::step] + (pts[-1:] if pts and step > 1 else []))

    def _on_amcl(self, msg):
        if not self._tf_ok:   # TF 를 못 쓸 때만 사용
            p = msg.pose.pose
            self.hub.publish('pose', {'x': p.position.x, 'y': p.position.y, 'yaw': _yaw(p.orientation)})

    def _update_pose(self):
        try:
            t = self.tf.lookup_transform('map', self.base_frame, Time())
        except Exception:   # noqa: BLE001  (TF 아직 없음)
            self._tf_ok = False
            return
        self._tf_ok = True
        tr = t.transform
        self.hub.publish('pose', {'x': round(tr.translation.x, 3), 'y': round(tr.translation.y, 3),
                                  'yaw': round(_yaw(tr.rotation), 3)})

    def _on_event(self, msg):
        ts = msg.stamp.sec + msg.stamp.nanosec * 1e-9 or time.time()
        has_pose = bool(msg.robot_pose.header.frame_id)
        x = msg.robot_pose.pose.position.x if has_pose else None
        y = msg.robot_pose.pose.position.y if has_pose else None
        snap = snapshot_url(msg.snapshot_path, self.snapshot_dir)
        event, incident, is_new = self.store.add_event(
            int(msg.type), ts=ts, name=msg.person_name, confidence=float(msg.confidence),
            x=x, y=y, snapshot=snap)
        self.hub.publish('event', event, keep=False)
        if incident is not None:
            self.hub.publish('incident', {**incident, 'new': is_new}, keep=False)

    def _load_waypoints(self, path):
        try:
            data = yaml.safe_load(Path(path).expanduser().read_text())
            wps = [{'name': str(w.get('name', f'wp{i}')), 'x': float(w['x']), 'y': float(w['y']),
                    'yaw': float(w.get('yaw', 0.0))}
                   for i, w in enumerate(data['patrol']['waypoints'])]
            self.hub.publish('waypoints', wps)
        except Exception as e:   # noqa: BLE001
            self.get_logger().warn(f'웨이포인트 로드 실패 ({path}): {e}')

    def _cleanup(self):
        n = self.store.cleanup(self.params['event_retention_days'])
        if n:
            self.get_logger().info(f'오래된 이벤트 {n}건 삭제')

    # ------------------------------------------------------------------ 서비스 호출 (웹 스레드에서 호출)
    def _call(self, name, req, timeout=5.0):
        client = self.clients[name]
        if not client.service_is_ready():
            return False, f'{client.srv_name} 서비스 없음 (노드가 실행 중인지 확인)'
        done = threading.Event()
        fut = client.call_async(req)
        fut.add_done_callback(lambda _f: done.set())
        if not done.wait(timeout):
            return False, f'{client.srv_name} 응답 시간 초과'
        res = fut.result()
        return bool(res.success), res.message

    def patrol(self, action):
        return self._call(action, Trigger.Request())

    def estop(self, on):
        return self._call('estop', SetBool.Request(data=bool(on)))

    def vision(self, action):
        if action == 'reload':
            return self._call('reload', Trigger.Request())
        return self._call('set_enabled', SetBool.Request(data=(action == 'enable')))
