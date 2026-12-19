"""프레임 판정 + 다중 프레임 투표로 오경보를 줄이는 로직. ROS/GPU 의존성 없음.

1) classify_frame: 한 프레임의 사람·얼굴 결과 → NONE / REGISTERED / UNKNOWN / NO_FACE
   - 얼굴 크기가 min_face_px 미만이면 판정하지 않음 (멀리 있는 얼굴은 오인식이 잦음)
   - 유사도 ≥ match_threshold → REGISTERED
   - 유사도 < unknown_threshold → UNKNOWN
   - 그 사이(애매) → 얼굴 판정 보류, 사람이 있으면 NO_FACE 로 취급
   - 미등록자가 한 명이라도 있으면 UNKNOWN 우선 (등록자와 함께 있어도 경고)
2) DecisionFilter: 최근 window 프레임 중 같은 판정이 min_votes 이상이고
   쿨다운이 지났을 때만 이벤트를 낸다.
"""
from collections import deque
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Deque, Dict, List, Optional, Sequence, Tuple

BBox = Tuple[float, float, float, float]   # x1, y1, x2, y2 (픽셀)


class Label(IntEnum):
    # REGISTERED/UNKNOWN/NO_FACE 값은 security_msgs/SecurityEvent 의 type 과 동일
    REGISTERED = 0
    UNKNOWN = 1
    NO_FACE = 2
    NONE = 255


@dataclass(frozen=True)
class FaceMatch:
    bbox: BBox
    name: Optional[str]     # 가장 비슷한 등록자 (DB 비었으면 None)
    similarity: float


@dataclass(frozen=True)
class Observation:
    label: Label
    name: str = ''
    score: float = 0.0
    face_labels: Tuple[Label, ...] = ()   # 얼굴별 판정 (주석 이미지용, faces 순서와 동일)


@dataclass(frozen=True)
class Decision:
    label: Label
    name: str
    score: float


@dataclass
class Thresholds:
    match_threshold: float = 0.45    # TODO(실측): 등록자 판정 (ArcFace 코사인, 환경에 맞춰 조정)
    unknown_threshold: float = 0.30  # 이 미만이면 확실히 다른 사람
    min_face_px: int = 40            # 얼굴 bbox 짧은 변 최소 픽셀


def face_size(b: BBox) -> float:
    return min(b[2] - b[0], b[3] - b[1])


def classify_frame(persons: Sequence[BBox], faces: Sequence[FaceMatch],
                   th: Thresholds) -> Observation:
    labels: List[Label] = []
    unknown_scores, registered = [], []
    for f in faces:
        if face_size(f.bbox) < th.min_face_px:
            labels.append(Label.NONE)
        elif f.name is not None and f.similarity >= th.match_threshold:
            labels.append(Label.REGISTERED)
            registered.append((f.similarity, f.name))
        elif f.name is None or f.similarity < th.unknown_threshold:
            labels.append(Label.UNKNOWN)
            unknown_scores.append(f.similarity)
        else:
            labels.append(Label.NONE)   # 애매 → 보류
    fl = tuple(labels)
    if unknown_scores:
        return Observation(Label.UNKNOWN, '', min(unknown_scores), fl)
    if registered:
        sim, name = max(registered)
        return Observation(Label.REGISTERED, name, sim, fl)
    if persons or faces:
        return Observation(Label.NO_FACE, '', 0.0, fl)
    return Observation(Label.NONE, '', 0.0, fl)


@dataclass
class FilterSettings:
    window: int = 5                 # 최근 판정 프레임 수
    min_votes: int = 3              # UNKNOWN / REGISTERED 확정에 필요한 표
    no_face_min_votes: int = 5      # NO_FACE 는 더 엄격하게 (얼굴이 잠깐 안 보이는 건 흔함)
    max_age_sec: float = 3.0        # 이보다 오래된 프레임은 투표에서 제외
    registered_grace_sec: float = 15.0   # 등록자 확인 직후 NO_FACE 는 무시 (같은 사람일 가능성)
    cooldown_sec: Dict[Label, float] = field(default_factory=lambda: {
        Label.UNKNOWN: 20.0,        # 미등록자가 계속 보이면 20초마다 재알림 (순찰 관찰 연장용)
        Label.NO_FACE: 30.0,
        Label.REGISTERED: 300.0,    # 이름별
    })


class DecisionFilter:
    def __init__(self, settings: Optional[FilterSettings] = None):
        self.s = settings or FilterSettings()
        self._hist: Deque[Tuple[float, Observation]] = deque(maxlen=self.s.window)
        self._last_emit: Dict[Tuple[Label, str], float] = {}
        self._last_registered: Optional[float] = None

    def update(self, obs: Observation, now: float) -> Optional[Decision]:
        self._hist.append((now, obs))
        recent = [o for t, o in self._hist if now - t <= self.s.max_age_sec]

        unknown = [o for o in recent if o.label == Label.UNKNOWN]
        if len(unknown) >= self.s.min_votes:
            return self._emit(Label.UNKNOWN, '', min(o.score for o in unknown), now)

        by_name: Dict[str, List[Observation]] = {}
        for o in recent:
            if o.label == Label.REGISTERED:
                by_name.setdefault(o.name, []).append(o)
        for name, obs_list in by_name.items():
            if len(obs_list) >= self.s.min_votes:
                self._last_registered = now
                return self._emit(Label.REGISTERED, name, max(o.score for o in obs_list), now)

        no_face = [o for o in recent if o.label == Label.NO_FACE]
        if len(no_face) >= self.s.no_face_min_votes:
            if (self._last_registered is not None
                    and now - self._last_registered <= self.s.registered_grace_sec):
                return None
            return self._emit(Label.NO_FACE, '', 0.0, now)
        return None

    def _emit(self, label: Label, name: str, score: float, now: float) -> Optional[Decision]:
        key = (label, name)
        last = self._last_emit.get(key)
        if last is not None and now - last < self.s.cooldown_sec.get(label, 0.0):
            return None
        self._last_emit[key] = now
        return Decision(label, name, score)
