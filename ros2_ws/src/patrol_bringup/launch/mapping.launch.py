"""Phase 1: slam_toolbox 로 지도 작성.

먼저 Yahboom bringup(섀시·라이다)을 실행한 뒤 이 launch 를 실행한다.

    ros2 launch patrol_bringup mapping.launch.py
    ros2 launch patrol_bringup mapping.launch.py base_frame:=base_link scan_topic:=/scan
    ros2 launch patrol_bringup mapping.launch.py use_foxglove:=true   # Mac Foxglove 로 확인
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import AnyLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    pkg = get_package_share_directory('patrol_bringup')
    default_params = os.path.join(pkg, 'config', 'slam_toolbox_mapping.yaml')

    params_file = LaunchConfiguration('params_file')
    base_frame = LaunchConfiguration('base_frame')
    scan_topic = LaunchConfiguration('scan_topic')
    use_sim_time = LaunchConfiguration('use_sim_time')
    use_rviz = LaunchConfiguration('use_rviz')
    use_foxglove = LaunchConfiguration('use_foxglove')

    args = [
        DeclareLaunchArgument('params_file', default_value=default_params,
                              description='slam_toolbox 파라미터 파일'),
        DeclareLaunchArgument('base_frame', default_value='base_footprint',
                              description='로봇 기준 프레임 (Yahboom 설정에 따라 base_link)'),
        DeclareLaunchArgument('scan_topic', default_value='/scan',
                              description='라이다 LaserScan 토픽'),
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        DeclareLaunchArgument('use_rviz', default_value='false',
                              description='Jetson 에서 RViz 실행 (모니터 연결 시)'),
        DeclareLaunchArgument('use_foxglove', default_value='false',
                              description='foxglove_bridge 실행 (ws://<jetson-ip>:8765)'),
    ]

    slam = Node(
        package='slam_toolbox',
        executable='async_slam_toolbox_node',
        name='slam_toolbox',
        output='screen',
        parameters=[
            params_file,
            {
                'base_frame': base_frame,
                'scan_topic': scan_topic,
                'use_sim_time': use_sim_time,
            },
        ],
    )

    rviz = Node(
        package='rviz2',
        executable='rviz2',
        arguments=['-d', os.path.join(
            get_package_share_directory('nav2_bringup'), 'rviz', 'nav2_default_view.rviz')],
        parameters=[{'use_sim_time': use_sim_time}],
        condition=IfCondition(use_rviz),
        output='log',
    )

    foxglove = IncludeLaunchDescription(
        AnyLaunchDescriptionSource(os.path.join(
            get_package_share_directory('foxglove_bridge'), 'launch',
            'foxglove_bridge_launch.xml')),
        condition=IfCondition(use_foxglove),
    ) if _has_package('foxglove_bridge') else None

    actions = args + [slam, rviz]
    if foxglove is not None:
        actions.append(foxglove)
    return LaunchDescription(actions)


def _has_package(name):
    try:
        get_package_share_directory(name)
        return True
    except Exception:
        return False
