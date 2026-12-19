"""cmd_vel 가드 로직 (ROS 의존성 없음).

배선
    Nav2 ──► /cmd_vel_nav2 ──► [가드] ──► /cmd_vel ──► Yahboom 드라이버
    Yahboom 앱 ─────────────────────────► /cmd_vel   (앱 토픽은 바꿀 수 없다고 가정)

가드는 /cmd_vel 도 구독해서, 자기가 보낸 메시지가 아닌 것(= 앱 조작)이 오면
  1) Nav2 명령 전달을 멈추고  2) 순찰을 일시정지(pause)한다.
앱 조작이 resume_after_sec 동안 없으면 전달을 재개하고 순찰도 재개(resume)한다.

추가 안전장치
  - Nav2 명령이 nav_timeout_sec 넘게 끊기면 정지 명령(0) 한 번 발행 (Nav2 죽었을 때 계속 달리는 것 방지)
  - 비상정지(estop): 즉시 0 발행 + 전달 중단 + 순찰 일시정지. 해제해도 순찰은 자동 재개하지 않음
"""
from collections import deque
from dataclasses import dataclass
from typing import Deque, List, Tuple

Vel = Tuple[float, float, float, float, float, float]   # linear xyz, angular xyz
ZERO: Vel = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

PUBLISH, PAUSE, RESUME = 'publish', 'pause', 'resume'
Action = Tuple   # (PUBLISH, vel) | (PAUSE,) | (RESUME,)


@dataclass
class GuardSettings:
    resume_after_sec: float = 10.0   # 앱 조작이 멈춘 뒤 이 시간이 지나면 순찰 재개
    auto_resume: bool = True
    ignore_zero_foreign: bool = True  # 앱이 손 떼고 있을 때 0 을 계속 보내는 경우 무시
    nav_timeout_sec: float = 0.5
    echo_window_sec: float = 1.0     # 자기 메시지가 /cmd_vel 로 되돌아오는 것을 알아보는 시간


def is_zero(v: Vel, eps: float = 1e-4) -> bool:
    return all(abs(x) < eps for x in v)


class CmdVelGuard:
    def __init__(self, settings: GuardSettings = None):
        self.s = settings or GuardSettings()
        self.override = False
        self.estop = False
        self._paused_by_guard = False
        self._last_foreign = None
        self._last_nav = None
        self._moving = False
        self._sent: Deque[Tuple[float, Vel]] = deque(maxlen=64)
        self.foreign_count = 0

    @property
    def forwarding(self) -> bool:
        return not (self.override or self.estop)

    # ------------------------------------------------------------------ 입력
    def on_nav(self, vel: Vel, now: float) -> List[Action]:
        self._last_nav = now
        if not self.forwarding:
            return []
        return [self._publish(vel, now)]

    def on_cmd_vel(self, vel: Vel, now: float) -> List[Action]:
        if self._is_own(vel, now):
            return []
        if self.s.ignore_zero_foreign and is_zero(vel):
            return []
        self.foreign_count += 1
        self._last_foreign = now
        if self.override:
            return []
        self.override = True
        self._moving = False            # 이제 앱이 운전함 — 가드가 0 을 보내 방해하지 않음
        if self.estop:
            return []
        self._paused_by_guard = True
        return [(PAUSE,)]

    def tick(self, now: float) -> List[Action]:
        actions: List[Action] = []
        if self.override and now - self._last_foreign >= self.s.resume_after_sec:
            self.override = False
            if self._paused_by_guard and self.s.auto_resume and not self.estop:
                actions.append((RESUME,))
            self._paused_by_guard = False
        if (self.forwarding and self._moving and self._last_nav is not None
                and now - self._last_nav > self.s.nav_timeout_sec):
            actions.append(self._publish(ZERO, now))   # Nav2 명령 끊김 → 정지
        return actions

    def set_estop(self, on: bool, now: float) -> List[Action]:
        if on == self.estop:
            return []
        self.estop = on
        if on:
            self._paused_by_guard = False   # 비상정지 해제 후 자동 재개 안 함
            return [self._publish(ZERO, now), (PAUSE,)]
        return []

    def status(self, now: float) -> dict:
        return {
            'forwarding': self.forwarding,
            'override': self.override,
            'estop': self.estop,
            'foreign_count': self.foreign_count,
            'last_foreign_age': None if self._last_foreign is None else round(now - self._last_foreign, 1),
            'nav_age': None if self._last_nav is None else round(now - self._last_nav, 1),
        }

    # ------------------------------------------------------------------ 내부
    def _publish(self, vel: Vel, now: float) -> Action:
        self._sent.append((now, vel))
        self._moving = not is_zero(vel)
        return (PUBLISH, vel)

    def _is_own(self, vel: Vel, now: float) -> bool:
        while self._sent and now - self._sent[0][0] > self.s.echo_window_sec:
            self._sent.popleft()
        for i, (_, v) in enumerate(self._sent):
            if v == vel:
                del self._sent[i]
                return True
        return False
