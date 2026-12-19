"""Phase 3: Nav2(navigation.launch.py) + 순찰 관리자(patrol_manager).

먼저 Yahboom bringup(섀시·라이다)을 실행한 뒤 이 launch 를 실행한다.

    ros2 launch patrol_bringup patrol.launch.py
    ros2 launch patrol_bringup patrol.launch.py autostart:=true use_foxglove:=true
    ros2 launch patrol_bringup patrol.launch.py nav:=false    # Nav2 를 따로 띄운 경우
    ros2 launch patrol_bringup patrol.launch.py vision:=true  # 얼굴 인식까지 (Phase 4)
    (iPad 대시보드는 기본 실행: http://<jetson-ip>:8080, 끄려면 dashboard:=false)

순찰 시작/정지:
    ros2 service call /patrol/start std_srvs/srv/Trigger
    ros2 service call /patrol/stop std_srvs/srv/Trigger
    ros2 service call /patrol/return_home std_srvs/srv/Trigger
    ros2 topic echo /patrol/status
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    pkg = get_package_share_directory('patrol_bringup')
    cfg = os.path.join(pkg, 'config')

    args = [
        DeclareLaunchArgument('map', default_value=os.path.join(pkg, 'maps', 'home.yaml')),
        DeclareLaunchArgument('base_frame', default_value='base_footprint'),
        DeclareLaunchArgument('use_foxglove', default_value='false'),
        DeclareLaunchArgument('nav', default_value='true',
                              description='Nav2 도 함께 실행 (false: 이미 실행 중인 Nav2 사용)'),
        DeclareLaunchArgument('waypoints', default_value=os.path.join(cfg, 'waypoints.yaml')),
        DeclareLaunchArgument('patrol_params', default_value=os.path.join(cfg, 'patrol_params.yaml')),
        DeclareLaunchArgument('autostart', default_value='false',
                              description='Nav2 준비되면 바로 순찰 시작'),
        DeclareLaunchArgument('vision', default_value='false',
                              description='사람 감지 + 얼굴 인식(security_vision)도 실행 (Phase 4 설치 후 true)'),
        DeclareLaunchArgument('cmd_vel_out', default_value='/cmd_vel',
                              description='Nav2 출력 토픽 (security_patrol.launch.py 는 /cmd_vel_nav2 로 설정)'),
        DeclareLaunchArgument('dashboard', default_value='true',
                              description='iPad 웹 대시보드(security_dashboard) 실행 → http://<jetson-ip>:8080'),
    ]

    dashboard = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg, 'launch', 'dashboard.launch.py')),
        launch_arguments={
            'waypoints': LaunchConfiguration('waypoints'),
            'base_frame': LaunchConfiguration('base_frame'),
        }.items(),
        condition=IfCondition(LaunchConfiguration('dashboard')),
    )

    vision = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg, 'launch', 'vision.launch.py')),
        condition=IfCondition(LaunchConfiguration('vision')),
    )

    navigation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg, 'launch', 'navigation.launch.py')),
        launch_arguments={
            'map': LaunchConfiguration('map'),
            'base_frame': LaunchConfiguration('base_frame'),
            'use_foxglove': LaunchConfiguration('use_foxglove'),
            'cmd_vel_out': LaunchConfiguration('cmd_vel_out'),
        }.items(),
        condition=IfCondition(LaunchConfiguration('nav')),
    )

    patrol = Node(
        package='patrol_manager',
        executable='patrol_manager',
        name='patrol_manager',
        output='screen',
        parameters=[
            LaunchConfiguration('patrol_params'),
            {
                'waypoints_file': LaunchConfiguration('waypoints'),
                'autostart': ParameterValue(LaunchConfiguration('autostart'), value_type=bool),
            },
        ],
    )

    return LaunchDescription(args + [navigation, patrol, vision, dashboard])
