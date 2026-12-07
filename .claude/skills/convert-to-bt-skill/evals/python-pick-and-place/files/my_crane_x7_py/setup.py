from setuptools import find_packages, setup

package_name = 'my_crane_x7_py'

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
    maintainer='student',
    maintainer_email='student@example.com',
    description='CRANE-X7 pick and place',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'pick_and_place = my_crane_x7_py.pick_and_place:main',
        ],
    },
)
