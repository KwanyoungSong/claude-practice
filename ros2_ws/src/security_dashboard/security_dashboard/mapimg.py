"""OccupancyGrid → PNG 변환 (numpy + 표준 zlib, OpenCV 불필요). 앱 아이콘 생성도 여기서."""
import struct
import zlib

import numpy as np


def encode_png(img: np.ndarray) -> bytes:
    """uint8 (H, W) 흑백 또는 (H, W, 3) RGB 배열 → PNG 바이트."""
    img = np.ascontiguousarray(img, dtype=np.uint8)
    if img.ndim == 2:
        color_type, channels = 0, 1
    elif img.ndim == 3 and img.shape[2] == 3:
        color_type, channels = 2, 3
    else:
        raise ValueError(f'지원하지 않는 배열 모양: {img.shape}')
    h, w = img.shape[:2]
    raw = np.zeros((h, 1 + w * channels), np.uint8)   # 각 행 앞에 필터 바이트 0
    raw[:, 1:] = img.reshape(h, w * channels)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack('>I', len(data)) + tag + data
                + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack('>IIBBBBB', w, h, 8, color_type, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
            + chunk(b'IDAT', zlib.compress(raw.tobytes(), 6)) + chunk(b'IEND', b''))


def occupancy_to_image(data, width: int, height: int) -> np.ndarray:
    """OccupancyGrid.data (행 0 = 지도 아래쪽) → 화면용 흑백 이미지 (행 0 = 위쪽).

    -1(미탐색) = 회색, 0(빈 곳) = 흰색, 100(벽) = 검정, 그 사이는 비례.
    """
    grid = np.asarray(data, dtype=np.int16).reshape(height, width)
    img = np.full((height, width), 205, np.uint8)
    known = grid >= 0
    img[known] = (255 - np.clip(grid[known], 0, 100) * 255 // 100).astype(np.uint8)
    return np.flipud(img)


def map_meta(width: int, height: int, resolution: float, origin_x: float, origin_y: float,
             version: int) -> dict:
    """브라우저에서 월드 좌표 → 픽셀: px = (x - origin_x)/res, py = height - (y - origin_y)/res"""
    return {'width': width, 'height': height, 'resolution': resolution,
            'origin_x': origin_x, 'origin_y': origin_y, 'version': version}


def make_icon(size: int = 180) -> bytes:
    """홈 화면 아이콘: 남색 배경 + 빨간 원 + 흰 테두리."""
    yy, xx = np.mgrid[0:size, 0:size]
    c = (size - 1) / 2
    r = np.hypot(xx - c, yy - c)
    img = np.zeros((size, size, 3), np.uint8)
    img[:] = (24, 32, 56)
    img[(r < size * 0.36) & (r >= size * 0.30)] = (240, 240, 240)
    img[r < size * 0.22] = (230, 57, 70)
    return encode_png(img)
