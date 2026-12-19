"""순찰 상태머신. ROS 의존성 없음 — 시간(now)과 결과를 입력받아 명령을 내보낸다.

상태 전이
    IDLE ──start──► NAVIGATING ──도착──► DWELLING ──정지시간 끝──► NAVIGATING(다음 지점)
                       │  ▲                │
                       │  └─ 실패 시 재시도(max_retries) 후 다음 지점으로 건너뜀
                       ▼                   ▼
                   INVESTIGATING (UNKNOWN / NO_FACE 이벤트: 정지 후 관찰) ──시간 끝──► 같은 지점 재개
    마지막 지점 후: loop=true → 처음부터 반복 / loop=false → RETURNING(home) → IDLE
    배터리 저전압 지속 → RETURNING(home) → IDLE
    stop → IDLE (주행 취소), return_home → RETURNING
    pause → PAUSED (주행 취소, Yahboom 앱 수동 조작 등) ──resume──► 멈췄던 지점(또는 복귀)부터 재개

ROS 노드(patrol_node)는 pop_commands() 로 받은 명령을 Nav2 액션으로 실행하고,
결과를 on_nav_result() 로 되돌려준다.
"""
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Tuple, Union

from .waypoints import PatrolConfig, Waypoint


class State(str, Enum):
    IDLE = 'IDLE'
    NAVIGATING = 'NAVIGATING'
    DWELLING = 'DWELLING'
    INVESTIGATING = 'INVESTIGATING'
    RETURNING = 'RETURNING'
    PAUSED = 'PAUSED'


class EventType(int, Enum):  # security_msgs/SecurityEvent 의 type 값과 동일
    REGISTERED = 0
    UNKNOWN = 1
    NO_FACE = 2


@dataclass(frozen=True)
class Navigate:
    target: Waypoint


@dataclass(frozen=True)
class Cancel:
    pass


Command = Union[Navigate, Cancel]


@dataclass
class Settings:
    low_voltage: float = 10.5           # TODO(실측): R2 배터리 저전압 기준 (V)
    low_battery_hold_sec: float = 15.0  # 이 시간 이상 지속돼야 저전압으로 판단 (부하 시 순간 강하 무시)
    unknown_hold_sec: float = 30.0      # 미등록자 감지 시 정지·관찰 시간
    no_face_hold_sec: float = 10.0      # 얼굴 미확인 시 정지·재확인 시간


