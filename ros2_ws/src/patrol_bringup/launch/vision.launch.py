"""Phase 4: 사람 감지 + 얼굴 인식 노드 단독 실행.

먼저 Yahboom 카메라 launch 를 실행한 뒤:

    ros2 launch patrol_bringup vision.launch.py
    ros2 launch patrol_bringup vision.launch.py image_topic:=/camera/image_raw/compressed

결과 확인:
    ros2 topic echo /security/event
    ros2 topic echo /security/vision_status
    Foxglove Image 패널 → /security/annotated/compressed
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def _vision_node(context):
    overrides = {}
    topic = LaunchConfiguration('image_topic').perform(context)
    if topic:
        overrides['image_topic'] = topic
    return [Node(
        package='security_vision',
        executable='vision_node',
        name='security_vision',
        output='screen',
        parameters=[LaunchConfiguration('vision_params').perform(context), overrides],
    )]


def generate_launch_description():
    pkg = get_package_share_directory('patrol_bringup')
    return LaunchDescription([
        DeclareLaunchArgument('vision_params',
                              default_value=os.path.join(pkg, 'config', 'vision_params.yaml')),
        DeclareLaunchArgument('image_topic', default_value='',
                              description='비우면 vision_params.yaml 의 값 사용'),
        OpaqueFunction(function=_vision_node),
    ])
