# Phase 4 사람 감지 + 얼굴 인식 가이드 (security_vision)

## 1. 구성
```
카메라 ─► YOLOv8n(TensorRT) 사람 감지 ─(사람 있을 때만)─► InsightFace SCRFD 얼굴 검출 + ArcFace 임베딩
        ─► 등록 DB 비교 ─► 프레임 판정 ─► 5프레임 중 3표 투표 + 쿨다운 ─► /security/event
```
- 계획서의 `person_detector` + `face_recognizer` 를 **한 노드**(`security_vision`)로 합쳤다. 같은 프레임을 두 번 전달하지 않아 지연·메모리가 줄어든다.
- 모든 처리는 Jetson 로컬. 얼굴 사진·DB·스냅샷은 `~/.patrol/` (저장소 밖)에 저장한다.

| 파일 | 역할 |
|---|---|
| `security_vision/decision.py` | 프레임 판정 + 투표·쿨다운 (ROS/GPU 없음, 테스트 있음) |
| `security_vision/face_db.py` | 등록 얼굴 임베딩 저장·비교 (numpy, 테스트 있음) |
| `security_vision/models.py` | YOLO·InsightFace 래퍼 |
| `security_vision/vision_node.py` | ROS 노드 (이벤트·주석 영상·상태·서비스) |
| `patrol_bringup/config/vision_params.yaml` | 토픽·모델·임계값·쿨다운 |
| `patrol_bringup/launch/vision.launch.py` | 단독 실행 (`patrol.launch.py vision:=true` 로 함께 실행 가능) |
| `tools/enroll_faces.py` | 얼굴 촬영·등록·삭제·품질 확인 |

### 판정 규칙
| 프레임 판정 | 조건 | 이벤트 조건 | 순찰 반응 (Phase 3) |
|---|---|---|---|
| `UNKNOWN` | 얼굴 ≥ 40px 이고 유사도 < 0.30 (DB 가 비어 있어도) | 최근 5프레임 중 3 + 20초 쿨다운 | 정지·30초 관찰 |
| `REGISTERED` | 얼굴 ≥ 40px 이고 유사도 ≥ 0.45 | 같은 이름 3표 + 이름별 5분 쿨다운 | 얼굴 미확인 관찰 중이면 바로 재개 |
| `NO_FACE` | 사람은 있으나 얼굴이 없거나·작거나·애매(0.30~0.45) | 5표 + 30초 쿨다운, 등록자 확인 후 15초간 무시 | 정지·10초 재확인 |

- 미등록자와 등록자가 함께 보이면 **UNKNOWN 우선**
- 스냅샷은 UNKNOWN·NO_FACE 이벤트만 저장 (등록자는 저장하지 않음), 7일 후 자동 삭제
- 계획서의 "쿨다운 60초" 대신 UNKNOWN 은 20초로 했다. 미등록자가 계속 보이는 동안 순찰 관찰(30초)이 끊기지 않게 하려는 것이다. 알람 중복은 Phase 5 대시보드에서 묶어서 보여준다.

## 2. Jetson 설치 (최초 1회)
> 버전 조합이 까다로운 단계다. 막히면 오류 메시지를 그대로 알려주세요.
> Yahboom 도커 컨테이너를 쓰면 아래는 컨테이너 안에서 한다.

```bash
sudo apt install -y python3-pip python3-dev build-essential ros-humble-cv-bridge
python3 -m pip install --upgrade pip

# (1) numpy 1.x 고정 — ROS Humble 의 cv_bridge 는 numpy 2 와 호환되지 않음
python3 -m pip install "numpy<2"

# (2) PyTorch / torchvision: JetPack 버전에 맞는 Jetson 전용 휠을 설치
#     Ultralytics 공식 문서 "NVIDIA Jetson" 가이드의 JetPack 6 항목을 따른다
python3 -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # True 여야 함

# (3) Ultralytics (YOLO)
python3 -m pip install ultralytics "numpy<2"

# (4) onnxruntime-gpu: JetPack 6 용 휠 (Ultralytics Jetson 가이드 또는 jetson-ai-lab 배포처)
python3 -c "import onnxruntime as ort; print(ort.get_available_providers())"     # CUDAExecutionProvider 포함 확인

# (5) InsightFace
python3 -m pip install insightface "numpy<2"
```

### YOLO → TensorRT 엔진 변환
엔진은 **실행할 Jetson 에서 직접** 만들어야 한다 (TensorRT 버전에 묶임).
```bash
mkdir -p ~/.patrol/models && cd ~/.patrol/models
yolo export model=yolov8n.pt format=engine half=True imgsz=640 device=0   # 수 분 걸림
ls ~/.patrol/models/yolov8n.engine
```

### 빌드
```bash
cd ~/claude-practice/ros2_ws
colcon build --symlink-install --packages-select security_msgs security_vision patrol_bringup
source install/setup.bash
```

