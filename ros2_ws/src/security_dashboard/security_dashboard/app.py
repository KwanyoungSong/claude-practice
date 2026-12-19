"""대시보드 웹 앱 (Starlette + uvicorn). ROS 와 무관 — bridge 객체만 바꾸면 데모/실제 전환.

bridge 인터페이스 (blocking 메서드, 스레드풀에서 호출됨):
    patrol(action)  -> (ok, message)   action: start | stop | return_home
    vision(action)  -> (ok, message)   action: enable | disable | reload
    estop(on)       -> (ok, message)   비상정지 (cmd_vel_guard)

경로
    GET  /                      대시보드 (iPad Safari)
    GET  /login, POST /login, POST /logout
    GET  /api/state             현재 상태 전체
    GET  /api/stream            SSE 실시간 푸시 (patrol, vision, pose, path, event, incident, heartbeat ...)
    GET  /stream.mjpg           카메라(박스 표시) MJPEG
    GET  /api/map.png           지도 이미지
    POST /api/patrol/{action}, POST /api/vision/{action}, POST /api/estop/{on|off}
    GET  /api/events, GET /api/incidents, POST /api/incidents/{id}/ack, POST /api/incidents/ack_all
    GET  /api/faces             등록 사용자 목록
    GET  /snapshots/{path}      스냅샷 이미지
"""
import asyncio
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import (FileResponse, HTMLResponse, JSONResponse, RedirectResponse,
                                 Response, StreamingResponse)
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .auth import COOKIE, Auth
from .hub import Hub
from .mapimg import make_icon
from .store import EventStore

STATIC = Path(__file__).resolve().parent / 'static'
PATROL_ACTIONS = {'start', 'stop', 'return_home', 'pause', 'resume'}
VISION_ACTIONS = {'enable', 'disable', 'reload'}
PUBLIC_PREFIXES = ('/login', '/static/', '/manifest.webmanifest', '/icon.png')

LOGIN_HTML = """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes">
<link rel="apple-touch-icon" href="/icon.png"><link rel="stylesheet" href="/static/style.css">
<title>순찰 로봇 로그인</title></head><body class="login">
<form method="post" action="/login" class="card login-card">
<h1>🛡️ 순찰 로봇</h1>{error}
<input type="password" name="password" placeholder="비밀번호" autofocus required>
<button type="submit" class="btn primary">로그인</button></form></body></html>"""


@dataclass
class Settings:
    snapshot_dir: str = '~/.patrol/snapshots'
    face_db_dir: str = '~/.patrol/faces_db'
    max_stream_fps: float = 10.0
    heartbeat_sec: float = 2.0
    title: str = '순찰 로봇'


