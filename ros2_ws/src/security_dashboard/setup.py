from setuptools import find_packages, setup

package_name = 'security_dashboard'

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
    description='FastAPI + WebSocket web dashboard for iPad',
    license='MIT',
    entry_points={
        # 노드는 해당 Phase에서 추가: 'node_name = security_dashboard.module:main'
        'console_scripts': [],
    },
)
