"""보안 이벤트 이력 (SQLite, 표준 라이브러리).

events   : security_vision 이 보낸 모든 이벤트
incidents: 같은 종류(UNKNOWN/NO_FACE) 이벤트가 window_sec 이내로 이어지면 하나의 '사건'으로 묶음
           → 미등록자가 1분간 서 있어 이벤트가 3번 와도 iPad 알람은 1번 (횟수만 증가)
           새 사건이 생길 때만 알람을 울린다. 확인(ack)해도 같은 사건이 이어지는 동안은 다시 울리지 않는다.
REGISTERED 이벤트는 기록만 하고 사건을 만들지 않는다.
"""
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional, Tuple

LABELS = {0: 'REGISTERED', 1: 'UNKNOWN', 2: 'NO_FACE'}
INCIDENT_TYPES = (1, 2)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL, type INTEGER NOT NULL, name TEXT, confidence REAL,
    x REAL, y REAL, snapshot TEXT, incident_id INTEGER
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type INTEGER NOT NULL, start_ts REAL NOT NULL, last_ts REAL NOT NULL,
    count INTEGER NOT NULL DEFAULT 1, acked INTEGER NOT NULL DEFAULT 0,
    snapshot TEXT, x REAL, y REAL
);
CREATE INDEX IF NOT EXISTS incidents_last ON incidents(last_ts);
"""


def _row(r: Optional[sqlite3.Row]) -> Optional[dict]:
    if r is None:
        return None
    d = dict(r)
    d['label'] = LABELS.get(d['type'], str(d['type']))
    if 'acked' in d:
        d['acked'] = bool(d['acked'])
    return d


class EventStore:
    def __init__(self, path=':memory:', window_sec: float = 120.0):
        if path != ':memory:':
            Path(path).expanduser().parent.mkdir(parents=True, exist_ok=True)
            path = str(Path(path).expanduser())
        self.window_sec = window_sec
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)

    def close(self):
        with self._lock:
            self._db.close()

    # ------------------------------------------------------------------ 쓰기
    def add_event(self, type_: int, ts: Optional[float] = None, name: str = '',
                  confidence: float = 0.0, x: Optional[float] = None, y: Optional[float] = None,
                  snapshot: Optional[str] = None) -> Tuple[dict, Optional[dict], bool]:
        """이벤트 저장. 반환: (event, incident 또는 None, 새 사건 여부)"""
        ts = time.time() if ts is None else ts
        with self._lock, self._db:
            incident, is_new = None, False
            if type_ in INCIDENT_TYPES:
                cur = self._db.execute(
                    'SELECT * FROM incidents WHERE type=? AND last_ts>=? ORDER BY last_ts DESC LIMIT 1',
                    (type_, ts - self.window_sec)).fetchone()
                if cur is not None:
                    self._db.execute(
                        'UPDATE incidents SET last_ts=?, count=count+1, '
                        'snapshot=COALESCE(?, snapshot), x=COALESCE(?, x), y=COALESCE(?, y) WHERE id=?',
                        (ts, snapshot, x, y, cur['id']))
                    inc_id = cur['id']
                else:
                    inc_id = self._db.execute(
                        'INSERT INTO incidents(type, start_ts, last_ts, snapshot, x, y) VALUES (?,?,?,?,?,?)',
                        (type_, ts, ts, snapshot, x, y)).lastrowid
                    is_new = True
                incident = _row(self._db.execute('SELECT * FROM incidents WHERE id=?', (inc_id,)).fetchone())
            ev_id = self._db.execute(
                'INSERT INTO events(ts, type, name, confidence, x, y, snapshot, incident_id) '
                'VALUES (?,?,?,?,?,?,?,?)',
                (ts, type_, name, confidence, x, y, snapshot, incident['id'] if incident else None)).lastrowid
            event = _row(self._db.execute('SELECT * FROM events WHERE id=?', (ev_id,)).fetchone())
        return event, incident, is_new

    def ack(self, incident_id: int) -> Optional[dict]:
        with self._lock, self._db:
            self._db.execute('UPDATE incidents SET acked=1 WHERE id=?', (incident_id,))
            return _row(self._db.execute('SELECT * FROM incidents WHERE id=?', (incident_id,)).fetchone())

    def ack_all(self) -> int:
        with self._lock, self._db:
            return self._db.execute('UPDATE incidents SET acked=1 WHERE acked=0').rowcount

    def cleanup(self, retention_days: float, now: Optional[float] = None) -> int:
        if retention_days <= 0:
            return 0
        cutoff = (time.time() if now is None else now) - retention_days * 86400
        with self._lock, self._db:
            n = self._db.execute('DELETE FROM events WHERE ts<?', (cutoff,)).rowcount
            self._db.execute('DELETE FROM incidents WHERE last_ts<?', (cutoff,))
        return n

    # ------------------------------------------------------------------ 읽기
    def events(self, limit: int = 50, type_: Optional[int] = None) -> list:
        q, args = 'SELECT * FROM events', []
        if type_ is not None:
            q += ' WHERE type=?'
            args.append(type_)
        q += ' ORDER BY id DESC LIMIT ?'
        args.append(max(1, min(int(limit), 500)))
        with self._lock:
            return [_row(r) for r in self._db.execute(q, args).fetchall()]

    def incidents(self, limit: int = 30, unacked_only: bool = False) -> list:
        q = 'SELECT * FROM incidents' + (' WHERE acked=0' if unacked_only else '')
        q += ' ORDER BY last_ts DESC LIMIT ?'
        with self._lock:
            return [_row(r) for r in self._db.execute(q, (max(1, min(int(limit), 200)),)).fetchall()]

    def summary(self, since: float) -> dict:
        with self._lock:
            rows = self._db.execute('SELECT type, COUNT(*) c FROM events WHERE ts>=? GROUP BY type',
                                    (since,)).fetchall()
            unacked = self._db.execute('SELECT COUNT(*) FROM incidents WHERE acked=0').fetchone()[0]
        counts = {LABELS[t]: 0 for t in LABELS}
        for r in rows:
            counts[LABELS.get(r['type'], str(r['type']))] = r['c']
        return {'counts': counts, 'unacked': unacked}
