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
move_group に「ここへ動かして」と頼むための小さなクライアント（Python 版の MoveGroupInterface）.

アームの経路の計画・実行は、move_group（1 つ）にまとめて頼む。周りの状況（障害物・手に
持っている物）と MoveIt の設定を、全スキルで共有するため。C++ は MoveIt の
MoveGroupInterface を使い、Python はこのクラスを使う。

    move_group = MoveGroupClient('home_server_move_group')
    move_group.move_to_named('arm', 'home')                       # SRDF の名前つき姿勢
    move_group.move_to_joints('gripper', {'crane_x7_gripper_finger_a_joint': 0.5})
    move_group.move_to_pose('arm', 'crane_x7_gripper_base_link', pose_stamped)
    move_group.stop()                                              # 動いている最中なら止める

動かす関数は、最後まで動けたら True、計画できない・実行に失敗した・止められたら False。
終わるまで待つ（その間も stop() は別のスレッドから呼べる）。

使う move_group の口:
    /move_action                  計画して実行する（MoveGroup アクション。MoveGroupInterface::move() と同じ）
    /trajectory_execution_event   stop を送ると実行中の軌道が止まる（MoveGroupInterface::stop() と同じ）
    /robot_description_semantic   SRDF（名前つき姿勢の関節角を読む）
