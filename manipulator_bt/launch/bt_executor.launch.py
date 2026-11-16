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

"""XML の木を読み込んで実行する bt_executor を起動する."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    share = get_package_share_directory('manipulator_bt')

    tree_file = DeclareLaunchArgument(
        'tree_file',
        default_value=os.path.join(share, 'trees', 'read_document.xml'),
        description='実行する木の XML')
    params_file = DeclareLaunchArgument(
        'params_file',
        default_value=os.path.join(share, 'config', 'bt_executor.yaml'),
        description='bt_executor のパラメータ')

    bt_executor = Node(
        package='manipulator_bt',
        executable='bt_executor',
        output='screen',
        parameters=[
            LaunchConfiguration('params_file'),
            {'tree_file': LaunchConfiguration('tree_file')},
        ],
    )

    return LaunchDescription([tree_file, params_file, bt_executor])
