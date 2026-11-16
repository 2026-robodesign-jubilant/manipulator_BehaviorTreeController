from glob import glob
import os

from setuptools import find_packages, setup

package_name = 'manipulator_bt_mocks'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'),
            glob(os.path.join('launch', '*launch.[pxy][yma]*'))),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='YamamotoSoya',
    maintainer_email='arukahole137@gmail.com',
    description='Mock skill servers to run manipulator_bt trees without a robot',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'mock_skills = manipulator_bt_mocks.mock_skills:main',
        ],
    },
)
