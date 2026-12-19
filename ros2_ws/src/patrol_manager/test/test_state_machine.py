"""순찰 상태머신 단위 테스트 (ROS 불필요).

    cd ros2_ws/src/patrol_manager && python3 -m pytest test -q
"""
import textwrap

import pytest

from patrol_manager.state_machine import (EventType, Navigate, PatrolStateMachine, Settings,
                                          State)
from patrol_manager.waypoints import Waypoint, PatrolConfig, load_config


def make_sm(n=3, loop=True, max_retries=1, schedule=0.0, **settings):
    wps = [Waypoint(f'w{i}', float(i), 0.0) for i in range(n)]
    cfg = PatrolConfig(waypoints=wps, home=wps[0], dwell_sec=5.0, loop=loop,
                       max_retries=max_retries, schedule_interval_min=schedule)
    return PatrolStateMachine(cfg, Settings(**settings))


def targets(cmds):
    return [c.target.name if isinstance(c, Navigate) else 'CANCEL' for c in cmds]


def arrive_and_dwell(sm, now):
    sm.on_nav_result(True, now)
    assert sm.state == State.DWELLING
    sm.tick(now + 5.0)


def test_full_loop_patrol():
    sm = make_sm()
    ok, _ = sm.start(0)
    assert ok and sm.state == State.NAVIGATING
    assert targets(sm.pop_commands()) == ['w0']
    arrive_and_dwell(sm, 1)
    assert targets(sm.pop_commands()) == ['w1']
    arrive_and_dwell(sm, 10)
    assert targets(sm.pop_commands()) == ['w2']
    arrive_and_dwell(sm, 20)
    assert targets(sm.pop_commands()) == ['w0'] and sm.round == 2


def test_dwell_waits_until_time():
    sm = make_sm()
    sm.start(0); sm.pop_commands()
    sm.on_nav_result(True, 1)
    sm.tick(5.9)
    assert sm.state == State.DWELLING and sm.pop_commands() == []
    sm.tick(6.0)
    assert sm.state == State.NAVIGATING


def test_single_round_returns_home():
    sm = make_sm(n=2, loop=False)
    sm.start(0); sm.pop_commands()
    arrive_and_dwell(sm, 1); sm.pop_commands()
    arrive_and_dwell(sm, 10)
    assert sm.state == State.RETURNING and targets(sm.pop_commands()) == ['w0']
    sm.on_nav_result(True, 20)
    assert sm.state == State.IDLE and sm.reason == 'round_complete'


def test_retry_then_skip():
    sm = make_sm(max_retries=1)
    sm.start(0); sm.pop_commands()
    sm.on_nav_result(False, 1)
    assert targets(sm.pop_commands()) == ['w0'] and sm.retries == 1
    sm.on_nav_result(False, 2)
    assert targets(sm.pop_commands()) == ['w1'] and 'skipped:w0' in sm.reason


def test_all_waypoints_failing_stops_patrol():
    sm = make_sm(n=2, max_retries=0)
    sm.start(0); sm.pop_commands()
    sm.on_nav_result(False, 1)          # w0 실패 → w1
    sm.on_nav_result(False, 2)          # w1 실패 → 한 바퀴 전부 실패
    assert sm.state == State.IDLE and sm.reason == 'all_waypoints_failed'


def test_unknown_person_interrupts_and_resumes_same_waypoint():
    sm = make_sm(unknown_hold_sec=30)
    sm.start(0); sm.pop_commands()
    arrive_and_dwell(sm, 1); sm.pop_commands()      # w1 로 이동 중
    sm.on_event(EventType.UNKNOWN, 10)
    assert sm.state == State.INVESTIGATING and targets(sm.pop_commands()) == ['CANCEL']
    sm.on_nav_result(False, 10.5)                    # 취소된 주행의 결과는 무시
    assert sm.state == State.INVESTIGATING
    sm.tick(39)
    assert sm.state == State.INVESTIGATING
    sm.tick(40)
    assert sm.state == State.NAVIGATING and targets(sm.pop_commands()) == ['w1']


def test_repeated_detection_extends_investigation():
    sm = make_sm(unknown_hold_sec=30, no_face_hold_sec=10)
    sm.start(0); sm.pop_commands()
    sm.on_event(EventType.NO_FACE, 0)
    sm.on_event(EventType.UNKNOWN, 5)                # 관찰 중 미등록자 → 35초까지 연장
    sm.tick(20)
    assert sm.state == State.INVESTIGATING and 'UNKNOWN' in sm.reason
    sm.tick(35)
    assert sm.state == State.NAVIGATING


def test_registered_person_ends_no_face_investigation_early():
    sm = make_sm(no_face_hold_sec=10)
    sm.start(0); sm.pop_commands()
    sm.on_event(EventType.NO_FACE, 0)
    sm.on_event(EventType.REGISTERED, 2, 'song')
    sm.tick(2)
    assert sm.state == State.NAVIGATING and sm.last_event == 'REGISTERED:song'


def test_registered_does_not_end_unknown_investigation():
    sm = make_sm(unknown_hold_sec=30)
    sm.start(0); sm.pop_commands()
    sm.on_event(EventType.UNKNOWN, 0)
    sm.on_event(EventType.REGISTERED, 2)
    sm.tick(3)
    assert sm.state == State.INVESTIGATING


