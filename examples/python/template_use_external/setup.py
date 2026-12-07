from glob import glob
import os

from setuptools import find_packages, setup

package_name = 'crane_x7_bt_template_external_py'

setup(
    name=package_name,
    version='0.2.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
        (os.path.join('share', package_name, 'trees'), glob('trees/*.xml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='YamamotoSoya',
    maintainer_email='arukahole137@gmail.com',
    description='BT example that stops pick and place by keyboard input (Python)',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'keyboard_input = crane_x7_bt_template_external_py.keyboard_input:main',
        ],
    },
)
