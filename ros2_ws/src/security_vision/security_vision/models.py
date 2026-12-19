"""모델 래퍼: YOLO 사람 감지(ultralytics, TensorRT 엔진) + InsightFace(SCRFD 검출 + ArcFace 임베딩).

무거운 라이브러리는 생성 시점에 import 한다 (판정 로직 테스트는 이 모듈 없이 가능).
"""
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence, Tuple

import numpy as np

BBox = Tuple[float, float, float, float]


@dataclass(frozen=True)
class Face:
    bbox: BBox
    embedding: np.ndarray   # L2 정규화된 512차원
    det_score: float


class PersonDetector:
    """COCO class 0(person) 만 감지. model_path: .engine(TensorRT, 권장) / .onnx / .pt"""

    def __init__(self, model_path: str, conf: float = 0.5, imgsz: int = 640):
        from ultralytics import YOLO
        path = Path(model_path).expanduser()
        if not path.exists() and path.suffix != '.pt':
            raise FileNotFoundError(
                f'{path} 없음 — docs/phase4_vision.md §2 의 TensorRT 변환을 먼저 하세요')
        self.model = YOLO(str(path) if path.exists() else model_path, task='detect')
        self.conf = conf
        self.imgsz = imgsz

    def __call__(self, bgr: np.ndarray) -> List[Tuple[BBox, float]]:
        r = self.model.predict(bgr, classes=[0], conf=self.conf, imgsz=self.imgsz,
                               verbose=False)[0]
        out = []
        for b in r.boxes:
            x1, y1, x2, y2 = (float(v) for v in b.xyxy[0].tolist())
            out.append(((x1, y1, x2, y2), float(b.conf[0])))
        return out


class FaceEngine:
    """InsightFace FaceAnalysis (detection + recognition 모듈만).

    model_name: buffalo_s(가벼움, 권장) / buffalo_l(정확, 무거움)
    providers: onnxruntime 실행 장치. Jetson 은 CUDAExecutionProvider (없으면 CPU 로 동작)
    """

    def __init__(self, model_name: str = 'buffalo_s', det_size: int = 640,
                 det_thresh: float = 0.5, root: str = '~/.insightface',
                 providers: Sequence[str] = ('CUDAExecutionProvider', 'CPUExecutionProvider')):
        from insightface.app import FaceAnalysis
        self.app = FaceAnalysis(name=model_name, root=str(Path(root).expanduser()),
                                allowed_modules=['detection', 'recognition'],
                                providers=list(providers))
        self.app.prepare(ctx_id=0, det_thresh=det_thresh, det_size=(det_size, det_size))

    def __call__(self, bgr: np.ndarray) -> List[Face]:
        faces = []
        for f in self.app.get(bgr):
            x1, y1, x2, y2 = (float(v) for v in f.bbox)
            faces.append(Face((x1, y1, x2, y2), np.asarray(f.normed_embedding, np.float32),
                              float(f.det_score)))
        return faces

    def largest(self, bgr: np.ndarray):
        """등록용: 이미지에서 가장 큰 얼굴 하나 (없으면 None)."""
        faces = self(bgr)
        if not faces:
            return None
        return max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
