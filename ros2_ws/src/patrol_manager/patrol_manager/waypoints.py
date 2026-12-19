"""순찰 설정(waypoints.yaml) 로딩. ROS 의존성 없음 → 개발 PC 에서도 테스트 가능."""
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import yaml


@dataclass(frozen=True)
class Waypoint:
    name: str
    x: float
    y: float
    yaw: float = 0.0
    dwell_sec: Optional[float] = None   # None 이면 PatrolConfig.dwell_sec 사용


@dataclass
class PatrolConfig:
    waypoints: List[Waypoint]
    home: Waypoint
    dwell_sec: float = 5.0
    loop: bool = True
    max_retries: int = 2
    schedule_interval_min: float = 0.0  # 0 = 사용 안 함
    extra: dict = field(default_factory=dict)

    def dwell_for(self, wp: Waypoint) -> float:
        return self.dwell_sec if wp.dwell_sec is None else wp.dwell_sec


def _parse_wp(d: dict, default_name: str) -> Waypoint:
    try:
        return Waypoint(
            name=str(d.get('name', default_name)),
            x=float(d['x']),
            y=float(d['y']),
            yaw=float(d.get('yaw', 0.0)),
            dwell_sec=None if d.get('dwell_sec') is None else float(d['dwell_sec']),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f'웨이포인트 형식 오류 ({default_name}): {d!r}') from e


def load_config(path) -> PatrolConfig:
    data = yaml.safe_load(Path(path).read_text()) or {}
    p = data.get('patrol')
    if not isinstance(p, dict):
        raise ValueError(f'{path}: 최상위에 "patrol:" 항목이 필요합니다.')
    raw = p.get('waypoints') or []
    if not raw:
        raise ValueError(f'{path}: waypoints 가 비어 있습니다.')
    wps = [_parse_wp(d, f'wp{i}') for i, d in enumerate(raw)]
    home = _parse_wp(p['home'], 'home') if p.get('home') else wps[0]
    cfg = PatrolConfig(
        waypoints=wps,
        home=home,
        dwell_sec=float(p.get('dwell_sec', 5.0)),
        loop=bool(p.get('loop', True)),
        max_retries=int(p.get('max_retries', 2)),
        schedule_interval_min=float(p.get('schedule_interval_min', 0.0)),
    )
    if cfg.dwell_sec < 0 or cfg.max_retries < 0 or cfg.schedule_interval_min < 0:
        raise ValueError(f'{path}: dwell_sec / max_retries / schedule_interval_min 은 0 이상이어야 합니다.')
    return cfg


def yaw_to_quaternion(yaw: float):
    """(x, y, z, w) — 평면 회전만."""
    return 0.0, 0.0, math.sin(yaw / 2.0), math.cos(yaw / 2.0)