def create_app(hub: Hub, store: EventStore, bridge, auth: Auth,
               settings: Optional[Settings] = None) -> Starlette:
    s = settings or Settings()
    snapshot_root = Path(s.snapshot_dir).expanduser().resolve()
    icon_png = make_icon(180)

    # ------------------------------------------------------------------ 인증
    # 순수 ASGI 미들웨어: SSE·MJPEG 같은 끝없는 스트림을 감싸지 않고 그대로 통과시킴
    class AuthMiddleware:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope['type'] != 'http' or not auth.enabled:
                return await self.app(scope, receive, send)
            request = Request(scope)
            path = request.url.path
            if path.startswith(PUBLIC_PREFIXES) or auth.verify(request.cookies.get(COOKIE)):
                return await self.app(scope, receive, send)
            if path.startswith('/api/') or path.endswith('.mjpg') or path.startswith('/snapshots/'):
                resp = JSONResponse({'error': 'login required'}, status_code=401)
            else:
                resp = RedirectResponse('/login', status_code=303)
            await resp(scope, receive, send)

    async def login_page(request: Request):
        if not auth.enabled:
            return RedirectResponse('/', status_code=303)
        return HTMLResponse(LOGIN_HTML.format(error=''))

    async def login(request: Request):
        form = await request.form()
        if auth.check_password(str(form.get('password', ''))):
            resp = RedirectResponse('/', status_code=303)
            resp.set_cookie(COOKIE, auth.make_token(), max_age=auth.max_age,
                            httponly=True, samesite='lax')
            return resp
        await asyncio.sleep(1.0)   # 무차별 대입 지연
        return HTMLResponse(LOGIN_HTML.format(error='<p class="error">비밀번호가 틀렸습니다</p>'),
                            status_code=401)

    async def logout(request: Request):
        resp = RedirectResponse('/login', status_code=303)
        resp.delete_cookie(COOKIE)
        return resp

    # ------------------------------------------------------------------ 페이지·정적
    async def index(request: Request):
        return FileResponse(STATIC / 'index.html', headers={'Cache-Control': 'no-cache'})

    async def manifest(request: Request):
        return JSONResponse({
            'name': s.title, 'short_name': s.title, 'start_url': '/', 'display': 'standalone',
            'orientation': 'landscape', 'background_color': '#0f172a', 'theme_color': '#0f172a',
            'icons': [{'src': '/icon.png', 'sizes': '180x180', 'type': 'image/png'}],
        }, media_type='application/manifest+json')

    async def icon(request: Request):
        return Response(icon_png, media_type='image/png',
                        headers={'Cache-Control': 'public, max-age=86400'})

    # ------------------------------------------------------------------ 상태·스트림
    def full_state() -> dict:
        st = hub.snapshot()
        st['incidents'] = store.incidents(limit=20)
        st['summary'] = store.summary(since=_today_start())
        st['auth'] = auth.enabled
        st['server_time'] = time.time()
        return st

    async def api_state(request: Request):
        return JSONResponse(full_state())

    async def sse(request: Request):
        q = hub.subscribe()

        async def gen():
            try:
                yield _sse('state', full_state())
                while True:
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=s.heartbeat_sec)
                        yield f'data: {msg}\n\n'
                    except asyncio.TimeoutError:
                        yield _sse('heartbeat', {'frame_age': hub.frame_age(), 't': time.time()})
            finally:
                hub.unsubscribe(q)

        return StreamingResponse(gen(), media_type='text/event-stream',
                                 headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    async def mjpeg(request: Request):
        async def gen():
            last = -1
            period = 1.0 / max(s.max_stream_fps, 1.0)
            while True:
                seq, frame = hub.get_frame()
                if frame is not None and seq != last:
                    last = seq
                    yield (b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: '
                           + str(len(frame)).encode() + b'\r\n\r\n' + frame + b'\r\n')
                await asyncio.sleep(period)

        return StreamingResponse(gen(), media_type='multipart/x-mixed-replace; boundary=frame',
                                 headers={'Cache-Control': 'no-cache'})

    async def map_png(request: Request):
        png = hub.get_map_png()
        if png is None:
            return JSONResponse({'error': '지도 없음 (/map 미수신)'}, status_code=404)
        return Response(png, media_type='image/png', headers={'Cache-Control': 'no-cache'})

    # ------------------------------------------------------------------ 제어
    async def patrol_action(request: Request):
        action = request.path_params['action']
        if action not in PATROL_ACTIONS:
            return JSONResponse({'ok': False, 'message': f'알 수 없는 명령: {action}'}, status_code=400)
        ok, msg = await run_in_threadpool(bridge.patrol, action)
        return JSONResponse({'ok': ok, 'message': msg})

    async def vision_action(request: Request):
        action = request.path_params['action']
        if action not in VISION_ACTIONS:
            return JSONResponse({'ok': False, 'message': f'알 수 없는 명령: {action}'}, status_code=400)
        ok, msg = await run_in_threadpool(bridge.vision, action)
        return JSONResponse({'ok': ok, 'message': msg})

    async def estop(request: Request):
        state = request.path_params['state']
        if state not in ('on', 'off'):
            return JSONResponse({'ok': False, 'message': 'on 또는 off'}, status_code=400)
        ok, msg = await run_in_threadpool(bridge.estop, state == 'on')
        return JSONResponse({'ok': ok, 'message': msg})

    # ------------------------------------------------------------------ 이력
    async def api_events(request: Request):
        t = request.query_params.get('type')
        limit = _int(request.query_params.get('limit'), 50)
        return JSONResponse(store.events(limit=limit, type_=_int(t, None) if t else None))

    async def api_incidents(request: Request):
        limit = _int(request.query_params.get('limit'), 30)
        return JSONResponse(store.incidents(limit=limit,
                                            unacked_only=request.query_params.get('unacked') == '1'))

    async def ack(request: Request):
        inc = store.ack(_int(request.path_params['id'], -1))
        if inc is None:
            return JSONResponse({'ok': False}, status_code=404)
        hub.publish('incident', {**inc, 'new': False}, keep=False)
        return JSONResponse({'ok': True, 'incident': inc})

    async def ack_all(request: Request):
        n = store.ack_all()
        hub.publish('incidents_acked', {'count': n}, keep=False)
        return JSONResponse({'ok': True, 'count': n})

    async def faces(request: Request):
        d = Path(s.face_db_dir).expanduser()
        people = sorted(f.stem for f in d.glob('*.npy')) if d.is_dir() else []
        return JSONResponse({'people': people, 'db_dir': str(d)})

    async def snapshot(request: Request):
        rel = request.path_params['path']
        try:
            f = (snapshot_root / rel).resolve()
            f.relative_to(snapshot_root)            # 디렉터리 밖 접근 차단 (../ 등)
        except (ValueError, OSError):
            return JSONResponse({'error': 'not found'}, status_code=404)
        if not f.is_file() or f.suffix.lower() not in ('.jpg', '.jpeg', '.png'):
            return JSONResponse({'error': 'not found'}, status_code=404)
        return FileResponse(f, headers={'Cache-Control': 'private, max-age=3600'})

    routes = [
        Route('/', index),
        Route('/login', login_page, methods=['GET']),
        Route('/login', login, methods=['POST']),
        Route('/logout', logout, methods=['POST']),
        Route('/manifest.webmanifest', manifest),
        Route('/icon.png', icon),
        Route('/api/state', api_state),
        Route('/api/stream', sse),
        Route('/stream.mjpg', mjpeg),
        Route('/api/map.png', map_png),
        Route('/api/patrol/{action}', patrol_action, methods=['POST']),
        Route('/api/vision/{action}', vision_action, methods=['POST']),
        Route('/api/estop/{state}', estop, methods=['POST']),
        Route('/api/events', api_events),
        Route('/api/incidents', api_incidents),
        Route('/api/incidents/ack_all', ack_all, methods=['POST']),
        Route('/api/incidents/{id}/ack', ack, methods=['POST']),
        Route('/api/faces', faces),
        Route('/snapshots/{path:path}', snapshot),
        Mount('/static', StaticFiles(directory=STATIC), name='static'),
    ]
    return Starlette(routes=routes, middleware=[Middleware(AuthMiddleware)])


def snapshot_url(path: Optional[str], snapshot_dir: str) -> Optional[str]:
    """security_vision 이 준 절대 경로 → /snapshots/<상대경로> (디렉터리 밖이면 None)."""
    if not path:
        return None
    root = Path(snapshot_dir).expanduser().resolve()
    try:
        rel = Path(path).expanduser().resolve().relative_to(root)
    except ValueError:
        return None
    return '/snapshots/' + rel.as_posix()


def _sse(kind: str, data) -> str:
    return 'data: ' + json.dumps({'kind': kind, 'data': data}, ensure_ascii=False) + '\n\n'


def _int(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _today_start() -> float:
    t = time.localtime()
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
