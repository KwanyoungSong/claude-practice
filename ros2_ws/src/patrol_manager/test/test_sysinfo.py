import os
import time

from patrol_manager import sysinfo

STAT1 = 'cpu  100 0 100 800 0 0 0 0 0 0\ncpu0 1 2 3 4\n'
STAT2 = 'cpu  150 0 150 900 0 0 0 0 0 0\n'
MEMINFO = """MemTotal:        7999000 kB
MemFree:          500000 kB
MemAvailable:    1999750 kB
SwapTotal:       8000000 kB
SwapFree:        6000000 kB
"""


def test_cpu_percent():
    a, b = sysinfo.read_cpu_times(STAT1), sysinfo.read_cpu_times(STAT2)
    assert a == (800, 1000) and sysinfo.cpu_percent(a, b) == 50.0
    assert sysinfo.cpu_percent(a, a) == 0.0


def test_meminfo():
    m = sysinfo.parse_meminfo(MEMINFO)
    assert m['mem_pct'] == 75.0 and m['swap_pct'] == 25.0 and m['mem_total_gb'] == 7.63


def test_thermal(tmp_path):
    for i, (name, t) in enumerate([('cpu-thermal', '52500'), ('gpu-thermal', '61000'), ('bogus', '-256000')]):
        z = tmp_path / f'thermal_zone{i}'
        z.mkdir()
        (z / 'type').write_text(name)
        (z / 'temp').write_text(t)
    assert sysinfo.read_thermal(tmp_path) == {'cpu-thermal': 52.5, 'gpu-thermal': 61.0}


def test_warnings():
    st = {'temp_max': 85.0, 'mem_pct': 50.0, 'disk_free_gb': 2.0}
    assert sysinfo.warnings(st, 80, 90, 5) == ['온도 85.0°C', '디스크 여유 2.0GB']
    assert sysinfo.warnings({'temp_max': None, 'mem_pct': 10}, 80, 90, 5) == []


def test_prune_old(tmp_path):
    old, new = tmp_path / 'bag_old', tmp_path / 'bag_new'
    old.mkdir()
    new.mkdir()
    (old / 'x.db3').write_text('x')
    past = time.time() - 5 * 86400
    os.utime(old, (past, past))
    assert sysinfo.prune_old(tmp_path, days=3) == ['bag_old']
    assert not old.exists() and new.exists()
    assert sysinfo.prune_old(tmp_path / 'missing', days=3) == []
