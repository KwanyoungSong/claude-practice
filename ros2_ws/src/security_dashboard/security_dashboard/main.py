"""dashboard_node: ROS 브리지(백그라운드 스레드) + 웹 서버(uvicorn, 메인 스레드)."""
import threading
from pathlib import Path

import rclpy
import uvicorn
from rclpy.executors import MultiThreadedExecutor

from .app import Settings, create_app
from .auth import Auth, load_secret
from .hub import Hub
from .ros_bridge import RosBridge
from .store import EventStore


def main():
    rclpy.init()
    hub = Hub()
    node = RosBridge(hub)
    p = node.params
    store = EventStore(p['db_path'], window_sec=p['incident_window_sec'])
    node.store = store
    store.cleanup(p['event_retention_days'])

    auth = Auth(p['password'] or _password_file(), load_secret())
    log = node.get_logger()
    if not auth.enabled:
        log.warn('비밀번호가 없어 로그인 없이 접속됩니다 (같은 Wi-Fi 안에서만 사용하세요). '
                 '설정: ~/.patrol/dashboard_password 파일')

    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    threading.Thread(target=executor.spin, daemon=True).start()

    app = create_app(hub, store, node, auth, Settings(
        snapshot_dir=node.snapshot_dir, face_db_dir=p['face_db_dir'],
        max_stream_fps=p['max_stream_fps']))
    log.info(f'대시보드: http://<jetson-ip>:{p["port"]}  (iPad Safari 에서 접속)')
    try:
        uvicorn.run(app, host=p['host'], port=int(p['port']), log_level='warning')
    finally:
        executor.shutdown()
        node.destroy_node()
        store.close()
        rclpy.try_shutdown()


def _password_file(path='~/.patrol/dashboard_password') -> str:
    """비밀번호를 Git 에 올라가는 설정 파일 대신 이 파일에 둔다 (chmod 600 권장)."""
    f = Path(path).expanduser()
    return f.read_text().strip() if f.is_file() else ''


if __name__ == '__main__':
    main()
