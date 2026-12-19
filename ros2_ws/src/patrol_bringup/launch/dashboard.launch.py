"""Phase 5: iPad 웹 대시보드 단독 실행.

    ros2 launch patrol_bringup dashboard.launch.py
    → iPad Safari 에서 http://<jetson-ip>:8080
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    pkg = get_package_share_directory('patrol_bringup')
    cfg = os.path.join(pkg, 'config')
    return LaunchDescription([
        DeclareLaunchArgument('dashboard_params', default_value=os.path.join(cfg, 'dashboard_params.yaml')),
        DeclareLaunchArgument('waypoints', default_value=os.path.join(cfg, 'waypoints.yaml')),
        DeclareLaunchArgument('base_frame', default_value='base_footprint'),
        Node(
            package='security_dashboard',
            executable='dashboard_node',
            name='security_dashboard',
            output='screen',
            parameters=[
                LaunchConfiguration('dashboard_params'),
                {'waypoints_file': LaunchConfiguration('waypoints'),
                 'base_frame': LaunchConfiguration('base_frame')},
            ],
        ),
    ])
