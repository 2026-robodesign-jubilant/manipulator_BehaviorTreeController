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
アームを SRDF の名前つき姿勢 home へ戻すスキル（Python 版）.

いちばん短いスキルの例として、run と stop だけを書いている。
C++ 版は examples/cpp/manipulator_bt_crane_x7/src/home_server.cpp。
"""

from manipulator_bt_py import SkillServer
from moveit.planning import MoveItPy, PlanRequestParameters
import rclpy
from rclpy.executors import MultiThreadedExecutor


def main(args=None):
    rclpy.init(args=args)
    node = rclpy.create_node('home_server_py')

    robot = MoveItPy(node_name='home_server_py_moveit')
    arm = robot.get_planning_component('arm')
    params = PlanRequestParameters(robot, 'ompl_rrtc')
    params.max_velocity_scaling_factor = 1.0
    params.max_acceleration_scaling_factor = 1.0
    execution_manager = robot.get_trajectory_execution_manager()

    def run(context):
        context.feedback('home へ移動')
        arm.set_start_state_to_current_state()
        arm.set_goal_state(configuration_name='home')
        plan = arm.plan(single_plan_parameters=params)
        # 計画は途中で止められないので、計画のあとに取り消しを確かめる
        if not plan or context.canceled():
            return False
        status = robot.execute(plan.trajectory, controllers=[])
        return status.status == 'SUCCEEDED'

    def stop():
        execution_manager.stop_execution()

    SkillServer(node, 'home', run, stop)

    # 動作中も取り消しを受け付けるため、複数スレッドで回す
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