"""

import threading
import xml.etree.ElementTree as ET

from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import (
    BoundingVolume, Constraints, JointConstraint, MotionPlanRequest, MoveItErrorCodes,
    OrientationConstraint, PlanningOptions, PositionConstraint)
import rclpy
from rclpy.action import ActionClient
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.qos import DurabilityPolicy, QoSProfile
from shape_msgs.msg import SolidPrimitive
from std_msgs.msg import String


class MoveGroupClient:
    """move_group の MoveGroup アクションで、計画して実行する."""

    # ポーズ目標の許容誤差（MoveIt の constructGoalConstraints の既定と同じ）[m]・[rad]
    POSITION_TOLERANCE = 1e-3
    ORIENTATION_TOLERANCE = 1e-2
    # 関節角目標の許容誤差 [rad]
    JOINT_TOLERANCE = 1e-3
    # move_group のサーバが見つかるまで待つ時間 [s]
    SERVER_TIMEOUT = 10.0

    def __init__(self, node_name, planning_time=1.0, velocity_scale=1.0,
                 acceleration_scale=1.0, pipeline='ompl',
                 planner_id='RRTConnectkConfigDefault'):
        """
        move_group と話すためのノード（node_name）を作り、専用のスレッドで回す.

        スキルのノードとは別のノードにするので、スキル側の executor の作りに関係なく、
        動かす関数の中で move_group の返事を待てる。
        """
        self.planning_time = planning_time
        self.velocity_scale = velocity_scale
        self.acceleration_scale = acceleration_scale
        self.pipeline = pipeline
        self.planner_id = planner_id

        self._node = rclpy.create_node(node_name)
        self._logger = self._node.get_logger()
        group = ReentrantCallbackGroup()
        self._client = ActionClient(
            self._node, MoveGroup, '/move_action', callback_group=group)
        self._stop_publisher = self._node.create_publisher(
            String, '/trajectory_execution_event', 1)
        # move_group は SRDF を出し続ける（後から購読しても受け取れる QoS）
        self._srdf = None
        self._srdf_received = threading.Event()
        self._node.create_subscription(
            String, '/robot_description_semantic', self._on_srdf,
            QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
            callback_group=group)

        self._lock = threading.Lock()
        self._goal_handle = None    # 送っている goal（stop() で取り消す）

        self._executor = MultiThreadedExecutor()
        self._executor.add_node(self._node)
        threading.Thread(target=self._spin, daemon=True).start()

    def _spin(self):
        try:
            self._executor.spin()
        except ExternalShutdownException:
            pass

    def _on_srdf(self, msg):
        self._srdf = msg.data
        self._srdf_received.set()

    # --- 動かす ---

    def move_to_named(self, group, name, path_constraints=None):
        """SRDF の名前つき姿勢（home など）へ動かす."""
        positions = self.named_pose(group, name)
        if positions is None:
            self._logger.error(f'名前つき姿勢 {name}（group {group}）が SRDF に無い')
            return False
        return self.move_to_joints(group, positions, path_constraints)

    def move_to_joints(self, group, positions, path_constraints=None):
        """関節名 → 角度 [rad] の辞書の姿勢へ動かす."""
        goal = Constraints()
        for name, position in positions.items():
            goal.joint_constraints.append(JointConstraint(
                joint_name=name, position=float(position),
                tolerance_above=self.JOINT_TOLERANCE,
                tolerance_below=self.JOINT_TOLERANCE, weight=1.0))
        return self.move(group, goal, path_constraints)

    def move_to_pose(self, group, link, pose_stamped, path_constraints=None):
        """リンク link を、pose_stamped（位置と向き）に合わせる."""
        sphere = SolidPrimitive(
            type=SolidPrimitive.SPHERE, dimensions=[self.POSITION_TOLERANCE])
        position = PositionConstraint(
            header=pose_stamped.header, link_name=link, weight=1.0,
            constraint_region=BoundingVolume(
                primitives=[sphere], primitive_poses=[pose_stamped.pose]))
        orientation = OrientationConstraint(
            header=pose_stamped.header, link_name=link, weight=1.0,
            orientation=pose_stamped.pose.orientation,
            absolute_x_axis_tolerance=self.ORIENTATION_TOLERANCE,
            absolute_y_axis_tolerance=self.ORIENTATION_TOLERANCE,
            absolute_z_axis_tolerance=self.ORIENTATION_TOLERANCE)
        goal = Constraints(
            position_constraints=[position], orientation_constraints=[orientation])
        return self.move(group, goal, path_constraints)

    def move(self, group, goal_constraints, path_constraints=None):
        """
        目標（Constraints）まで、計画して実行する.

        path_constraints は、この 1 回の計画だけにかける制限（関節の可動範囲など）。
        move_group には残らないので、後で外す必要は無い。
        """
        request = MotionPlanRequest()
        request.group_name = group
        request.pipeline_id = self.pipeline
        request.planner_id = self.planner_id
        request.num_planning_attempts = 1
        request.allowed_planning_time = float(self.planning_time)
        request.max_velocity_scaling_factor = float(self.velocity_scale)
        request.max_acceleration_scaling_factor = float(self.acceleration_scale)
        request.goal_constraints = [goal_constraints]
        if path_constraints is not None:
            request.path_constraints = path_constraints
        request.start_state.is_diff = True      # 始点は move_group が知っている今の姿勢

        options = PlanningOptions()
        options.plan_only = False               # 計画したら、そのまま実行する
        options.planning_scene_diff.is_diff = True
        options.planning_scene_diff.robot_state.is_diff = True

        if not self._client.wait_for_server(timeout_sec=self.SERVER_TIMEOUT):
            self._logger.error('/move_action に届かない（move_group は起動している？）')
            return False
        handle = self._wait(self._client.send_goal_async(
            MoveGroup.Goal(request=request, planning_options=options)), self.SERVER_TIMEOUT)
        if handle is None or not handle.accepted:
            self._logger.error('move_group が goal を受け付けない')
            return False
        with self._lock:
            self._goal_handle = handle
        try:
            response = self._wait(handle.get_result_async(), None)
        finally:
            with self._lock:
                self._goal_handle = None
        code = response.result.error_code.val
        if code != MoveItErrorCodes.SUCCESS:
            self._logger.warn(f'move_group: 動けなかった（error_code {code}）')
        return code == MoveItErrorCodes.SUCCESS

    def stop(self):
        """
        動いている最中なら止める。別のスレッドから呼ぶ.

        スキルの止める関数から呼ぶ。送っている goal を取り消し、実行中の軌道も止めさせる。計画中なら、計画が
        終わった時点で move_group が実行に進まずに止まる。何度呼んでもよい。
        """
        with self._lock:
            if self._goal_handle is not None:
                self._goal_handle.cancel_goal_async()
                self._stop_publisher.publish(String(data='stop'))

    # --- 読む ---

    def named_pose(self, group, name):
        """SRDF の group_state から、関節名 → 角度 [rad] の辞書を返す。無ければ None."""
        if not self._srdf_received.wait(self.SERVER_TIMEOUT):
            self._logger.error('/robot_description_semantic が届かない（move_group は起動している？）')
            return None
        for state in ET.fromstring(self._srdf).iter('group_state'):
            if state.get('name') == name and state.get('group') == group:
                return {joint.get('name'): float(joint.get('value'))
                        for joint in state.iter('joint')}
        return None

    @staticmethod
    def _wait(future, timeout):
        """専用のスレッドが受け取るのを待つ。時間切れなら None."""
        done = threading.Event()
        future.add_done_callback(lambda _: done.set())
        if not done.wait(timeout):
            return None
        return future.result()
