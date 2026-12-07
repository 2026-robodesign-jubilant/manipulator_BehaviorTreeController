"""ArUco マーカ（TF: marker_0）の真上 0.25 m に手先を追従させるノード."""

import math

from geometry_msgs.msg import PoseStamped
from moveit.planning import MoveItPy, PlanRequestParameters
import rclpy
from rclpy.node import Node
from scipy.spatial.transform import Rotation
from tf2_ros import TransformException, TransformListener
from tf2_ros.buffer import Buffer


class FollowMarker(Node):

    def __init__(self):
        super().__init__('follow_marker')
        self.declare_parameter('marker_frame', 'marker_0')
        self.declare_parameter('hover_height', 0.25)
        self.marker_frame = self.get_parameter('marker_frame').value
        self.hover_height = self.get_parameter('hover_height').value

        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self, spin_thread=True)

        self.robot = MoveItPy(node_name='follow_marker_moveit')
        self.arm = self.robot.get_planning_component('arm')
        self.params = PlanRequestParameters(self.robot, 'ompl_rrtc')

        # 直前に動いた目標。マーカがほとんど動いていなければ動かない
        self.last_goal = None

        # 起動したらまず home へ
        self.arm.set_start_state_to_current_state()
        self.arm.set_goal_state(configuration_name='home')
        plan = self.arm.plan(single_plan_parameters=self.params)
        if plan:
            self.robot.execute(plan.trajectory, controllers=[])

        self.timer = self.create_timer(1.0, self.on_timer)

    def on_timer(self):
        try:
            tf = self.tf_buffer.lookup_transform('base_link', self.marker_frame, rclpy.time.Time())
        except TransformException:
            self.get_logger().warn('マーカが見えない', throttle_duration_sec=2.0)
            return

        x = tf.transform.translation.x
        y = tf.transform.translation.y
        z = tf.transform.translation.z + self.hover_height
        if self.last_goal is not None and math.dist(self.last_goal, (x, y, z)) < 0.02:
            return

        goal = PoseStamped()
        goal.header.frame_id = 'base_link'
        goal.pose.position.x = x
        goal.pose.position.y = y
        goal.pose.position.z = z
        quat = Rotation.from_euler('xyz', [-180.0, 0.0, -90.0], degrees=True).as_quat()
        goal.pose.orientation.x, goal.pose.orientation.y = quat[0], quat[1]
        goal.pose.orientation.z, goal.pose.orientation.w = quat[2], quat[3]

        self.arm.set_start_state_to_current_state()
        self.arm.set_goal_state(pose_stamped_msg=goal, pose_link='crane_x7_gripper_base_link')
        plan = self.arm.plan(single_plan_parameters=self.params)
        if plan:
            self.robot.execute(plan.trajectory, controllers=[])
            self.last_goal = (x, y, z)


def main(args=None):
    rclpy.init(args=args)
    node = FollowMarker()
    rclpy.spin(node)
    rclpy.shutdown()


if __name__ == '__main__':
    main()
