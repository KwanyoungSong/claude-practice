"""판정·투표 로직 테스트 (ROS/GPU 불필요).

    cd ros2_ws/src/security_vision && python3 -m pytest test -q
"""
from security_vision.decision import (DecisionFilter, FaceMatch, FilterSettings, Label,
                                      Observation, Thresholds, classify_frame)

TH = Thresholds(match_threshold=0.45, unknown_threshold=0.30, min_face_px=40)
PERSON = (0, 0, 200, 400)
BIG = (50, 50, 130, 130)      # 80px 얼굴
SMALL = (50, 50, 70, 70)      # 20px 얼굴


def face(sim, name='song', bbox=BIG):
    return FaceMatch(bbox, name, sim)


# ---------------------------------------------------------------- classify_frame
def test_registered_face():
    o = classify_frame([PERSON], [face(0.6)], TH)
    assert o.label == Label.REGISTERED and o.name == 'song' and o.face_labels == (Label.REGISTERED,)


def test_unknown_face():
    o = classify_frame([PERSON], [face(0.1)], TH)
    assert o.label == Label.UNKNOWN and o.face_labels == (Label.UNKNOWN,)


def test_empty_db_means_unknown():
    assert classify_frame([PERSON], [face(-1.0, name=None)], TH).label == Label.UNKNOWN


def test_ambiguous_similarity_is_not_judged():
    o = classify_frame([PERSON], [face(0.38)], TH)
    assert o.label == Label.NO_FACE and o.face_labels == (Label.NONE,)


def test_small_face_ignored():
    assert classify_frame([PERSON], [face(0.1, bbox=SMALL)], TH).label == Label.NO_FACE


def test_person_without_face():
    assert classify_frame([PERSON], [], TH).label == Label.NO_FACE


def test_nothing():
    assert classify_frame([], [], TH).label == Label.NONE


def test_unknown_wins_over_registered():
    o = classify_frame([PERSON, PERSON], [face(0.7), face(0.1, name='kim')], TH)
    assert o.label == Label.UNKNOWN and o.face_labels == (Label.REGISTERED, Label.UNKNOWN)


def test_best_registered_name():
    o = classify_frame([PERSON], [face(0.5, 'a'), face(0.8, 'b')], TH)
    assert o.name == 'b' and abs(o.score - 0.8) < 1e-9


# ---------------------------------------------------------------- DecisionFilter
U = Observation(Label.UNKNOWN, '', 0.1)
R = Observation(Label.REGISTERED, 'song', 0.7)
N = Observation(Label.NO_FACE)
X = Observation(Label.NONE)


def feed(f, seq, t0=0.0, dt=0.2):
    out = []
    for i, o in enumerate(seq):
        d = f.update(o, t0 + i * dt)
        if d:
            out.append((i, d.label, d.name))
    return out


def test_unknown_needs_votes():
    f = DecisionFilter(FilterSettings(window=5, min_votes=3))
    assert feed(f, [U, X, U, X, U]) == [(4, Label.UNKNOWN, '')]


def test_single_unknown_frame_is_ignored():
    f = DecisionFilter()
    assert feed(f, [U, X, X, X, X, X, X]) == []


def test_unknown_cooldown():
    f = DecisionFilter(FilterSettings(cooldown_sec={Label.UNKNOWN: 20.0}))
    out = feed(f, [U] * 50, dt=0.2)            # 10초 동안 계속 미등록자
    assert [i for i, *_ in out] == [2]          # 한 번만
    out = feed(f, [U] * 3, t0=25.0)             # 쿨다운 후 다시
    assert len(out) == 1


def test_old_frames_do_not_vote():
    f = DecisionFilter(FilterSettings(max_age_sec=3.0))
    f.update(U, 0.0)
    f.update(U, 0.2)
    assert f.update(U, 10.0) is None            # 앞의 두 표는 오래돼서 무효


def test_registered_per_name_cooldown():
    f = DecisionFilter()
    out = feed(f, [R] * 3 + [Observation(Label.REGISTERED, 'kim', 0.6)] * 3)
    assert [(lab, n) for _, lab, n in out] == [(Label.REGISTERED, 'song'), (Label.REGISTERED, 'kim')]


def test_no_face_requires_more_votes():
    f = DecisionFilter(FilterSettings(no_face_min_votes=5))
    assert feed(f, [N] * 4) == []
    assert f.update(N, 1.0).label == Label.NO_FACE


def test_no_face_suppressed_right_after_registered():
    f = DecisionFilter(FilterSettings(registered_grace_sec=15.0))
    feed(f, [R] * 3)
    assert feed(f, [N] * 10, t0=2.0) == []      # 방금 확인된 등록자가 돌아선 것으로 간주
    assert feed(f, [N] * 5, t0=20.0)[0][1] == Label.NO_FACE
