import numpy as np
import pytest

from security_vision.face_db import FaceDB, normalize

rng = np.random.default_rng(0)


def jitter(shape, scale=0.3):
    """벡터 노름이 약 scale 인 노이즈 (차원 수에 무관)."""
    d = shape[-1]
    return scale * rng.standard_normal(shape) / np.sqrt(d)


def person(center, n=5):
    return normalize(center + jitter((n, center.size)))


def test_match_picks_right_person(tmp_path):
    a, b = normalize(rng.standard_normal(512)), normalize(rng.standard_normal(512))
    db = FaceDB({'alice': person(a), 'bob': person(b)})
    name, sim = db.match(a + jitter((512,)))
    assert name == 'alice' and sim > 0.8
    _, sim_stranger = db.match(rng.standard_normal(512))
    assert sim_stranger < 0.3


def test_save_load_remove(tmp_path):
    a = normalize(rng.standard_normal(512))
    FaceDB({'alice': person(a)}).save(tmp_path)
    db = FaceDB.load(tmp_path)
    assert db.counts() == {'alice': 5}
    assert FaceDB.remove(tmp_path, 'alice') and len(FaceDB.load(tmp_path)) == 0


def test_empty_db():
    assert FaceDB().match(np.ones(512)) == (None, -1.0)
    assert len(FaceDB.load('/nonexistent/dir')) == 0


def test_invalid_name_rejected():
    with pytest.raises(ValueError):
        FaceDB({'../evil': np.ones((1, 512))})


def test_korean_name_allowed():
    assert 'kwan_영' in FaceDB({'kwan_영': np.ones((1, 512))}).people


def test_quality_report():
    a, b = normalize(rng.standard_normal(512)), normalize(rng.standard_normal(512))
    rep = FaceDB({'alice': person(a), 'bob': person(b)}).quality_report()
    assert rep['alice']['intra_min'] > 0.8 and rep['alice']['max_other'] < 0.3
