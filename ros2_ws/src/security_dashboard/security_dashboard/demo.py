"""데모 모드: ROS 없이 가짜 로봇·지도·영상·이벤트로 대시보드를 띄운다 (Mac 에서 화면 확인용).

    cd ros2_ws/src/security_dashboard
    python3 -m security_dashboard.demo                 # http://<Mac IP>:8080
    python3 -m security_dashboard.demo --password 1234 --event-interval 20

필요: starlette, uvicorn, numpy (+ 영상·스냅샷은 Pillow, 없으면 영상 없이 동작)
"""
import argparse
import io
import math
import random
import socket
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from .app import Settings, create_app, snapshot_url
from .auth import Auth
from .hub import Hub
from .mapimg import encode_png, map_meta
from .store import EventStore

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None

RES, W, H, ORIGIN = 0.05, 180, 130, (-1.0, -1.0)   # 9m x 6.5m
WAYPOINTS = [
    {'name': 'start', 'x': 0.5, 'y': 0.5, 'yaw': 0.0},
    {'name': 'living', 'x': 5.5, 'y': 0.8, 'yaw': 1.57},
    {'name': 'window', 'x': 6.5, 'y': 4.2, 'yaw': 3.14},
    {'name': 'door', 'x': 1.2, 'y': 4.0, 'yaw': -1.57},
]


def make_map() -> np.ndarray:
    img = np.full((H, W), 205, np.uint8)               # 미탐색
    def box(x0, y0, x1, y1, v):                         # 월드 좌표(m) 사각형
        c0, c1 = int((x0 - ORIGIN[0]) / RES), int((x1 - ORIGIN[0]) / RES)
        r0, r1 = H - int((y1 - ORIGIN[1]) / RES), H - int((y0 - ORIGIN[1]) / RES)
        img[max(r0, 0):r1, max(c0, 0):c1] = v
    box(-0.6, -0.6, 7.6, 5.1, 0)       # 외벽
    box(-0.5, -0.5, 7.5, 5.0, 254)     # 실내
    box(3.0, 2.0, 3.1, 5.0, 0)         # 칸막이 벽
    box(3.0, 2.0, 3.1, 2.9, 254)       # 문
    box(4.2, 2.4, 5.4, 3.2, 0)         # 소파
    box(0.0, 1.8, 1.0, 2.6, 0)         # 테이블
    return img


