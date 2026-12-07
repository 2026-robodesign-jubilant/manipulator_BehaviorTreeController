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
実機なしで試す: 模擬ハードウェアの CRANE-X7、Python のスキル、bt_executor を起動する.

  ros2 launch crane_x7_bt_template_py sim.launch.py
  ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: pick}"

demo.launch.py と同時に起動しないこと（controller_manager が衝突する）。
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, TimerAction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    share = get_package_share_directory('crane_x7_bt_template_py')
    args = [
        DeclareLaunchArgument(
            'initial_mode', default_value='home',
            description='起動直後の {mode}（pick / home）'),
        DeclareLaunchArgument(
            'bt_launch_file',
            default_value=os.path.join(share, 'launch', 'bt.launch.py'),
            description=(
                'スキルと bt_executor を起動する launch。'
                'template_use_external はここに自分の bt.launch.py を渡す')),
        DeclareLaunchArgument(
            'bt_delay', default_value='8.0',
            description=(
                'スキルと bt_executor の起動を遅らせる時間 [s]。'
                'コントローラの準備前に動かすと最初の動作が失敗する')),
    ]

    # 模擬ハードウェア（robot_state_publisher + controller_manager）
    mock_control = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            get_package_share_directory('crane_x7_control'),
            '/launch/crane_x7_control.launch.py']),
        launch_arguments={'use_mock_components': 'true'}.items(),
    )

    skills_and_bt = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(LaunchConfiguration('bt_launch_file')),
        launch_arguments={
            'initial_mode': LaunchConfiguration('initial_mode')}.items(),
    )

    return LaunchDescription(args + [
        mock_control,
        TimerAction(period=LaunchConfiguration('bt_delay'), actions=[skills_and_bt]),
    ])
