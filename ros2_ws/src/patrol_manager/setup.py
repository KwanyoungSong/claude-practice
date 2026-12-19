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
    tests_require=['pytest'],
    zip_safe=True,
    description='Patrol state machine driving Nav2 NavigateToPose',
    license='MIT',
    entry_points={
        'console_scripts': [
            'patrol_manager = patrol_manager.patrol_node:main',
            'cmd_vel_guard = patrol_manager.cmd_vel_guard:main',
            'system_monitor = patrol_manager.system_monitor:main',
        ],
    },
)
