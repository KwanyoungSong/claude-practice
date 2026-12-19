# 보안 이벤트 (face_recognizer → patrol_manager, security_dashboard)
uint8 TYPE_REGISTERED = 0   # 등록 사용자 확인
uint8 TYPE_UNKNOWN = 1      # 얼굴은 보였지만 미등록 → 경고
uint8 TYPE_NO_FACE = 2      # 사람은 있으나 얼굴 미확인 → 재확인 필요

builtin_interfaces/Time stamp
uint8 type
string person_name                # 등록 사용자 이름 (TYPE_REGISTERED 일 때)
float32 confidence                # 코사인 유사도 또는 감지 신뢰도
geometry_msgs/PoseStamped robot_pose  # 감지 시점 로봇 위치 (map 좌표)
string snapshot_path              # 저장된 스냅샷 파일 경로
