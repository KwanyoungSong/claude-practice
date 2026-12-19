"""대시보드 핵심 로직 테스트 (ROS 불필요).

    cd ros2_ws/src/security_dashboard && python3 -m pytest test -q
"""
import struct
import zlib

import numpy as np

from security_dashboard.app import snapshot_url
from security_dashboard.auth import Auth
from security_dashboard.mapimg import encode_png, make_icon, occupancy_to_image
from security_dashboard.store import EventStore


# ---------------------------------------------------------------- store
def test_unknown_events_group_into_one_incident():
    s = EventStore(window_sec=120)
    _, inc1, new1 = s.add_event(1, ts=1000, x=1.0, y=2.0, snapshot='/snapshots/a.jpg')
    _, inc2, new2 = s.add_event(1, ts=1020, snapshot='/snapshots/b.jpg')
    assert new1 and not new2 and inc1['id'] == inc2['id']
    assert inc2['count'] == 2 and inc2['snapshot'] == '/snapshots/b.jpg' and inc2['x'] == 1.0
    _, inc3, new3 = s.add_event(1, ts=1200)                 # 2분 넘게 끊김 → 새 사건
    assert new3 and inc3['id'] != inc1['id']


def test_types_are_grouped_separately():
    s = EventStore()
    _, a, _ = s.add_event(1, ts=0)
    _, b, new = s.add_event(2, ts=5)
    assert new and a['id'] != b['id'] and b['label'] == 'NO_FACE'


def test_registered_creates_no_incident():
    s = EventStore()
    ev, inc, new = s.add_event(0, ts=0, name='song')
    assert inc is None and not new and ev['label'] == 'REGISTERED' and ev['incident_id'] is None


def test_ack_and_continuing_incident_does_not_realarm():
    s = EventStore(window_sec=120)
    _, inc, _ = s.add_event(1, ts=0)
    assert s.ack(inc['id'])['acked'] is True
    _, inc2, new = s.add_event(1, ts=30)
    assert not new and inc2['acked'] is True                # 같은 사건이 이어지는 중 → 다시 울리지 않음
    assert s.ack(9999) is None


def test_summary_and_listing():
    s = EventStore()
    for t in (1, 1, 2, 0):
        s.add_event(t, ts=100)
    sm = s.summary(since=0)
    assert sm['counts'] == {'REGISTERED': 1, 'UNKNOWN': 2, 'NO_FACE': 1} and sm['unacked'] == 2
    assert len(s.events(limit=2)) == 2 and len(s.events(type_=1)) == 2
    assert s.ack_all() == 2 and s.incidents(unacked_only=True) == []


def test_cleanup():
    s = EventStore()
    s.add_event(1, ts=0)
    s.add_event(1, ts=10 * 86400)
    assert s.cleanup(retention_days=5, now=10 * 86400) == 1
    assert len(s.events()) == 1 and len(s.incidents()) == 1


def test_persistent_file(tmp_path):
    db = tmp_path / 'x' / 'd.sqlite'
    s = EventStore(db)
    s.add_event(1, ts=1)
    s.close()
    assert len(EventStore(db).events()) == 1


# ---------------------------------------------------------------- map / png
def _decode_png(data):
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    pos, chunks = 8, {}
    while pos < len(data):
        n = struct.unpack('>I', data[pos:pos + 4])[0]
        tag, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        crc = struct.unpack('>I', data[pos + 8 + n:pos + 12 + n])[0]
        assert crc == zlib.crc32(tag + body) & 0xFFFFFFFF
        chunks[tag] = body
        pos += 12 + n
    w, h, depth, ctype = struct.unpack('>IIBB', chunks[b'IHDR'][:10])
    ch = 1 if ctype == 0 else 3
    raw = np.frombuffer(zlib.decompress(chunks[b'IDAT']), np.uint8).reshape(h, 1 + w * ch)
    assert (raw[:, 0] == 0).all()
    return raw[:, 1:].reshape(h, w, ch) if ch == 3 else raw[:, 1:]


def test_png_roundtrip_gray_and_rgb():
    g = (np.arange(12, dtype=np.uint8) * 20).reshape(3, 4)
    assert (np.asarray(_decode_png(encode_png(g))) == g).all()
    rgb = np.random.default_rng(0).integers(0, 255, (5, 7, 3), dtype=np.uint8)
    assert (_decode_png(encode_png(rgb)) == rgb).all()
    assert _decode_png(make_icon(32)).shape == (32, 32, 3)


def test_occupancy_colors_and_flip():
    # OccupancyGrid 행 0 = 아래쪽. 2x3: 아래 행 [-1, 0, 100], 위 행 [50, 0, 0]
    img = occupancy_to_image([-1, 0, 100, 50, 0, 0], width=3, height=2)
    assert img.tolist() == [[128, 255, 255], [205, 255, 0]]


# ---------------------------------------------------------------- auth
def test_auth_tokens():
    a = Auth('pw', b'k' * 32, max_age_days=1)
    tok = a.make_token(now=1000)
    assert a.verify(tok, now=1001) and not a.verify(tok, now=1000 + 86401)
    assert not a.verify(tok[:-1] + ('0' if tok[-1] != '0' else '1'), now=1001)
    assert not a.verify('garbage', now=1001) and not a.verify(None)
    assert not Auth('other', b'k' * 32).verify(tok, now=1001)     # 비밀번호 바꾸면 세션 무효
    assert a.check_password('pw') and not a.check_password('PW')


def test_auth_disabled_allows_all():
    a = Auth('', b'k')
    assert not a.enabled and a.verify(None) and not a.check_password('')


# ---------------------------------------------------------------- snapshot url
def test_snapshot_url(tmp_path):
    root = tmp_path / 'snaps'
    (root / '20261219').mkdir(parents=True)
    f = root / '20261219' / 'a.jpg'
    f.write_bytes(b'x')
    assert snapshot_url(str(f), str(root)) == '/snapshots/20261219/a.jpg'
    assert snapshot_url('/etc/passwd', str(root)) is None
    assert snapshot_url('', str(root)) is None