## 3. 카메라 토픽 확인 (TODO)
```bash
ros2 topic list | grep -i image
ros2 topic hz /camera/color/image_raw
```
`vision_params.yaml` 의 `image_topic` 을 실제 토픽으로 바꾼다. 압축 토픽(`.../compressed`)을 쓰면 Wi-Fi·CPU 부담이 줄어든다.

## 4. 얼굴 등록
```bash
# 등록할 사람마다 (이름은 영문 권장 — 영상 위 글자가 영문만 표시됨)
python3 tools/enroll_faces.py capture --name song --count 30 --topic /camera/color/image_raw
python3 tools/enroll_faces.py build --name song
python3 tools/enroll_faces.py list        # 품질 리포트
```
- 촬영: 카메라 앞 0.5~1.5m, 정면 → 좌우 30° → 위아래, 평소 조명. 안경을 쓰고 벗는 사람은 둘 다
- 리포트에서 **본인최저**가 0.45 보다 충분히 높고, **타인최대**가 0.45 보다 낮으면 양호
- 실행 중인 노드에 반영: `ros2 service call /security/reload_faces std_srvs/srv/Trigger`
- 삭제: `python3 tools/enroll_faces.py remove --name song`

## 5. 실행과 임계값 조정
```bash
ros2 launch patrol_bringup vision.launch.py
ros2 topic echo /security/event
ros2 topic echo /security/vision_status          # fps, latency_ms 확인 (목표 5fps)
```
Foxglove Image 패널에서 `/security/annotated/compressed` 를 열면 얼굴 위에 이름과 유사도가 표시된다.
- 초록 = 등록자, 빨강 = 미등록자, 회색 = 판정 보류·작은 얼굴, 주황 = 사람 박스

조정 순서
1. 등록자가 1m, 2m, 3m 거리에서 정면·측면으로 섰을 때 화면의 유사도를 기록
2. `match_threshold` 를 등록자가 **정면 2m** 에서 꾸준히 넘는 값으로 (보통 0.40~0.50)
3. 등록하지 않은 사람(가족·친구 협조)의 유사도가 `unknown_threshold` 아래인지 확인
4. 오경보가 많으면: `unknown_threshold` 를 낮추거나, `vote_min` 을 4로, `min_face_px` 를 50으로
5. 멀리서도 잡고 싶으면: `min_face_px` 를 30으로 (대신 오경보 증가)

## 6. 테스트 (완료 기준)
### 개발 PC
```bash
cd ros2_ws/src/security_vision && python3 -m pytest test -q
```
### 로봇 — 조명 좋은 조건에서 기록
| 시나리오 | 횟수 | 기준 |
|---|---|---|
| 등록자가 카메라 앞을 지나감 (정면·측면·거리 다양) | 20 | UNKNOWN 이벤트 ≤ 1회 |
| 미등록자가 카메라 앞을 지나감 | 10 | UNKNOWN 이벤트 ≥ 9회 |
| 뒷모습만 보임 | 5 | NO_FACE (UNKNOWN 아님) |
| 등록자 + 미등록자 동시 | 5 | UNKNOWN |
| 어두운 조명 (참고용) | 5 | 결과만 기록 |

순찰과 함께: `ros2 launch patrol_bringup patrol.launch.py vision:=true` → 미등록자 등장 시 로봇이 정지(INVESTIGATING)하는지 확인

## 7. 성능·문제 해결
| 증상 | 조치 |
|---|---|
| `cv_bridge` 에서 numpy 오류 | `pip install "numpy<2"` 다시 (다른 패키지가 numpy 2 로 올렸을 수 있음) |
| fps 가 3 미만 | `process_fps: 3.0`, `face_det_size: 480`, `yolo_imgsz: 480`, 엔진(.engine) 사용 여부 확인 |
| onnxruntime 이 CPU 로만 동작 | Jetson 전용 onnxruntime-gpu 휠 재설치, `get_available_providers()` 확인 |
| 메모리 부족 (Nav2 와 동시 실행) | `jtop` 으로 확인, `face_model: buffalo_s` 유지, 스왑 8GB 확보 |
| 첫 실행이 오래 걸림 | InsightFace 모델 다운로드(~/.insightface) 와 엔진 로딩 — 두 번째부터 빠름 |

## 8. 개인정보
- 얼굴 원본(`~/.patrol/faces_raw`), DB(`~/.patrol/faces_db`), 스냅샷(`~/.patrol/snapshots`)은 저장소 밖에 있고 `.gitignore` 에도 등록됨
- 등록이 끝나면 원본 사진은 지워도 된다 (`build` 를 다시 하려면 필요)
- 집에 있을 때 인식을 끄려면: `ros2 service call /security/set_enabled std_srvs/srv/SetBool "{data: false}"`
