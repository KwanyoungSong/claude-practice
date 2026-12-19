"""system_monitor 노드: Jetson CPU·메모리·온도·디스크를 /system/status (JSON) 로 발행, 오래된 rosbag 정리."""
import json
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import String

from . import sysinfo


class SystemMonitor(Node):
    def __init__(self):
        super().__init__('system_monitor')
        p = lambda n, v: self.declare_parameter(n, v).value  # noqa: E731
        self.temp_warn = p('temp_warn_c', 80.0)
        self.mem_warn = p('mem_warn_pct', 90.0)
        self.disk_warn = p('disk_warn_gb', 5.0)
        self.disk_path = p('disk_path', '~')
        self.bag_dir = p('bag_dir', '~/.patrol/bags')
        self.bag_days = p('bag_retention_days', 3.0)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.pub = self.create_publisher(String, '/system/status', latched)
        self._prev_cpu = self._cpu()
        self._warned = set()
        self.create_timer(p('period_sec', 2.0), self._tick)
        self.create_timer(3600.0, self._prune)
        self._prune()

    @staticmethod
    def _cpu():
        try:
            return sysinfo.read_cpu_times(Path('/proc/stat').read_text())
        except OSError:
            return (0, 0)

    def _tick(self):
        cur = self._cpu()
        st = {'cpu_pct': sysinfo.cpu_percent(self._prev_cpu, cur), 't': time.time()}
        self._prev_cpu = cur
        try:
            st.update(sysinfo.parse_meminfo(Path('/proc/meminfo').read_text()))
        except OSError:
            pass
        temps = sysinfo.read_thermal()
        st['temps'] = temps
        st['temp_max'] = max(temps.values()) if temps else None
        st['disk_free_gb'] = sysinfo.disk_free_gb(self.disk_path)
        st['warnings'] = sysinfo.warnings(st, self.temp_warn, self.mem_warn, self.disk_warn)
        for w in set(st['warnings']) - self._warned:
            self.get_logger().warn(f'시스템 경고: {w}')
        self._warned = set(st['warnings'])
        self.pub.publish(String(data=json.dumps(st, ensure_ascii=False)))

    def _prune(self):
        removed = sysinfo.prune_old(self.bag_dir, self.bag_days)
        if removed:
            self.get_logger().info(f'오래된 rosbag {len(removed)}개 삭제: {removed}')


def main():
    rclpy.init()
    node = SystemMonitor()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
