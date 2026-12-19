"""Phase 6: 전체 시스템 한 번에 실행 (systemd 자동 시작도 이 launch 를 사용).

    로봇 드라이버 ─► [cmd_vel_guard] ◄─ Nav2(/cmd_vel_nav2) ◄─ patrol_manager ◄─ security_vision
                       ▲ Yahboom 앱(/cmd_vel) 감지 → 순찰 일시정지          security_dashboard(iPad)
                                                                            system_monitor, rosbag

    # Yahboom bringup 을 따로 실행하는 경우
    ros2 launch patrol_bringup security_patrol.launch.py
    # Yahboom 드라이버·카메라 launch 도 함께 — 아래 이름은 예시일 뿐, 실제 이름은 Phase 0 에서 확인
    ros2 launch patrol_bringup security_patrol.launch.py \\
        robot_launch:=yahboomcar_bringup/yahboomcar_bringup_R2_launch.py \\
        camera_launch:=astra_camera/astro_pro_plus.launch.xml
    # 옵션: vision:=false dashboard:=false guard:=false record:=true autostart:=true
"""
import os
import time
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription,
                            LogInfo, OpaqueFunction)
from launch.conditions import IfCondition
from launch.launch_description_sources import (AnyLaunchDescriptionSource,
                                               PythonLaunchDescriptionSource)
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

BAG_TOPICS = [
    '/patrol/status', '/security/event', '/security/vision_status', '/system/status',
    '/cmd_vel', '/cmd_vel_nav2', '/cmd_vel_guard/status', '/amcl_pose', '/plan',
    '/odom', '/scan', '/tf', '/tf_static',
]


def _external(context, arg):
    """'패키지/launch파일' 형식 인자 → IncludeLaunchDescription (비어 있으면 생략)."""
    spec = LaunchConfiguration(arg).perform(context).strip()
    if not spec:
        return []
    pkg, _, file = spec.partition('/')
    if not file:
        raise RuntimeError(f'{arg} 형식: 패키지/launch파일 (받은 값: {spec!r})')
    path = os.path.join(get_package_share_directory(pkg), 'launch', file)
    return [LogInfo(msg=f'[{arg}] {path}'),
            IncludeLaunchDescription(AnyLaunchDescriptionSource(path))]


def _main(context):
    pkg = get_package_share_directory('patrol_bringup')
    cfg = os.path.join(pkg, 'config')
    lc = lambda n: LaunchConfiguration(n).perform(context)  # noqa: E731
    guard_on = lc('guard').lower() == 'true'

    actions = _external(context, 'robot_launch') + _external(context, 'camera_launch')
    actions.append(IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg, 'launch', 'patrol.launch.py')),
        launch_arguments={
            'map': lc('map'), 'base_frame': lc('base_frame'), 'use_foxglove': lc('use_foxglove'),
            'autostart': lc('autostart'), 'vision': lc('vision'), 'dashboard': lc('dashboard'),
            'cmd_vel_out': '/cmd_vel_nav2' if guard_on else '/cmd_vel',
        }.items()))
    system_params = os.path.join(cfg, 'system_params.yaml')
    if guard_on:
        actions.append(Node(package='patrol_manager', executable='cmd_vel_guard', name='cmd_vel_guard',
                            output='screen', parameters=[system_params]))
    actions.append(Node(package='patrol_manager', executable='system_monitor', name='system_monitor',
                        output='screen', parameters=[system_params],
                        condition=IfCondition(LaunchConfiguration('monitor'))))
    if lc('record').lower() == 'true':
        bag_dir = Path('~/.patrol/bags').expanduser()
        bag_dir.mkdir(parents=True, exist_ok=True)
        out = bag_dir / time.strftime('patrol_%Y%m%d_%H%M%S')
        actions.append(ExecuteProcess(
            cmd=['ros2', 'bag', 'record', '-o', str(out), '--max-bag-duration', '600'] + BAG_TOPICS,
            output='log'))
        actions.append(LogInfo(msg=f'rosbag 기록: {out} (영상 제외, 10분 단위 분할)'))
    return actions


def generate_launch_description():
    pkg = get_package_share_directory('patrol_bringup')
    return LaunchDescription([
        DeclareLaunchArgument('robot_launch', default_value='',
                              description='Yahboom 드라이버·라이다 launch "패키지/파일" (비우면 따로 실행)'),
        DeclareLaunchArgument('camera_launch', default_value='',
                              description='카메라 launch "패키지/파일" (비우면 따로 실행)'),
        DeclareLaunchArgument('map', default_value=os.path.join(pkg, 'maps', 'home.yaml')),
        DeclareLaunchArgument('base_frame', default_value='base_footprint'),
        DeclareLaunchArgument('use_foxglove', default_value='false'),
        DeclareLaunchArgument('autostart', default_value='false', description='Nav2 준비되면 순찰 시작'),
        DeclareLaunchArgument('vision', default_value='true'),
        DeclareLaunchArgument('dashboard', default_value='true'),
        DeclareLaunchArgument('guard', default_value='true',
                              description='cmd_vel_guard 사용 (Yahboom 앱 조작 시 순찰 일시정지)'),
        DeclareLaunchArgument('monitor', default_value='true'),
        DeclareLaunchArgument('record', default_value='false', description='rosbag 기록 (~/.patrol/bags)'),
        OpaqueFunction(function=_main),
    ])
