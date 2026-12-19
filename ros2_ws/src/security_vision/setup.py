from setuptools import find_packages, setup

package_name = 'security_vision'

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
    description='Person detection (YOLO TensorRT) and face recognition (SCRFD + ArcFace)',
    license='MIT',
    entry_points={
        'console_scripts': [
            'vision_node = security_vision.vision_node:main',
        ],
    },
)
