"""Jetson 상태 읽기 (/proc, /sys 파싱 — psutil 불필요, ROS 의존성 없음)."""
import shutil
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def read_cpu_times(text: str) -> Tuple[int, int]:
    """/proc/stat 첫 줄 → (idle, total)."""
    parts = text.splitlines()[0].split()
    vals = [int(x) for x in parts[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)   # idle + iowait
    return idle, sum(vals)


def cpu_percent(prev: Tuple[int, int], cur: Tuple[int, int]) -> float:
    d_idle, d_total = cur[0] - prev[0], cur[1] - prev[1]
    return 0.0 if d_total <= 0 else round(100.0 * (1 - d_idle / d_total), 1)


def parse_meminfo(text: str) -> Dict[str, float]:
    kb = {}
    for line in text.splitlines():
        k, _, rest = line.partition(':')
        if rest.strip():
            kb[k] = int(rest.split()[0])
    total, avail = kb.get('MemTotal', 0), kb.get('MemAvailable', 0)
    st, sf = kb.get('SwapTotal', 0), kb.get('SwapFree', 0)
    return {
        'mem_total_gb': round(total / 1048576, 2),
        'mem_pct': round(100 * (1 - avail / total), 1) if total else 0.0,
        'swap_pct': round(100 * (1 - sf / st), 1) if st else 0.0,
    }


def read_thermal(root='/sys/devices/virtual/thermal') -> Dict[str, float]:
    temps = {}
    for zone in sorted(Path(root).glob('thermal_zone*')):
        try:
            name = (zone / 'type').read_text().strip()
            t = int((zone / 'temp').read_text().strip()) / 1000.0
        except (OSError, ValueError):
            continue
        if -40 < t < 150:   # 센서 없음(-256 등) 제외
            temps[name] = round(t, 1)
    return temps


def disk_free_gb(path='/') -> float:
    return round(shutil.disk_usage(Path(path).expanduser()).free / 1e9, 1)


def warnings(st: dict, temp_warn: float, mem_warn: float, disk_warn_gb: float) -> List[str]:
    w = []
    if st.get('temp_max') is not None and st['temp_max'] >= temp_warn:
        w.append(f'온도 {st["temp_max"]}°C')
    if st.get('mem_pct', 0) >= mem_warn:
        w.append(f'메모리 {st["mem_pct"]}%')
    if st.get('disk_free_gb') is not None and st['disk_free_gb'] < disk_warn_gb:
        w.append(f'디스크 여유 {st["disk_free_gb"]}GB')
    return w


def prune_old(root, days: float, now: Optional[float] = None) -> List[str]:
    """root 바로 아래 파일·폴더 중 수정 시각이 days 일보다 오래된 것 삭제 (rosbag 정리용)."""
    root = Path(root).expanduser()
    if days <= 0 or not root.is_dir():
        return []
    cutoff = (time.time() if now is None else now) - days * 86400
    removed = []
    for p in root.iterdir():
        try:
            if p.stat().st_mtime < cutoff:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
                removed.append(p.name)
        except OSError:
            pass
    return removed
