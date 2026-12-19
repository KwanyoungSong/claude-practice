from setuptools import find_packages, setup

package_name = 'patrol_manager'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    description='Patrol state machine using nav2_simple_commander',
    license='MIT',
    entry_points={
        # 노드는 해당 Phase에서 추가: 'node_name = patrol_manager.module:main'
        'console_scripts': [],
    },
)
