"""security_vision 노드: 카메라 → 사람 감지 → (사람 있을 때만) 얼굴 인식 → 투표 → 보안 이벤트.

토픽/서비스
    sub  <image_topic>                 sensor_msgs/Image 또는 CompressedImage(토픽명이 /compressed 로 끝날 때)
    sub  /amcl_pose                    이벤트에 로봇 위치 기록
    pub  /security/event               security_msgs/SecurityEvent → patrol_manager, 대시보드
    pub  /security/annotated/compressed sensor_msgs/CompressedImage (박스·이름 표시, 구독자 있을 때만)
    pub  /security/vision_status       std_msgs/String JSON (fps, 인원, DB 크기 등)
    srv  /security/reload_faces        std_srvs/Trigger  (얼굴 등록 후 DB 다시 읽기)
    srv  /security/set_enabled         std_srvs/SetBool  (인식 일시 중지/재개)
"""
import json
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy
from cv_bridge import CvBridge
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from security_msgs.msg import SecurityEvent
from sensor_msgs.msg import CompressedImage, Image
from std_msgs.msg import String
from std_srvs.srv import SetBool, Trigger

from .decision import DecisionFilter, FaceMatch, FilterSettings, Label, Thresholds, classify_frame
from .face_db import FaceDB
from .models import FaceEngine, PersonDetector

COLORS = {  # BGR
    Label.REGISTERED: (0, 200, 0),
    Label.UNKNOWN: (0, 0, 255),
    Label.NONE: (160, 160, 160),
}