def test_events_ignored_when_idle():
    sm = make_sm()
    sm.on_event(EventType.UNKNOWN, 0)
    assert sm.state == State.IDLE and sm.pop_commands() == []


def test_low_battery_returns_home_after_hold():
    sm = make_sm(low_voltage=10.5, low_battery_hold_sec=15)
    sm.start(0); sm.pop_commands()
    sm.on_battery(10.2, 1)
    sm.tick(10)
    assert sm.state == State.NAVIGATING              # 아직 15초 안 됨
    sm.on_battery(10.2, 16)
    sm.tick(16)
    assert sm.state == State.RETURNING and sm.reason == 'low_battery'
    assert targets(sm.pop_commands()) == ['CANCEL', 'w0']
    sm.on_nav_result(True, 30)
    assert sm.state == State.IDLE and sm.reason == 'low_battery'
    ok, _ = sm.start(31)
    assert not ok                                    # 저전압 상태에서는 시작 거부


def test_voltage_dip_recovers_without_return():
    sm = make_sm(low_voltage=10.5, low_battery_hold_sec=15)
    sm.start(0); sm.pop_commands()
    sm.on_battery(10.2, 1)
    sm.on_battery(11.8, 5)                           # 순간 강하 후 회복
    sm.tick(30)
    assert sm.state == State.NAVIGATING


def test_stop_cancels_and_idles():
    sm = make_sm()
    sm.start(0); sm.pop_commands()
    ok, _ = sm.stop()
    assert ok and sm.state == State.IDLE and targets(sm.pop_commands()) == ['CANCEL']
    ok, _ = sm.stop()
    assert not ok


def test_schedule_restarts_after_interval():
    sm = make_sm(n=1, loop=False, schedule=1.0)      # 1분마다
    sm.start(0); sm.pop_commands()
    arrive_and_dwell(sm, 1); sm.pop_commands()       # 마지막 지점 → 복귀
    sm.on_nav_result(True, 10)
    assert sm.state == State.IDLE
    sm.tick(59)
    assert sm.state == State.IDLE
    sm.tick(60)
    assert sm.state == State.NAVIGATING and sm.round == 2


def test_load_config(tmp_path):
    f = tmp_path / 'wp.yaml'
    f.write_text(textwrap.dedent('''
        patrol:
          dwell_sec: 3
          loop: false
          home: {x: 0.5, y: 0.5}
          waypoints:
            - {name: a, x: 1, y: 2, yaw: 1.57}
            - {x: 3, y: 4, dwell_sec: 10}
    '''))
    cfg = load_config(f)
    assert [w.name for w in cfg.waypoints] == ['a', 'wp1']
    assert cfg.home.name == 'home' and cfg.home.x == 0.5
    assert cfg.dwell_for(cfg.waypoints[0]) == 3 and cfg.dwell_for(cfg.waypoints[1]) == 10
    assert cfg.loop is False


def test_load_config_errors(tmp_path):
    f = tmp_path / 'bad.yaml'
    f.write_text('patrol:\n  waypoints: []\n')
    with pytest.raises(ValueError):
        load_config(f)
    f.write_text('patrol:\n  waypoints:\n    - {x: 1}\n')
    with pytest.raises(ValueError):
        load_config(f)


# ---------------------------------------------------------------- pause / resume (Phase 6)
def test_pause_and_resume_same_waypoint():
    sm = make_sm()
    sm.start(0); sm.pop_commands()
    arrive_and_dwell(sm, 1); sm.pop_commands()      # w1 로 이동 중
    ok, _ = sm.pause('manual_override')
    assert ok and sm.state == State.PAUSED and targets(sm.pop_commands()) == ['CANCEL']
    sm.on_nav_result(False, 5)                       # 취소된 주행 결과 무시
    sm.on_event(EventType.UNKNOWN, 6)                # 일시정지 중 이벤트 무시
    assert sm.state == State.PAUSED and sm.reason == 'manual_override'
    ok, _ = sm.resume()
    assert ok and sm.state == State.NAVIGATING and targets(sm.pop_commands()) == ['w1']


def test_pause_while_returning_resumes_return():
    sm = make_sm(low_voltage=10.5, low_battery_hold_sec=0)
    sm.start(0); sm.pop_commands()
    sm.on_battery(10.0, 1); sm.tick(1); sm.pop_commands()
    assert sm.state == State.RETURNING
    sm.pause(); sm.pop_commands()
    sm.resume()
    assert sm.state == State.RETURNING and sm.reason == 'low_battery'
    assert targets(sm.pop_commands()) == ['w0']


def test_no_auto_return_while_paused():
    sm = make_sm(low_voltage=10.5, low_battery_hold_sec=0)
    sm.start(0); sm.pop_commands()
    sm.pause(); sm.pop_commands()
    sm.on_battery(10.0, 1); sm.tick(2)
    assert sm.state == State.PAUSED and sm.pop_commands() == []


def test_pause_resume_invalid_states():
    sm = make_sm()
    assert not sm.pause()[0] and not sm.resume()[0]
    sm.start(0); sm.pause()
    assert not sm.pause()[0]
    assert sm.stop()[0] and sm.state == State.IDLE   # 일시정지 중 정지 가능