class PatrolStateMachine:
    def __init__(self, cfg: PatrolConfig, settings: Optional[Settings] = None):
        self.cfg = cfg
        self.s = settings or Settings()
        self.state = State.IDLE
        self.index = 0
        self.round = 0
        self.retries = 0
        self._consecutive_skips = 0
        self.reason = 'ready'
        self.voltage: Optional[float] = None
        self.last_event: Optional[str] = None
        self._dwell_until = 0.0
        self._investigate_until = 0.0
        self._investigate_cause: Optional[EventType] = None
        self._low_since: Optional[float] = None
        self._now = 0.0  # 마지막으로 본 시각 (배터리 판정용)
        self._last_round_start: Optional[float] = None
        self._paused_from: Optional[State] = None
        self._paused_reason = ''
        self._commands: List[Command] = []

    # ------------------------------------------------------------------ 외부 명령
    def start(self, now: float) -> Tuple[bool, str]:
        if self.state != State.IDLE:
            return False, f'이미 동작 중 ({self.state.value})'
        if self.battery_low:
            return False, '배터리 전압이 낮아 순찰을 시작할 수 없습니다'
        self.index = 0
        self.round += 1
        self.retries = 0
        self._consecutive_skips = 0
        self._last_round_start = now
        self._go(State.NAVIGATING, 'patrol_started')
        return True, f'순찰 시작 (round {self.round})'

    def stop(self, reason: str = 'stopped') -> Tuple[bool, str]:
        if self.state == State.IDLE:
            return False, '이미 정지 상태'
        self._emit(Cancel())
        self._set(State.IDLE, reason)
        return True, '순찰 정지'

    def return_home(self, reason: str = 'return_home') -> Tuple[bool, str]:
        if self.state == State.RETURNING:
            return False, '이미 복귀 중'
        self._emit(Cancel())
        self._set(State.RETURNING, reason)
        self._emit(Navigate(self.cfg.home))
        return True, f'{self.cfg.home.name} 으로 복귀'

    def pause(self, reason: str = 'paused') -> Tuple[bool, str]:
        if self.state in (State.IDLE, State.PAUSED):
            return False, f'일시정지할 수 없는 상태 ({self.state.value})'
        self._emit(Cancel())
        self._paused_from, self._paused_reason = self.state, self.reason
        self._set(State.PAUSED, reason)
        return True, '순찰 일시정지'

    def resume(self) -> Tuple[bool, str]:
        if self.state != State.PAUSED:
            return False, f'일시정지 상태가 아님 ({self.state.value})'
        if self._paused_from == State.RETURNING:
            self._set(State.RETURNING, self._paused_reason)   # low_battery 등 복귀 사유 유지
            self._emit(Navigate(self.cfg.home))
        else:
            self._investigate_cause = None
            self._go(State.NAVIGATING, f'resume:{self.current.name}')
        self._paused_from = None
        return True, '순찰 재개'

    # ------------------------------------------------------------------ 입력
    def on_nav_result(self, success: bool, now: float) -> None:
        if self.state == State.NAVIGATING:
            if success:
                self.retries = 0
                self._consecutive_skips = 0
                self._dwell_until = now + self.cfg.dwell_for(self.current)
                self._set(State.DWELLING, f'arrived:{self.current.name}')
            elif self.retries < self.cfg.max_retries:
                self.retries += 1
                self._go(State.NAVIGATING, f'retry{self.retries}:{self.current.name}')
            else:
                self._consecutive_skips += 1
                if self._consecutive_skips >= len(self.cfg.waypoints):
                    # 한 바퀴 내내 한 곳도 도착 못 함 → 위치 추정/Nav2 이상. 무한 반복 방지
                    self.stop('all_waypoints_failed')
                    return
                self._advance(now, skipped=True)
        elif self.state == State.RETURNING:
            # round_complete / low_battery 등 복귀 사유는 유지, 실패 시만 덮어씀
            self._set(State.IDLE, self.reason if success else 'return_failed')
        # 그 외 상태: 취소된 이전 주행의 결과 → 무시

    def on_event(self, event_type: int, now: float, label: str = '') -> None:
        et = EventType(event_type)
        self.last_event = f'{et.name}{":" + label if label else ""}'
        active = (State.NAVIGATING, State.DWELLING, State.INVESTIGATING)
        if self.state not in active:
            return
        if et == EventType.REGISTERED:
            # 얼굴 미확인 때문에 멈췄는데 등록자로 확인되면 즉시 재개
            if self.state == State.INVESTIGATING and self._investigate_cause == EventType.NO_FACE:
                self._investigate_until = now
            return
        hold = self.s.unknown_hold_sec if et == EventType.UNKNOWN else self.s.no_face_hold_sec
        if self.state == State.INVESTIGATING:
            # 관찰 중 새 감지: 관찰 시간 연장, 미등록자가 보이면 원인을 UNKNOWN 으로 격상
            if et == EventType.UNKNOWN:
                self._investigate_cause = et
            self._investigate_until = max(self._investigate_until, now + hold)
        else:
            if self.state == State.NAVIGATING:
                self._emit(Cancel())
            self._investigate_cause = et
            self._investigate_until = now + hold
        self._set(State.INVESTIGATING, f'investigating:{self._investigate_cause.name}')

    def on_battery(self, voltage: float, now: float) -> None:
        self.voltage = voltage
        self._now = max(self._now, now)
        if voltage < self.s.low_voltage:
            if self._low_since is None:
                self._low_since = now
        else:
            self._low_since = None

    @property
    def battery_low(self) -> bool:
        return (self._low_since is not None
                and self._now - self._low_since >= self.s.low_battery_hold_sec)

    def tick(self, now: float) -> None:
        self._now = max(self._now, now)
        # PAUSED 중에는 사람이 조작 중이므로 자동 복귀하지 않음 (재개 후 다음 tick 에 판단)
        if self.battery_low and self.state not in (State.IDLE, State.RETURNING, State.PAUSED):
            self.return_home('low_battery')
            return
        if self.state == State.DWELLING and now >= self._dwell_until:
            self._advance(now)
        elif self.state == State.INVESTIGATING and now >= self._investigate_until:
            self._investigate_cause = None
            self._go(State.NAVIGATING, f'resume:{self.current.name}')
        elif (self.state == State.IDLE and self.cfg.schedule_interval_min > 0
              and self.reason == 'round_complete' and self._last_round_start is not None
              and now - self._last_round_start >= self.cfg.schedule_interval_min * 60.0):
            self.start(now)

    # ------------------------------------------------------------------ 출력
    def pop_commands(self) -> List[Command]:
        cmds, self._commands = self._commands, []
        return cmds

    @property
    def current(self) -> Waypoint:
        return self.cfg.waypoints[self.index]

    def status(self) -> dict:
        return {
            'state': self.state.value,
            'reason': self.reason,
            'round': self.round,
            'index': self.index,
            'waypoint': self.current.name,
            'total_waypoints': len(self.cfg.waypoints),
            'retries': self.retries,
            'voltage': self.voltage,
            'battery_low': self.battery_low,
            'last_event': self.last_event,
        }

    # ------------------------------------------------------------------ 내부
    def _advance(self, now: float, skipped: bool = False) -> None:
        self.retries = 0
        prefix = f'skipped:{self.current.name},' if skipped else ''
        if self.index + 1 < len(self.cfg.waypoints):
            self.index += 1
            self._go(State.NAVIGATING, f'{prefix}next:{self.current.name}')
        elif self.cfg.loop:
            self.index = 0
            self.round += 1
            self._last_round_start = now
            self._go(State.NAVIGATING, f'{prefix}round{self.round}')
        else:
            self._set(State.RETURNING, 'round_complete')
            self._emit(Navigate(self.cfg.home))

    def _go(self, state: State, reason: str) -> None:
        self._set(state, reason)
        self._emit(Navigate(self.current))

    def _set(self, state: State, reason: str) -> None:
        self.state = state
        self.reason = reason

    def _emit(self, cmd: Command) -> None:
        self._commands.append(cmd)