class VisionNode(Node):
    def __init__(self):
        super().__init__('security_vision')
        p = lambda n, v: self.declare_parameter(n, v).value  # noqa: E731
        self.image_topic = p('image_topic', '/camera/color/image_raw')
        process_fps = p('process_fps', 5.0)
        self.face_db_dir = p('face_db_dir', '~/.patrol/faces_db')
        self.snapshot_dir = Path(p('snapshot_dir', '~/.patrol/snapshots')).expanduser()
        self.retention_days = p('snapshot_retention_days', 7.0)
        self.jpeg_quality = int(p('jpeg_quality', 70))
        self.enabled = p('enabled', True)
        self.th = Thresholds(
            match_threshold=p('match_threshold', 0.45),
            unknown_threshold=p('unknown_threshold', 0.30),
            min_face_px=int(p('min_face_px', 40)),
        )
        fs = FilterSettings(
            window=int(p('vote_window', 5)),
            min_votes=int(p('vote_min', 3)),
            no_face_min_votes=int(p('no_face_min_votes', 5)),
            max_age_sec=p('vote_max_age_sec', 3.0),
            registered_grace_sec=p('registered_grace_sec', 15.0),
        )
        fs.cooldown_sec = {
            Label.UNKNOWN: p('cooldown_unknown_sec', 20.0),
            Label.NO_FACE: p('cooldown_no_face_sec', 30.0),
            Label.REGISTERED: p('cooldown_registered_sec', 300.0),
        }
        self.filter = DecisionFilter(fs)

        self.get_logger().info('모델 로딩 중... (TensorRT 엔진 첫 로딩은 수십 초 걸릴 수 있음)')
        self.detector = PersonDetector(p('yolo_model', '~/.patrol/models/yolov8n.engine'),
                                       conf=p('person_conf', 0.5), imgsz=int(p('yolo_imgsz', 640)))
        self.faces = FaceEngine(p('face_model', 'buffalo_s'), det_size=int(p('face_det_size', 640)),
                                det_thresh=p('face_det_thresh', 0.5))
        self._load_db()

        self.bridge = CvBridge()
        self._msg = None
        self._pose = None
        self._compressed = self.image_topic.endswith('/compressed')
        self.create_subscription(CompressedImage if self._compressed else Image,
                                 self.image_topic, self._on_image, qos_profile_sensor_data)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', self._on_pose, latched)

        self.event_pub = self.create_publisher(SecurityEvent, '/security/event', 10)
        self.img_pub = self.create_publisher(CompressedImage, '/security/annotated/compressed',
                                             qos_profile_sensor_data)
        self.status_pub = self.create_publisher(String, '/security/vision_status', latched)
        self.create_service(Trigger, '/security/reload_faces', self._srv_reload)
        self.create_service(SetBool, '/security/set_enabled', self._srv_enable)

        self._fps = 0.0
        self._latency_ms = 0.0
        self._last_frame_t = None
        self._last_obs = None
        self.create_timer(1.0 / process_fps, self._process)
        self.create_timer(1.0, self._publish_status)
        self.create_timer(3600.0, self._cleanup_snapshots)
        self._cleanup_snapshots()
        self.get_logger().info(f'준비 완료: {self.image_topic} @ {process_fps} fps')

    # ------------------------------------------------------------------ 입력
    def _on_image(self, msg):
        self._msg = msg   # 최신 프레임만 유지 (처리 주기는 타이머가 결정)

    def _on_pose(self, msg):
        self._pose = PoseStamped(header=msg.header, pose=msg.pose.pose)

    def _load_db(self):
        self.db = FaceDB.load(self.face_db_dir)
        if len(self.db) == 0:
            self.get_logger().warn(f'얼굴 DB 비어 있음 ({self.face_db_dir}) — 모든 얼굴이 미등록자로 판정됩니다. '
                                   'tools/enroll_faces.py 로 등록하세요')
        else:
            self.get_logger().info(f'등록 사용자: {self.db.counts()}')

    def _srv_reload(self, _req, res):
        self._load_db()
        res.success, res.message = True, f'{len(self.db)}명 로드: {list(self.db.counts())}'
        return res

    def _srv_enable(self, req, res):
        self.enabled = bool(req.data)
        res.success, res.message = True, '인식 켜짐' if self.enabled else '인식 꺼짐'
        self.get_logger().info(res.message)
        return res

    # ------------------------------------------------------------------ 처리
    def _decode(self, msg):
        if self._compressed:
            return cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        return self.bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')

    def _process(self):
        if not self.enabled or self._msg is None:
            return
        msg, self._msg = self._msg, None
        t0 = time.monotonic()
        frame = self._decode(msg)
        if frame is None:
            return

        persons = self.detector(frame)
        matches = []
        if persons:   # 사람이 있을 때만 얼굴 인식 (연산 절약)
            for f in self.faces(frame):
                name, sim = self.db.match(f.embedding)
                matches.append(FaceMatch(f.bbox, name, sim))
        obs = classify_frame([b for b, _ in persons], matches, self.th)
        decision = self.filter.update(obs, t0)
        self._last_obs = obs

        want_image = self.img_pub.get_subscription_count() > 0
        annotated = self._annotate(frame, persons, matches, obs) if (want_image or decision) else None
        if want_image:
            self.img_pub.publish(self._to_compressed(annotated, msg.header))
        if decision is not None:
            self._publish_event(decision, annotated)

        dt = time.monotonic() - t0
        self._latency_ms = 0.8 * self._latency_ms + 0.2 * dt * 1000
        if self._last_frame_t is not None:
            inst = 1.0 / max(t0 - self._last_frame_t, 1e-3)
            self._fps = 0.8 * self._fps + 0.2 * inst
        self._last_frame_t = t0

    def _publish_event(self, d, annotated):
        ev = SecurityEvent()
        ev.stamp = self.get_clock().now().to_msg()
        ev.type = int(d.label)
        ev.person_name = d.name
        ev.confidence = float(d.score)
        if self._pose is not None:
            ev.robot_pose = self._pose
        if d.label != Label.REGISTERED:   # 등록자는 스냅샷 저장 안 함 (개인정보 최소화)
            ev.snapshot_path = self._save_snapshot(annotated, d.label)
        self.event_pub.publish(ev)
        log = self.get_logger().warn if d.label == Label.UNKNOWN else self.get_logger().info
        log(f'이벤트 {d.label.name} {d.name} score={d.score:.2f} {ev.snapshot_path}')

    # ------------------------------------------------------------------ 이미지
    def _annotate(self, frame, persons, matches, obs):
        img = frame.copy()
        for (x1, y1, x2, y2), conf in persons:
            cv2.rectangle(img, (int(x1), int(y1)), (int(x2), int(y2)), (0, 200, 255), 2)
        for m, lab in zip(matches, obs.face_labels):
            x1, y1, x2, y2 = (int(v) for v in m.bbox)
            color = COLORS.get(lab, COLORS[Label.NONE])
            cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
            text = {Label.REGISTERED: f'{m.name} {m.similarity:.2f}',
                    Label.UNKNOWN: f'UNKNOWN {m.similarity:.2f}'}.get(lab, f'? {m.similarity:.2f}')
            cv2.putText(img, text, (x1, max(15, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
        cv2.putText(img, f'{obs.label.name}  {self._fps:.1f}fps', (8, 22),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        return img

    def _to_compressed(self, img, header):
        ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality])
        return CompressedImage(header=header, format='jpeg', data=buf.tobytes())

    def _save_snapshot(self, img, label):
        day = time.strftime('%Y%m%d')
        d = self.snapshot_dir / day
        d.mkdir(parents=True, exist_ok=True)
        f = d / f'{time.strftime("%H%M%S")}_{label.name.lower()}.jpg'
        cv2.imwrite(str(f), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return str(f)

    def _cleanup_snapshots(self):
        if self.retention_days <= 0 or not self.snapshot_dir.is_dir():
            return
        cutoff = time.time() - self.retention_days * 86400
        removed = 0
        for f in self.snapshot_dir.rglob('*.jpg'):
            if f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
        for d in self.snapshot_dir.iterdir():
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        if removed:
            self.get_logger().info(f'오래된 스냅샷 {removed}개 삭제 ({self.retention_days}일 경과)')

    def _publish_status(self):
        o = self._last_obs
        st = {
            'enabled': self.enabled,
            'fps': round(self._fps, 1),
            'latency_ms': round(self._latency_ms),
            'last_label': o.label.name if o else None,
            'faces_in_view': len(o.face_labels) if o else 0,
            'registered_users': list(self.db.counts()),
            'image_topic': self.image_topic,
        }
        self.status_pub.publish(String(data=json.dumps(st, ensure_ascii=False)))


def main():
    rclpy.init()
    node = VisionNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
