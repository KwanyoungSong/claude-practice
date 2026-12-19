#!/usr/bin/env python3
"""등록 사용자 얼굴 관리 (Jetson 에서 실행, security_vision 빌드·source 후).

    # 1) 로봇 카메라로 촬영 (권장: 실제 순찰 때와 같은 카메라·조명)
    python3 tools/enroll_faces.py capture --name song --count 30
    # 또는 휴대폰 사진을 ~/.patrol/faces_raw/<이름>/ 에 복사

    # 2) 임베딩 생성 → ~/.patrol/faces_db/<이름>.npy, 품질 리포트 출력
    python3 tools/enroll_faces.py build                # 전원
    python3 tools/enroll_faces.py build --name song    # 한 명만

    # 3) 확인·삭제
    python3 tools/enroll_faces.py list
    python3 tools/enroll_faces.py remove --name song

실행 중인 security_vision 에 반영: ros2 service call /security/reload_faces std_srvs/srv/Trigger
얼굴 사진·DB 는 저장소 밖(~/.patrol)에 두며 Git 에 올리지 않는다.
"""
import argparse
import math
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'ros2_ws/src/security_vision'))
from security_vision.face_db import FaceDB, valid_name  # noqa: E402

RAW = Path('~/.patrol/faces_raw').expanduser()
DB = Path('~/.patrol/faces_db').expanduser()
IMG_EXT = {'.jpg', '.jpeg', '.png', '.bmp'}


def cmd_capture(a):
    import cv2
    import rclpy
    from cv_bridge import CvBridge
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import CompressedImage, Image

    out = Path(a.raw).expanduser() / a.name
    out.mkdir(parents=True, exist_ok=True)
    compressed = a.topic.endswith('/compressed')
    bridge = CvBridge()
    rclpy.init()
    node = Node('enroll_capture')
    latest = {}

    def cb(msg):
        latest['msg'] = msg
    node.create_subscription(CompressedImage if compressed else Image, a.topic, cb,
                             qos_profile_sensor_data)

    print(f'{a.topic} 에서 {a.count}장 촬영 → {out}')
    print('카메라 앞 0.5~1.5m 에서 정면 → 좌우 → 위아래로 천천히 고개를 돌려 주세요. 3초 후 시작')
    t_end = time.time() + 3
    while time.time() < t_end:
        rclpy.spin_once(node, timeout_sec=0.1)
    saved = 0
    next_t = time.time()
    while saved < a.count:
        rclpy.spin_once(node, timeout_sec=0.1)
        if 'msg' not in latest or time.time() < next_t:
            continue
        msg = latest.pop('msg')
        img = (cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR) if compressed
               else bridge.imgmsg_to_cv2(msg, 'bgr8'))
        cv2.imwrite(str(out / f'{time.strftime("%Y%m%d_%H%M%S")}_{saved:03d}.jpg'), img)
        saved += 1
        next_t = time.time() + a.interval
        print(f'  {saved}/{a.count}', end='\r')
    print(f'\n완료. 다음: python3 tools/enroll_faces.py build --name {a.name}')
    node.destroy_node()
    rclpy.try_shutdown()


def cmd_build(a):
    import cv2
    from security_vision.models import FaceEngine

    raw = Path(a.raw).expanduser()
    people = [raw / a.name] if a.name else sorted(p for p in raw.iterdir() if p.is_dir())
    if not people or not people[0].is_dir():
        sys.exit(f'{raw} 에 사람별 폴더가 없습니다 (예: {raw}/song/*.jpg)')
    engine = FaceEngine(a.model)
    db = FaceDB.load(a.db)
    for d in people:
        if not valid_name(d.name):
            print(f'[건너뜀] 폴더 이름 {d.name!r}: 영문/한글/숫자/_/- 만 가능')
            continue
        embs, skipped = [], 0
        for f in sorted(x for x in d.iterdir() if x.suffix.lower() in IMG_EXT):
            img = cv2.imread(str(f))
            face = engine.largest(img) if img is not None else None
            if face is None or min(face.bbox[2] - face.bbox[0], face.bbox[3] - face.bbox[1]) < a.min_face_px:
                skipped += 1
                continue
            embs.append(face.embedding)
        if len(embs) < a.min_images:
            print(f'[실패] {d.name}: 쓸 수 있는 사진 {len(embs)}장 (최소 {a.min_images}장, 건너뜀 {skipped})')
            continue
        db.add(d.name, np.stack(embs))
        db.save(a.db, d.name)
        print(f'[등록] {d.name}: {len(embs)}장 사용, {skipped}장 제외')
    report_quality(db)


def report_quality(db):
    rep = db.quality_report()
    if not rep:
        return
    print('\n품질 리포트 (코사인 유사도)')
    print(f'{"이름":<12}{"장수":>5}{"본인평균":>10}{"본인최저":>10}{"타인최대":>10}')
    for n, r in rep.items():
        f = lambda v: '   -' if math.isnan(v) else f'{v:.2f}'  # noqa: E731
        print(f'{n:<12}{r["count"]:>5}{f(r["intra_mean"]):>10}{f(r["intra_min"]):>10}{f(r["max_other"]):>10}')
    print('\n해석: 본인최저가 match_threshold(기본 0.45)보다 충분히 높고, 타인최대가 그보다 낮아야 한다.')
    print('      본인최저가 낮으면 흐리거나 옆모습이 심한 사진을 지우고 다시 build.')


def cmd_list(a):
    db = FaceDB.load(a.db)
    if not len(db):
        print(f'{a.db} 에 등록된 사용자가 없습니다.')
        return
    for n, c in db.counts().items():
        print(f'{n}: {c}장')
    report_quality(db)


def cmd_remove(a):
    print('삭제했습니다.' if FaceDB.remove(a.db, a.name) else f'{a.name} 이(가) 없습니다.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--db', default=str(DB))
    ap.add_argument('--raw', default=str(RAW))
    sub = ap.add_subparsers(dest='cmd', required=True)

    c = sub.add_parser('capture', help='로봇 카메라로 얼굴 촬영')
    c.add_argument('--name', required=True)
    c.add_argument('--topic', default='/camera/color/image_raw')
    c.add_argument('--count', type=int, default=30)
    c.add_argument('--interval', type=float, default=0.5)

    b = sub.add_parser('build', help='사진 → 임베딩 DB')
    b.add_argument('--name')
    b.add_argument('--model', default='buffalo_s')
    b.add_argument('--min-face-px', type=int, default=60)
    b.add_argument('--min-images', type=int, default=5)

    sub.add_parser('list', help='등록 사용자·품질 보기')
    r = sub.add_parser('remove', help='사용자 삭제')
    r.add_argument('--name', required=True)

    a = ap.parse_args()
    if getattr(a, 'name', None) and not valid_name(a.name):
        sys.exit('이름은 영문/한글/숫자/_/- 만 가능합니다 (대시보드 표시용으로 영문 권장)')
    {'capture': cmd_capture, 'build': cmd_build, 'list': cmd_list, 'remove': cmd_remove}[a.cmd](a)


if __name__ == '__main__':
    main()
