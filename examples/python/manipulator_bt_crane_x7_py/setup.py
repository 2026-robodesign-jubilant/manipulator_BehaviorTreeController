from glob import glob
import os

from setuptools import find_packages, setup

package_name = 'manipulator_bt_crane_x7_py'

setup(
    name=package_name,
    version='0.2.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
        (os.path.join('share', package_name, 'trees'), glob('trees/*.xml')),
        (os.path.join('share', package_name, 'config'), glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='YamamotoSoya',
    maintainer_email='arukahole137@gmail.com',
    description='Minimal BT example switching CRANE-X7 pick and place and home (Python)',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'pick_and_place_server = manipulator_bt_crane_x7_py.pick_and_place:main',
            'home_server = manipulator_bt_crane_x7_py.home:main',
        ],
    },
)
