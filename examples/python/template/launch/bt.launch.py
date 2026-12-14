# Copyright 2026 YamamotoSoya
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Python のスキル2つと bt_executor を起動する.

前提: CRANE-X7 と move_group が動いていること（C++ 版と同じ）。
  実機:     ros2 launch crane_x7_examples demo.launch.py port_name:=/dev/ttyUSB0
  実機なし: このパッケージの sim.launch.py を使う（これも中から起動する）

スキルは計画・実行を move_group に頼む（manipulator_bt_py の MoveGroupClient）。
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    share = get_package_share_directory('crane_x7_bt_template_py')
    args = [
        DeclareLaunchArgument(
            'tree_file',
            default_value=os.path.join(share, 'trees', 'pick_and_home.xml'),
            description='実行する木の XML'),
        DeclareLaunchArgument(
            'initial_mode', default_value='home',
            description='起動直後の {mode}（pick / home）'),
    ]

    skills = [
        Node(
            package='crane_x7_bt_template_py',
            executable=executable,
            output='screen',
        )
        for executable in ('pick_and_place_server', 'home_server')
    ]

    bt_executor = Node(
        package='manipulator_bt',
        executable='bt_executor',
        output='screen',
        parameters=[{
            'tree_file': LaunchConfiguration('tree_file'),
            'initial_mode': LaunchConfiguration('initial_mode'),
        }],
    )

    return LaunchDescription(args + skills + [bt_executor])
