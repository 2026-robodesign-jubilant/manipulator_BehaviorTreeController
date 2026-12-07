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
crane_x7_examples_py の pick_and_place を、BT から呼べるスキルにしたもの（Python 版）.

動作の手順は元の例と同じ。違うのは次の2点だけ:
  - main で1回動かす代わりに、goal が来るたびに run() を実行する
  - 手順の区切りごとに取り消されたかを確かめ、止める関数 stop() を用意する
C++ 版は examples/cpp/manipulator_bt_crane_x7/src/pick_and_place_server.cpp。
"""

import math

from geometry_msgs.msg import PoseStamped
from manipulator_bt_py import SkillServer
from moveit.core.robot_state import RobotState
from moveit.planning import MoveItPy, PlanRequestParameters
from moveit_msgs.msg import Constraints, JointConstraint
import rclpy
from rclpy.executors import MultiThreadedExecutor
from scipy.spatial.transform import Rotation


class PickAndPlace:
    # グリッパの開閉角度
    GRIPPER_OPEN = math.radians(60.0)
    GRIPPER_GRASP = math.radians(20.0)

    # アプローチ・退避時の高さ [m]
    LIFTING_HEIGHT = 0.3
    # 掴む位置と置く位置 [m]。手先は真下を向ける（roll -180, yaw -90 [deg]）
    PICK_X, PICK_Y = 0.2, 0.0
    PLACE_X, PLACE_Y = 0.2, 0.2
    GRASP_Z = 0.13

    def __init__(self):
        self.robot = MoveItPy(node_name='pick_and_place_server_py_moveit')
        self.arm = self.robot.get_planning_component('arm')
        self.gripper = self.robot.get_planning_component('gripper')
        self.robot_model = self.robot.get_robot_model()
        self.execution_manager = self.robot.get_trajectory_execution_manager()

        self.arm_params = PlanRequestParameters(self.robot, 'ompl_rrtc')
        self.arm_params.max_velocity_scaling_factor = 1.0
        self.arm_params.max_acceleration_scaling_factor = 1.0
        self.gripper_params = PlanRequestParameters(self.robot, 'ompl_rrtc')

    def run(self, context):
        """1回分のピック＆プレース。取り消されるか失敗したら False."""
        steps = [
            ('グリッパを開く', lambda: self.move_gripper(self.GRIPPER_OPEN)),
            ('物体の上へ', lambda: self.move_arm(self.PICK_X, self.PICK_Y, self.LIFTING_HEIGHT)),
            ('下ろす', lambda: self.move_arm(self.PICK_X, self.PICK_Y, self.GRASP_Z)),
            ('掴む', lambda: self.move_gripper(self.GRIPPER_GRASP)),
            ('持ち上げる', lambda: self.move_arm(self.PICK_X, self.PICK_Y, self.LIFTING_HEIGHT)),
            ('置く位置の上へ', lambda: self.move_arm(self.PLACE_X, self.PLACE_Y, self.LIFTING_HEIGHT)),
            ('下ろす', lambda: self.move_arm(self.PLACE_X, self.PLACE_Y, self.GRASP_Z)),
            ('離す', lambda: self.move_gripper(self.GRIPPER_OPEN)),
            ('持ち上げる', lambda: self.move_arm(self.PLACE_X, self.PLACE_Y, self.LIFTING_HEIGHT)),
        ]
        # 肘が机や自身に突っ込む解を抑える。途中で抜けても必ず外す
        self.set_constraints()
        try:
            for label, step in steps:
                if context.canceled():
                    return False
                context.feedback(label)
                if not step():
                    return False
            return True
        finally:
            # Jazzy の MoveItPy には clear_path_constraints が無いので、空の制約で上書きする
            self.arm.set_path_constraints(Constraints())

    def stop(self):
        """動いている最中のアームとグリッパを止める（取り消し用）."""
        self.execution_manager.stop_execution()

    def move_arm(self, x, y, z):
        goal = PoseStamped()
        goal.header.frame_id = 'crane_x7_mounting_plate_link'
        goal.pose.position.x = x
        goal.pose.position.y = y
        goal.pose.position.z = z
        quat = Rotation.from_euler('xyz', [-180.0, 0.0, -90.0], degrees=True).as_quat()
        goal.pose.orientation.x = quat[0]
        goal.pose.orientation.y = quat[1]
        goal.pose.orientation.z = quat[2]
        goal.pose.orientation.w = quat[3]
        self.arm.set_start_state_to_current_state()
        self.arm.set_goal_state(pose_stamped_msg=goal, pose_link='crane_x7_gripper_base_link')
        return self._plan_and_execute(self.arm, self.arm_params)

    def move_gripper(self, angle):
        state = RobotState(self.robot_model)
        state.set_joint_group_positions('gripper', [angle])
        self.gripper.set_start_state_to_current_state()
        self.gripper.set_goal_state(robot_state=state)
        return self._plan_and_execute(self.gripper, self.gripper_params)

    def set_constraints(self):
        constraints = Constraints()
        constraints.name = 'arm_constraints'
        for joint_name, weight in (
                ('crane_x7_lower_arm_fixed_part_joint', 1.0),
                ('crane_x7_upper_arm_revolute_part_twist_joint', 0.8)):
            joint_constraint = JointConstraint()
            joint_constraint.joint_name = joint_name
            joint_constraint.tolerance_above = math.radians(30)
            joint_constraint.tolerance_below = math.radians(30)
            joint_constraint.weight = weight
            constraints.joint_constraints.append(joint_constraint)
        self.arm.set_path_constraints(constraints)

    def _plan_and_execute(self, component, params):
        plan = component.plan(single_plan_parameters=params)
        if not plan:
            return False
        status = self.robot.execute(plan.trajectory, controllers=[])
        return status.status == 'SUCCEEDED'


def main(args=None):
    rclpy.init(args=args)
    node = rclpy.create_node('pick_and_place_server_py')
    controller = PickAndPlace()
    SkillServer(node, 'pick_and_place', controller.run, controller.stop)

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