class DemoRobot:
    """간단한 순찰 시뮬레이터 (patrol_manager 의 상태 JSON 과 같은 모양을 발행)."""

    def __init__(self, hub, store, snapshot_dir, event_interval, first_event='unknown'):
        self.hub, self.store, self.snapshot_dir = hub, store, Path(snapshot_dir)
        self.event_interval = event_interval
        self.first_event = {'unknown': 1, 'no_face': 2, 'registered': 0}.get(first_event)
        self.x, self.y, self.yaw = 0.5, 0.5, 0.0
        self.state, self.reason, self.index, self.round = 'IDLE', 'ready', 0, 0
        self.until = 0.0
        self.vision_enabled = True
        self.voltage = 12.4
        self.next_event = time.time() + 8
        self.follow_up = None
        self.person = None          # 화면에 그릴 가짜 사람 (label, 만료 시각)
        self.last_event = None
        self.estop_on = False
        self.app_until = 0.0        # 가짜 '앱 조작' 종료 시각
        self.app_demo = 0.0         # --app-demo: 이 시각에 가짜 앱 조작 시작
        self.paused_from = None
        self.lock = threading.Lock()

    # ---------------------------------------------------------------- bridge 인터페이스
    def patrol(self, action):
        with self.lock:
            if action == 'start':
                if self.state != 'IDLE':
                    return False, f'이미 동작 중 ({self.state})'
                self.index, self.round = 0, self.round + 1
                if self.round == 1:
                    self.next_event = time.time() + 8   # 첫 순찰 8초 후 첫 가짜 이벤트
                self._set('NAVIGATING', 'patrol_started')
                return True, f'순찰 시작 (round {self.round})'
            if action == 'stop':
                if self.state == 'IDLE':
                    return False, '이미 정지 상태'
                self._set('IDLE', 'stopped')
                return True, '순찰 정지'
            if action == 'pause':
                if self.state in ('IDLE', 'PAUSED'):
                    return False, f'일시정지할 수 없는 상태 ({self.state})'
                self.paused_from = self.state
                self._set('PAUSED', 'paused')
                return True, '순찰 일시정지'
            if action == 'resume':
                if self.state != 'PAUSED':
                    return False, '일시정지 상태가 아님'
                self._set('RETURNING' if self.paused_from == 'RETURNING' else 'NAVIGATING',
                          f'resume:{WAYPOINTS[self.index]["name"]}')
                return True, '순찰 재개'
            self._set('RETURNING', 'return_home')
            return True, 'start 으로 복귀'

    def estop(self, on):
        self.estop_on = bool(on)
        if on:
            self.patrol('pause')
        return True, '비상정지' if on else '비상정지 해제 (순찰은 재개 버튼으로)'

    def simulate_app(self, seconds=15):
        """가짜 Yahboom 앱 조작: guard 가 감지 → 일시정지 → 조작 끝나고 10초 뒤 재개."""
        self.app_until = time.time() + seconds
        self.patrol('pause')

    def guard_status(self):
        now = time.time()
        override = now < self.app_until + 10
        return {'forwarding': not (override or self.estop_on), 'override': override,
                'estop': self.estop_on, 'foreign_count': 0, 'last_foreign_age': None, 'nav_age': 0.0}

    def vision(self, action):
        if action == 'reload':
            return True, '1명 로드: [\'song\'] (데모)'
        self.vision_enabled = action == 'enable'
        return True, '인식 켜짐' if self.vision_enabled else '인식 꺼짐'

    # ---------------------------------------------------------------- 시뮬레이션
    def _set(self, state, reason):
        self.state, self.reason = state, reason

    def _target(self):
        return WAYPOINTS[0] if self.state == 'RETURNING' else WAYPOINTS[self.index]

    def step(self, dt):
        now = time.time()
        with self.lock:
            if self.state in ('NAVIGATING', 'RETURNING'):
                t = self._target()
                dx, dy = t['x'] - self.x, t['y'] - self.y
                d = math.hypot(dx, dy)
                if d < 0.05:
                    if self.state == 'RETURNING':
                        self._set('IDLE', 'return_home')
                    else:
                        self._set('DWELLING', f'arrived:{t["name"]}')
                        self.until = now + 3
                else:
                    want = math.atan2(dy, dx)
                    err = math.atan2(math.sin(want - self.yaw), math.cos(want - self.yaw))
                    self.yaw += max(-1.5 * dt, min(1.5 * dt, err))
                    v = 0.35 * max(0.2, math.cos(err))
                    self.x += v * dt * math.cos(self.yaw)
                    self.y += v * dt * math.sin(self.yaw)
                self.hub.publish('path', [[round(self.x, 2), round(self.y, 2)], [t['x'], t['y']]])
            elif self.state == 'DWELLING' and now >= self.until:
                self.index = (self.index + 1) % len(WAYPOINTS)
                if self.index == 0:
                    self.round += 1
                self._set('NAVIGATING', f'next:{WAYPOINTS[self.index]["name"]}')
            elif self.state == 'INVESTIGATING' and now >= self.until:
                self._set('NAVIGATING', f'resume:{WAYPOINTS[self.index]["name"]}')
            elif (self.state == 'PAUSED' and self.app_until and now >= self.app_until + 10
                  and not self.estop_on):
                self.app_until = 0.0
                self._set('NAVIGATING', f'resume:{WAYPOINTS[self.index]["name"]}')
            self.voltage = max(10.8, self.voltage - 0.00002)

        if self.state not in ('IDLE', 'PAUSED') and self.vision_enabled:
            if self.follow_up and now >= self.follow_up:
                self.follow_up = None
                self._event(1)
            elif now >= self.next_event:
                self.next_event = now + self.event_interval * random.uniform(0.7, 1.3)
                kind = self.first_event
                self.first_event = None                  # 첫 이벤트만 지정, 이후는 무작위
                if kind is None:
                    kind = random.choices([1, 2, 0], weights=[0.55, 0.25, 0.2])[0]
                self._event(kind)
                if kind == 1:
                    self.follow_up = now + 12          # 같은 사람이 계속 보임 → 같은 사건으로 묶임

        self.hub.publish('pose', {'x': round(self.x, 3), 'y': round(self.y, 3), 'yaw': round(self.yaw, 3)})

    def _event(self, kind):
        label = {0: 'REGISTERED', 1: 'UNKNOWN', 2: 'NO_FACE'}[kind]
        name = 'song' if kind == 0 else ''
        self.person = (label, time.time() + 4)
        snap = None
        if kind != 0 and Image is not None:
            day = self.snapshot_dir / time.strftime('%Y%m%d')
            day.mkdir(parents=True, exist_ok=True)
            f = day / f'{time.strftime("%H%M%S")}_{label.lower()}.jpg'
            f.write_bytes(self.render_frame())
            snap = snapshot_url(str(f), str(self.snapshot_dir))
        with self.lock:
            if kind in (1, 2) and self.state in ('NAVIGATING', 'DWELLING', 'INVESTIGATING'):
                self.until = time.time() + (30 if kind == 1 else 10)
                self._set('INVESTIGATING', f'investigating:{label}')
            self.last_event = f'{label}:{name}' if name else label
        event, incident, is_new = self.store.add_event(
            kind, name=name, confidence=0.72 if kind == 0 else 0.12, x=self.x, y=self.y, snapshot=snap)
        self.hub.publish('event', event, keep=False)
        if incident:
            self.hub.publish('incident', {**incident, 'new': is_new}, keep=False)

    def status(self):
        with self.lock:
            return {'state': self.state, 'reason': self.reason, 'round': self.round,
                    'index': self.index, 'waypoint': WAYPOINTS[self.index]['name'],
                    'total_waypoints': len(WAYPOINTS), 'retries': 0,
                    'voltage': round(self.voltage, 2), 'battery_low': False,
                    'last_event': self.last_event}

    def render_frame(self) -> bytes:
        img = Image.new('RGB', (640, 480), (28, 32, 40))
        d = ImageDraw.Draw(img)
        t = time.time()
        for i in range(0, 640, 40):                     # 바닥 격자 (움직임 표현)
            off = int((t * 30) % 40)
            d.line([(i + off, 300), (i * 2 - 320 + off, 480)], fill=(50, 56, 66))
        d.rectangle([0, 0, 640, 300], fill=(44, 50, 62))
        d.rectangle([420, 60, 560, 260], outline=(90, 100, 120), width=3)   # 창문
        if self.person and t < self.person[1]:
            label = self.person[0]
            cx = 260 + int(60 * math.sin(t))
            d.rectangle([cx, 120, cx + 120, 440], outline=(255, 200, 0), width=3)
            color = {'UNKNOWN': (255, 40, 40), 'REGISTERED': (40, 200, 40)}.get(label, (160, 160, 160))
            d.ellipse([cx + 30, 140, cx + 90, 210], fill=(200, 170, 150))
            if label != 'NO_FACE':
                d.rectangle([cx + 25, 135, cx + 95, 215], outline=color, width=3)
                d.text((cx + 25, 118), 'song 0.72' if label == 'REGISTERED' else 'UNKNOWN 0.12', fill=color)
        d.text((10, 10), f'DEMO  {time.strftime("%H:%M:%S")}  {self.state}', fill=(255, 255, 255))
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=70)
        return buf.getvalue()


