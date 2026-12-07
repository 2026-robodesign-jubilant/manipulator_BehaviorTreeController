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
template のスキル2つ（Python 版）と、外部の変数を登録した bt_executor を起動する.

スキルは template（crane_x7_bt_template_py）のものをそのまま使う。違うのは木と、
bt_executor に外部の変数（pause、stop）を登録していることだけ。

前提: CRANE-X7 のコントローラが動いていること。
キーボード入力は別の端末で:
  ros2 run crane_x7_bt_template_external_py keyboard_input
"""

import os

from ament_index_python.packages import get_package_share_directory
from crane_x7_description.robot_description_loader import RobotDescriptionLoader
from launch import LaunchDescription
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder


def generate_launch_description():
    share = get_package_share_directory('crane_x7_bt_template_external_py')
    template_share = get_package_share_directory('crane_x7_bt_template_py')

    moveit_config = (
        MoveItConfigsBuilder('crane_x7')
        .moveit_cpp(file_path=os.path.join(template_share, 'config', 'moveit_py.yaml'))
        .to_moveit_configs()
    )
    moveit_config.robot_description = {
        'robot_description': RobotDescriptionLoader().load(),
    }

    # スキルは template のもの（変更なし）
    skills = [
        Node(
            package='crane_x7_bt_template_py',
            executable=executable,
            output='screen',
            parameters=[moveit_config.to_dict()],
        )
        for executable in ('pick_and_place_server', 'home_server')
    ]

    bt_executor = Node(
        package='manipulator_bt',
        executable='bt_executor',
        output='screen',
        parameters=[{
            'tree_file': os.path.join(share, 'trees', 'pick_with_pause_stop.xml'),
            # 外部の変数を登録する。topic bt/pause、bt/stop が {pause}、{stop} に入る
            'bool_inputs': ['pause', 'stop'],
        }],
    )

    return LaunchDescription(skills + [bt_executor])
