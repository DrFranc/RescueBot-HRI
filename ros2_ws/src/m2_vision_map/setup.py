from setuptools import setup


package = 'm2_vision_map'

setup(
    name=package,
    version='0.1.0',
    packages=[package],
    data_files=[
        ('share/ament_index/resource_index/packages', [f'resource/{package}']),
        (f'share/{package}', ['package.xml']),
        (f'share/{package}/launch', ['launch/vision.launch.py']),
    ],
    install_requires=['setuptools'],
    entry_points={'console_scripts': ['vision_map = m2_vision_map.node:main']},
)
