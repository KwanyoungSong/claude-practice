"""등록 사용자 얼굴 임베딩 DB. numpy 만 사용 → 개발 PC 에서 테스트 가능.

저장 형식: <db_dir>/<이름>.npy  — (N, 512) float32, 행마다 L2 정규화된 ArcFace 임베딩
사용자당 여러 장을 그대로 보관하고, 비교 시 가장 비슷한 한 장의 유사도를 쓴다
(평균 하나보다 각도·조명 변화에 강함).
"""
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np

_NAME_RE = re.compile(r'^[\w\-가-힣]+$')


def normalize(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def valid_name(name: str) -> bool:
    return bool(_NAME_RE.match(name or ''))


class FaceDB:
    def __init__(self, people: Optional[Dict[str, np.ndarray]] = None):
        self.people: Dict[str, np.ndarray] = {}
        for name, embs in (people or {}).items():
            self.add(name, embs)

    # ------------------------------------------------------------------ 입출력
    @classmethod
    def load(cls, db_dir) -> 'FaceDB':
        db = cls()
        d = Path(db_dir).expanduser()
        if d.is_dir():
            for f in sorted(d.glob('*.npy')):
                db.add(f.stem, np.load(f))
        return db

    def save(self, db_dir, name: Optional[str] = None) -> None:
        d = Path(db_dir).expanduser()
        d.mkdir(parents=True, exist_ok=True)
        for n in ([name] if name else list(self.people)):
            np.save(d / f'{n}.npy', self.people[n])

    @staticmethod
    def remove(db_dir, name: str) -> bool:
        f = Path(db_dir).expanduser() / f'{name}.npy'
        if f.exists():
            f.unlink()
            return True
        return False

    # ------------------------------------------------------------------ 편집
    def add(self, name: str, embeddings: np.ndarray) -> None:
        if not valid_name(name):
            raise ValueError(f'이름은 영문/한글/숫자/_/- 만 가능합니다: {name!r}')
        e = normalize(np.atleast_2d(embeddings))
        if e.shape[0] == 0:
            raise ValueError(f'{name}: 임베딩이 없습니다')
        self.people[name] = e

    def __len__(self):
        return len(self.people)

    def counts(self) -> Dict[str, int]:
        return {n: int(e.shape[0]) for n, e in self.people.items()}

    # ------------------------------------------------------------------ 비교
    def match(self, embedding: np.ndarray) -> Tuple[Optional[str], float]:
        """가장 비슷한 등록자와 코사인 유사도. DB 가 비면 (None, -1.0). 임계값 판단은 호출 측."""
        if not self.people:
            return None, -1.0
        q = normalize(embedding).reshape(-1)
        best_name, best = None, -1.0
        for name, embs in self.people.items():
            s = float(np.max(embs @ q))
            if s > best:
                best_name, best = name, s
        return best_name, best

    def quality_report(self) -> Dict[str, dict]:
        """등록 품질 점검: 본인 사진끼리 유사도(높을수록 좋음), 다른 사람과 최대 유사도(낮을수록 좋음)."""
        report = {}
        names = list(self.people)
        for n in names:
            e = self.people[n]
            if e.shape[0] > 1:
                sim = e @ e.T
                iu = np.triu_indices(e.shape[0], 1)
                intra_mean, intra_min = float(sim[iu].mean()), float(sim[iu].min())
            else:
                intra_mean = intra_min = float('nan')
            others = [float(np.max(e @ self.people[m].T)) for m in names if m != n]
            report[n] = {
                'count': int(e.shape[0]),
                'intra_mean': intra_mean,
                'intra_min': intra_min,
                'max_other': max(others) if others else float('nan'),
            }
        return report
