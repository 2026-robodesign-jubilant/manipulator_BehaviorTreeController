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
実機なしで試す: template の sim.launch.py に、この例の bt.launch.py を渡して起動する.

  ros2 launch crane_x7_bt_template_external_py sim.launch.py
  ros2 run crane_x7_bt_template_external_py keyboard_input   # 別の端末で
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource


def generate_launch_description():
    share = get_package_share_directory('crane_x7_bt_template_external_py')
    template_share = get_package_share_directory('crane_x7_bt_template_py')

    sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(template_share, 'launch', 'sim.launch.py')),
        launch_arguments={
            'bt_launch_file': os.path.join(share, 'launch', 'bt.launch.py'),
        }.items(),
    )

    return LaunchDescription([sim])
