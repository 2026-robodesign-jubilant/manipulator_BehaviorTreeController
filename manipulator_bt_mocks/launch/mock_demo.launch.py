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

"""偽のスキルサーバと bt_executor を一緒に起動し、ロボット無しで木を試す."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    bt_share = get_package_share_directory('manipulator_bt')

    tree_file = DeclareLaunchArgument(
        'tree_file',
        default_value=os.path.join(bt_share, 'trees', 'read_document.xml'),
        description='実行する木の XML')

    mock_skills = Node(
        package='manipulator_bt_mocks',
        executable='mock_skills',
        output='screen',
    )
    bt_executor = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(bt_share, 'launch', 'bt_executor.launch.py')),
        launch_arguments={'tree_file': LaunchConfiguration('tree_file')}.items(),
    )

    return LaunchDescription([tree_file, mock_skills, bt_executor])
