"""cmd_vel 가드 테스트 (ROS 불필요)."""
from patrol_manager.guard_logic import PAUSE, PUBLISH, RESUME, ZERO, CmdVelGuard, GuardSettings

NAV = (0.2, 0.0, 0.0, 0.0, 0.0, 0.3)
APP = (0.1, 0.0, 0.0, 0.0, 0.0, -0.5)


def echo(g, actions, now):
    """가드가 발행한 메시지가 /cmd_vel 구독으로 되돌아오는 상황 재현."""
    for a in actions:
        if a[0] == PUBLISH:
            assert g.on_cmd_vel(a[1], now) == []


def test_forwards_nav_and_ignores_own_echo():
    g = CmdVelGuard()
    out = g.on_nav(NAV, 0.0)
    assert out == [(PUBLISH, NAV)]
    echo(g, out, 0.01)
    assert g.forwarding and g.foreign_count == 0


def test_app_command_pauses_and_blocks_nav():
    g = CmdVelGuard()
    echo(g, g.on_nav(NAV, 0.0), 0.01)
    assert g.on_cmd_vel(APP, 0.1) == [(PAUSE,)]
    assert g.override and g.on_nav(NAV, 0.2) == []           # Nav2 명령 차단
    assert g.on_cmd_vel(APP, 0.3) == []                       # 계속 조작해도 PAUSE 는 한 번
    assert g.tick(0.9) == []                                  # 앱이 운전 중 — 가드가 0 을 끼워넣지 않음


def test_resume_after_quiet_period():
    g = CmdVelGuard(GuardSettings(resume_after_sec=10))
    g.on_cmd_vel(APP, 0.0)
    assert g.tick(9.9) == []
    assert g.tick(10.0) == [(RESUME,)] and g.forwarding
    assert g.on_nav(NAV, 10.1) == [(PUBLISH, NAV)]


def test_no_auto_resume_when_disabled():
    g = CmdVelGuard(GuardSettings(resume_after_sec=1, auto_resume=False))
    g.on_cmd_vel(APP, 0.0)
    assert g.tick(2.0) == [] and g.forwarding


def test_app_zero_spam_is_ignored():
    g = CmdVelGuard()
    assert g.on_cmd_vel(ZERO, 0.0) == [] and g.forwarding
    g2 = CmdVelGuard(GuardSettings(ignore_zero_foreign=False))
    assert g2.on_cmd_vel(ZERO, 0.0) == [(PAUSE,)]


def test_stale_nav_publishes_single_stop():
    g = CmdVelGuard(GuardSettings(nav_timeout_sec=0.5))
    echo(g, g.on_nav(NAV, 0.0), 0.0)
    assert g.tick(0.4) == []
    out = g.tick(0.6)
    assert out == [(PUBLISH, ZERO)]
    echo(g, out, 0.61)
    assert g.tick(1.0) == []                                  # 한 번만


def test_echo_window_expires():
    g = CmdVelGuard(GuardSettings(echo_window_sec=1.0))
    g.on_nav(NAV, 0.0)
    assert g.on_cmd_vel(NAV, 5.0) == [(PAUSE,)]               # 너무 늦게 온 같은 값 = 외부 메시지


def test_estop():
    g = CmdVelGuard()
    echo(g, g.on_nav(NAV, 0.0), 0.0)
    assert g.set_estop(True, 0.1) == [(PUBLISH, ZERO), (PAUSE,)]
    assert g.on_nav(NAV, 0.2) == [] and not g.forwarding
    assert g.set_estop(True, 0.3) == []
    assert g.set_estop(False, 0.4) == [] and g.forwarding     # 해제해도 순찰 자동 재개 안 함
    g.on_cmd_vel(APP, 1.0)
    assert g.tick(20.0) == [(RESUME,)]


def test_app_during_estop_does_not_pause_again():
    g = CmdVelGuard(GuardSettings(resume_after_sec=1))
    g.set_estop(True, 0.0)
    assert g.on_cmd_vel(APP, 0.1) == []
    assert g.tick(5.0) == []                                  # 비상정지 중이라 재개 안 함


def test_status():
    g = CmdVelGuard()
    g.on_nav(NAV, 0.0)
    st = g.status(1.0)
    assert st['forwarding'] and st['nav_age'] == 1.0 and st['last_foreign_age'] is None
