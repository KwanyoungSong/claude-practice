"""웹 앱 HTTP 테스트 (Starlette TestClient, ROS 불필요)."""
import asyncio
import json

import pytest
from starlette.testclient import TestClient

from security_dashboard.app import create_app, Settings
from security_dashboard.auth import Auth
from security_dashboard.hub import Hub
from security_dashboard.mapimg import encode_png, map_meta
from security_dashboard.store import EventStore

import numpy as np


class FakeBridge:
    def __init__(self):
        self.calls = []

    def patrol(self, action):
        self.calls.append(('patrol', action))
        return True, f'ok {action}'

    def vision(self, action):
        self.calls.append(('vision', action))
        return action != 'reload', 'done'

    def estop(self, on):
        self.calls.append(('estop', on))
        return True, 'estop'


@pytest.fixture
def env(tmp_path):
    hub, store, bridge = Hub(), EventStore(), FakeBridge()
    snaps = tmp_path / 'snaps'
    (snaps / 'd').mkdir(parents=True)
    (snaps / 'd' / 'a.jpg').write_bytes(b'\xff\xd8jpeg')
    (tmp_path / 'secret.txt').write_text('secret')
    faces = tmp_path / 'faces'
    faces.mkdir()
    np.save(faces / 'song.npy', np.ones((2, 512), np.float32))
    settings = Settings(snapshot_dir=str(snaps), face_db_dir=str(faces))

    def make(password=''):
        app = create_app(hub, store, bridge, Auth(password, b'k' * 32), settings)
        return TestClient(app)
    return {'hub': hub, 'store': store, 'bridge': bridge, 'make': make, 'tmp': tmp_path}


def test_index_and_static(env):
    c = env['make']()
    r = c.get('/')
    assert r.status_code == 200 and '순찰 로봇' in r.text
    assert c.get('/static/app.js').status_code == 200
    assert c.get('/static/style.css').status_code == 200
    assert c.get('/icon.png').content[:4] == b'\x89PNG'
    assert c.get('/manifest.webmanifest').json()['display'] == 'standalone'


def test_state_contains_published_data(env):
    env['hub'].publish('patrol', {'state': 'IDLE'})
    env['store'].add_event(1, ts=1)
    st = env['make']().get('/api/state').json()
    assert st['patrol'] == {'state': 'IDLE'} and len(st['incidents']) == 1
    assert st['auth'] is False and st['frame_age'] is None


def test_controls_call_bridge(env):
    c = env['make']()
    assert c.post('/api/patrol/start').json() == {'ok': True, 'message': 'ok start'}
    assert c.post('/api/vision/disable').json()['ok'] is True
    assert c.post('/api/patrol/explode').status_code == 400
    assert c.post('/api/vision/explode').status_code == 400
    assert c.post('/api/patrol/pause').json()['ok'] and c.post('/api/patrol/resume').json()['ok']
    assert c.post('/api/estop/on').json()['ok'] and c.post('/api/estop/off').json()['ok']
    assert c.post('/api/estop/maybe').status_code == 400
    assert env['bridge'].calls == [('patrol', 'start'), ('vision', 'disable'), ('patrol', 'pause'),
                                   ('patrol', 'resume'), ('estop', True), ('estop', False)]


def test_incident_ack(env):
    c = env['make']()
    _, inc, _ = env['store'].add_event(1, ts=1)
    assert c.post(f'/api/incidents/{inc["id"]}/ack').json()['incident']['acked'] is True
    assert c.post('/api/incidents/999/ack').status_code == 404
    env['store'].add_event(2, ts=2)
    assert c.post('/api/incidents/ack_all').json()['count'] == 1
    assert c.get('/api/incidents?unacked=1').json() == []
    assert len(c.get('/api/events?limit=5').json()) == 2


def test_map_png(env):
    c = env['make']()
    assert c.get('/api/map.png').status_code == 404
    env['hub'].set_map(encode_png(np.zeros((2, 2), np.uint8)), map_meta(2, 2, 0.05, 0, 0, 1))
    r = c.get('/api/map.png')
    assert r.status_code == 200 and r.content[:4] == b'\x89PNG'
    assert c.get('/api/state').json()['map_meta']['version'] == 1


def test_snapshots_and_traversal_blocked(env):
    c = env['make']()
    assert c.get('/snapshots/d/a.jpg').content == b'\xff\xd8jpeg'
    assert c.get('/snapshots/../secret.txt').status_code == 404
    assert c.get('/snapshots/%2e%2e/secret.txt').status_code == 404
    assert c.get('/snapshots/d/missing.jpg').status_code == 404


def test_faces_list(env):
    assert env['make']().get('/api/faces').json()['people'] == ['song']


def test_login_flow(env):
    c = env['make']('pw')
    r = c.get('/', follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == '/login'
    assert c.get('/api/state').status_code == 401
    assert c.get('/snapshots/d/a.jpg').status_code == 401
    assert c.get('/static/app.js').status_code == 200          # 정적 파일은 공개
    assert c.post('/login', data={'password': 'nope'}).status_code == 401
    r = c.post('/login', data={'password': 'pw'}, follow_redirects=False)
    assert r.status_code == 303 and 'patrol_session' in r.cookies
    assert c.get('/api/state').json()['auth'] is True
    c.post('/logout')
    c.cookies.clear()
    assert c.get('/api/state').status_code == 401


def test_hub_delivers_to_subscribers_across_threads():
    hub = Hub()

    async def run():
        q = hub.subscribe()
        await asyncio.get_running_loop().run_in_executor(None, hub.publish, 'event', {'a': 1}, False)
        msg = json.loads(await asyncio.wait_for(q.get(), 1))
        hub.unsubscribe(q)
        return msg
    assert asyncio.run(run()) == {'kind': 'event', 'data': {'a': 1}}
    assert hub.get('event') is None and hub.subscriber_count == 0
