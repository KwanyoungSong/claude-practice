from setuptools import find_packages, setup

package_name = 'security_dashboard'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    package_data={package_name: ['static/*']},   # index.html, app.js, style.css
    include_package_data=True,
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    tests_require=['pytest'],
    zip_safe=True,
    description='FastAPI + WebSocket web dashboard for iPad',
    license='MIT',
    entry_points={
        'console_scripts': [
            'dashboard_node = security_dashboard.main:main',
            'dashboard_demo = security_dashboard.demo:main',
        ],
    },
)
