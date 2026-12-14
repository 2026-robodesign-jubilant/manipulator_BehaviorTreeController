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
C++ 版は examples/cpp/template/src/pick_and_place_server.cpp。
"""

import math

from geometry_msgs.msg import PoseStamped
from manipulator_bt_py import MoveGroupClient, SkillServer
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
        # 計画・実行は move_group に頼む（C++ の MoveGroupInterface にあたる）
        self.move_group = MoveGroupClient('pick_and_place_server_py_move_group')
        # 肘が机や自身に突っ込む解を抑える。アームを動かすたびに計画のリクエストに入れる
        self.arm_constraints = self.make_constraints()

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
        for label, step in steps:
            if context.canceled():
                return False
            context.feedback(label)
            if not step():
                return False
        return True

    def stop(self):
        """動いている最中のアームやグリッパを止める（取り消し用）."""
        self.move_group.stop()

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
        return self.move_group.move_to_pose(
            'arm', 'crane_x7_gripper_base_link', goal, self.arm_constraints)

    def move_gripper(self, angle):
        return self.move_group.move_to_joints(
            'gripper', {'crane_x7_gripper_finger_a_joint': angle})

    @staticmethod
    def make_constraints():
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
        return constraints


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
