"""ROS 스레드 ↔ 웹(asyncio) 사이의 상태 허브. 표준 라이브러리만 사용.

- publish(kind, data): 어느 스레드에서든 호출. 최신값 보관 + 모든 SSE 구독자에게 전달
- set_frame(jpeg): 최신 카메라 JPEG 보관 (MJPEG 스트림이 가져감)
- set_map(png, meta): 지도 PNG 와 메타데이터
"""
import asyncio
import json
import threading
import time
from typing import Optional, Set, Tuple


class Hub:
    QUEUE_SIZE = 200

    def __init__(self):
        self._lock = threading.Lock()
        self._latest = {}
        self._subs: Set[Tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._frame: Optional[bytes] = None
        self._frame_seq = 0
        self._frame_time = 0.0
        self._map_png: Optional[bytes] = None

    # ------------------------------------------------------------------ 상태
    def publish(self, kind: str, data, keep: bool = True) -> None:
        """keep=True: 최신값으로 보관하고, 이전과 같은 값이면 다시 보내지 않음 (정지 중 pose 등)."""
        with self._lock:
            if keep:
                if self._latest.get(kind) == data:
                    return
                self._latest[kind] = data
            subs = list(self._subs)
        msg = json.dumps({'kind': kind, 'data': data}, ensure_ascii=False)
        for loop, q in subs:
            try:
                loop.call_soon_threadsafe(self._put, q, msg)
            except RuntimeError:   # 이벤트 루프 종료됨
                self.unsubscribe(q)

    @classmethod
    def _put(cls, q: asyncio.Queue, msg: str) -> None:
        if q.full():               # 느린 클라이언트: 가장 오래된 메시지 버림
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        q.put_nowait(msg)

    def snapshot(self) -> dict:
        with self._lock:
            state = dict(self._latest)
        state['frame_age'] = self.frame_age()
        return state

    def get(self, kind: str, default=None):
        with self._lock:
            return self._latest.get(kind, default)

    # ------------------------------------------------------------------ 구독
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=self.QUEUE_SIZE)
        with self._lock:
            self._subs.add((asyncio.get_running_loop(), q))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs = {s for s in self._subs if s[1] is not q}

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)

    # ------------------------------------------------------------------ 영상·지도
    def set_frame(self, jpeg: bytes) -> None:
        with self._lock:
            self._frame = jpeg
            self._frame_seq += 1
            self._frame_time = time.time()

    def get_frame(self) -> Tuple[int, Optional[bytes]]:
        with self._lock:
            return self._frame_seq, self._frame

    def frame_age(self) -> Optional[float]:
        """마지막 프레임 이후 경과 초 (프레임이 없었으면 None)."""
        with self._lock:
            t = self._frame_time
        return None if t == 0.0 else round(time.time() - t, 1)

    def set_map(self, png: bytes, meta: dict) -> None:
        with self._lock:
            self._map_png = png
        self.publish('map_meta', meta)

    def get_map_png(self) -> Optional[bytes]:
        with self._lock:
            return self._map_png
