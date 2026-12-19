"""Phase 2: 저장된 지도로 위치 추정(AMCL) + 자율주행(Nav2).

먼저 Yahboom bringup(섀시·라이다)을 실행한 뒤 이 launch 를 실행한다.
지도 작성(mapping.launch.py)과 동시에 실행하지 않는다.

    ros2 launch patrol_bringup navigation.launch.py
    ros2 launch patrol_bringup navigation.launch.py map:=/path/to/home.yaml base_frame:=base_link
    ros2 launch patrol_bringup navigation.launch.py use_foxglove:=true
    ros2 launch patrol_bringup navigation.launch.py cmd_vel_out:=/cmd_vel_nav2   # Phase 6: cmd_vel_guard 경유
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import (AnyLaunchDescriptionSource,
                                               PythonLaunchDescriptionSource)
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node, SetRemap
from nav2_common.launch import RewrittenYaml


def generate_launch_description():
    pkg = get_package_share_directory('patrol_bringup')
    nav2_bringup = get_package_share_directory('nav2_bringup')

    map_yaml = LaunchConfiguration('map')
    params_file = LaunchConfiguration('params_file')
    base_frame = LaunchConfiguration('base_frame')
    use_sim_time = LaunchConfiguration('use_sim_time')
    use_rviz = LaunchConfiguration('use_rviz')
    use_foxglove = LaunchConfiguration('use_foxglove')

    args = [
        DeclareLaunchArgument('map', default_value=os.path.join(pkg, 'maps', 'home.yaml'),
                              description='Phase 1 에서 저장한 지도 yaml'),
        DeclareLaunchArgument('params_file',
                              default_value=os.path.join(pkg, 'config', 'nav2_params.yaml')),
        DeclareLaunchArgument('base_frame', default_value='base_footprint',
                              description='로봇 기준 프레임 (Yahboom 설정에 따라 base_link)'),
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        DeclareLaunchArgument('use_rviz', default_value='false'),
        DeclareLaunchArgument('use_foxglove', default_value='false',
                              description='foxglove_bridge 실행 (ws://<jetson-ip>:8765)'),
        DeclareLaunchArgument('cmd_vel_out', default_value='/cmd_vel',
                              description='Nav2 최종 속도 명령 토픽. Phase 6 에서는 /cmd_vel_nav2 (cmd_vel_guard 가 /cmd_vel 로 중계)'),
        DeclareLaunchArgument('use_composition', default_value='False',
                              description='True: 메모리 절약. 단 cmd_vel_out 리맵이 적용되는지 반드시 확인 (docs/phase6_integration.md)'),
    ]

    # 기준 프레임과 Ackermann 행동 트리 경로를 파라미터 파일에 일괄 반영
    configured_params = RewrittenYaml(
        source_file=params_file,
        param_rewrites={
            'robot_base_frame': base_frame,
            'base_frame_id': base_frame,
            'default_nav_to_pose_bt_xml': os.path.join(
                pkg, 'behavior_trees', 'navigate_ackermann.xml'),
        },
        convert_types=True,
    )

    # Humble Nav2: controller/behavior → cmd_vel_nav → velocity_smoother → cmd_vel_smoothed(→ cmd_vel).
    # 런치 전역 리맵은 노드 자체 리맵보다 먼저 적용되므로 velocity_smoother 출력을 cmd_vel_out 으로 보낸다.
    nav2 = GroupAction([
        SetRemap(src='cmd_vel_smoothed', dst=LaunchConfiguration('cmd_vel_out')),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(nav2_bringup, 'launch', 'bringup_launch.py')),
            launch_arguments={
                'map': map_yaml,
                'params_file': configured_params,
                'use_sim_time': use_sim_time,
                'slam': 'False',
                'autostart': 'True',
                'use_composition': LaunchConfiguration('use_composition'),
            }.items(),
        ),
    ])

    rviz = Node(
        package='rviz2',
        executable='rviz2',
        arguments=['-d', os.path.join(nav2_bringup, 'rviz', 'nav2_default_view.rviz')],
        parameters=[{'use_sim_time': use_sim_time}],
        condition=IfCondition(use_rviz),
        output='log',
    )

    actions = args + [nav2, rviz]
    if _has_package('foxglove_bridge'):
        actions.append(IncludeLaunchDescription(
            AnyLaunchDescriptionSource(os.path.join(
                get_package_share_directory('foxglove_bridge'), 'launch',
                'foxglove_bridge_launch.xml')),
            condition=IfCondition(use_foxglove),
        ))
    return LaunchDescription(actions)


def _has_package(name):
    try:
        get_package_share_directory(name)
        return True
    except Exception:
        return False