def run_sim(robot, hub, stop):
    last_status, t_prev, t_frame, t_slow = None, time.time(), 0.0, 0.0
    while not stop.is_set():
        now = time.time()
        robot.step(now - t_prev)
        t_prev = now
        st = robot.status()
        if st != last_status or now - t_slow > 1:
            hub.publish('patrol', st)
            last_status = st
        if Image is not None and robot.vision_enabled and now - t_frame >= 0.2:
            hub.set_frame(robot.render_frame())
            t_frame = now
        if robot.app_demo and now >= robot.app_demo:
            robot.app_demo = 0
            robot.simulate_app()
        if now - t_slow > 1:
            t_slow = now
            hub.publish('guard', robot.guard_status())
            load = 35 + 15 * math.sin(now / 20)
            hub.publish('system', {'cpu_pct': round(load, 1), 'mem_pct': 61.5, 'swap_pct': 3.0,
                                   'temp_max': round(48 + load / 5, 1), 'disk_free_gb': 42.0,
                                   'warnings': [], 't': now})
            hub.publish('vision', {'enabled': robot.vision_enabled, 'fps': 5.0 if robot.vision_enabled else 0.0,
                                   'latency_ms': 85, 'last_label': 'NONE', 'faces_in_view': 0,
                                   'registered_users': ['song'], 'image_topic': '(demo)'})
        time.sleep(0.1)


def lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))   # 실제 전송 없음, 사용할 인터페이스만 결정
            return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'


def main():
    ap = argparse.ArgumentParser(description='대시보드 데모 (ROS 없음)')
    ap.add_argument('--host', default='0.0.0.0')
    ap.add_argument('--port', type=int, default=8080)
    ap.add_argument('--password', default='')
    ap.add_argument('--event-interval', type=float, default=40.0, help='가짜 감지 이벤트 평균 간격(초)')
    ap.add_argument('--autostart', action='store_true', help='바로 순찰 시작')
    ap.add_argument('--app-demo', type=float, default=0, metavar='SEC',
                    help='SEC 초 뒤 가짜 Yahboom 앱 조작 (일시정지→자동 재개 확인용)')
    ap.add_argument('--first-event', default='unknown', choices=['unknown', 'no_face', 'registered', 'random'],
                    help='순찰 시작 8초 후 첫 가짜 이벤트 종류')
    a = ap.parse_args()

    import uvicorn
    work = Path(tempfile.mkdtemp(prefix='patrol_demo_'))
    snap_dir = work / 'snapshots'
    hub, store = Hub(), EventStore(':memory:', window_sec=60)
    robot = DemoRobot(hub, store, snap_dir, a.event_interval, a.first_event)
    robot.app_demo = time.time() + a.app_demo if a.app_demo > 0 else 0
    hub.set_map(encode_png(make_map()), map_meta(W, H, RES, ORIGIN[0], ORIGIN[1], 1))
    hub.publish('waypoints', WAYPOINTS)
    if a.autostart:
        robot.patrol('start')
    stop = threading.Event()
    threading.Thread(target=run_sim, args=(robot, hub, stop), daemon=True).start()

    app = create_app(hub, store, robot, Auth(a.password, b'demo-secret'),
                     Settings(snapshot_dir=str(snap_dir), face_db_dir=str(work / 'faces')))
    print(f'데모 대시보드: http://{lan_ip()}:{a.port}  (iPad 는 같은 Wi-Fi 에서 접속)', flush=True)
    if not Image:
        print('Pillow 가 없어 카메라 영상·스냅샷 없이 실행합니다 (pip install pillow)', flush=True)
    try:
        uvicorn.run(app, host=a.host, port=a.port, log_level='warning')
    finally:
        stop.set()


if __name__ == '__main__':
    main()
