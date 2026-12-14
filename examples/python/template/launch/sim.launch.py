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
実機なしで試す: 模擬ハードウェアの CRANE-X7、move_group、Python のスキル、bt_executor を起動する.

  ros2 launch crane_x7_bt_template_py sim.launch.py
  ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: pick}"

demo.launch.py と同時に起動しないこと（controller_manager が衝突する）。
"""

import os

from ament_index_python.packages import get_package_share_directory
from crane_x7_description.robot_description_loader import RobotDescriptionLoader
from launch import LaunchDescription, LaunchDescriptionSource
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, TimerAction
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from moveit_configs_utils import MoveItConfigsBuilder
from moveit_configs_utils.launches import (
    generate_move_group_launch, generate_moveit_rviz_launch,
    generate_static_virtual_joint_tfs_launch)


def generate_launch_description():
    share = get_package_share_directory('crane_x7_bt_template_py')
    args = [
        DeclareLaunchArgument(
            'use_rviz', default_value='true', description='RViz を出すか'),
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
            'bt_delay', default_value='10.0',
            description=(
                'スキルと bt_executor の起動を遅らせる時間 [s]。'
                'move_group の準備前に起動すると最初の動作が失敗する')),
    ]

    # 模擬ハードウェア（robot_state_publisher + controller_manager）
    mock_control = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            get_package_share_directory('crane_x7_control'),
            '/launch/crane_x7_control.launch.py']),
        launch_arguments={'use_mock_components': 'true'}.items(),
    )

    # move_group（crane_x7_moveit_config の run_move_group.launch.py と同じ組み立て）
    description_loader = RobotDescriptionLoader()
    description_loader.use_mock_components = 'true'
    moveit_config = (
        MoveItConfigsBuilder('crane_x7')
        .planning_scene_monitor(
            publish_robot_description=False,
            publish_robot_description_semantic=True)
        .planning_pipelines(pipelines=['ompl'])
        .to_moveit_configs()
    )
    moveit_config.robot_description = {
        'robot_description': description_loader.load()}
    move_group = IncludeLaunchDescription(
        LaunchDescriptionSource(generate_move_group_launch(moveit_config)))
    virtual_joint_tfs = IncludeLaunchDescription(
        LaunchDescriptionSource(generate_static_virtual_joint_tfs_launch(moveit_config)))
    rviz = IncludeLaunchDescription(
        LaunchDescriptionSource(generate_moveit_rviz_launch(moveit_config)),
        condition=IfCondition(LaunchConfiguration('use_rviz')))

    skills_and_bt = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(LaunchConfiguration('bt_launch_file')),
        launch_arguments={
            'initial_mode': LaunchConfiguration('initial_mode')}.items(),
    )

    return LaunchDescription(args + [
        mock_control,
        move_group,
        virtual_joint_tfs,
        rviz,
        TimerAction(period=LaunchConfiguration('bt_delay'), actions=[skills_and_bt]),
    ])
