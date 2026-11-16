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

"""ロボット無しで木を動かすための、スキルサーバと疲労度の偽物."""

import random
import time

from geometry_msgs.msg import TransformStamped
from manipulator_skill_msgs.action import (
    AlignToTarget, MoveToNamedPose, PlayMotion, ReadText, Speak)
import rclpy
from rclpy.action import ActionServer, CancelResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from std_msgs.msg import Float32
from tf2_ros import TransformBroadcaster


class MockSkills(Node):
    """
    manipulator_skill_msgs の全アクションを、待つだけの偽物で提供する.

    疲労度はスキルの実行中に増え、何もしていない間に回復する。
    目標フレームの TF は visible_sec 見えて hidden_sec 消える、を繰り返し、
    紙を差し替える様子を真似る。見えている回ごとに読む文字列が変わる。
    """

    def __init__(self):
        super().__init__('mock_skills')
        self._logger = self.get_logger()

        self.declare_parameter('base_frame', 'base_link')
        self.declare_parameter('target_frame', 'marker_0')
        self.declare_parameter('visible_sec', 25.0)
        self.declare_parameter('hidden_sec', 4.0)
        # スキル実行中に増える量 [/s]（各スキルの重みを掛ける）と回復量 [/s]
        self.declare_parameter('fatigue_rate', 0.03)
        self.declare_parameter('recovery_rate', 0.08)
        # ReadText が低い信頼度を返す確率
        self.declare_parameter('read_fail_rate', 0.3)
        self.declare_parameter(
            'texts', ['こんにちは', 'お知らせです', '請求書が届いています'])

        self._fatigue = 0.0
        # 実行中のスキルの重みの合計。0 なら休んでいる
        self._load = 0.0
        self._start = time.monotonic()

        self._fatigue_pub = self.create_publisher(Float32, '/fatigue', 10)
        self._tf = TransformBroadcaster(self)
        self.create_timer(0.1, self._on_timer)

        group = ReentrantCallbackGroup()
        servers = [
            (AlignToTarget, 'align_to_target', self._align),
            (ReadText, 'read_text', self._read),
            (Speak, 'speak', self._speak),
            (PlayMotion, 'play_motion', self._play),
            (MoveToNamedPose, 'move_to_named_pose', self._move),
        ]
        self._servers = [
            ActionServer(
                self, action_type, name, callback,
                cancel_callback=lambda _: CancelResponse.ACCEPT,
                callback_group=group)
            for action_type, name, callback in servers
        ]
        self._logger.info('偽のスキルサーバを起動した')

    # --- 環境 ---

    def _cycle(self):
        """(見えているか, 何回目の見える期間か) を返す."""
        visible = self.get_parameter('visible_sec').value
        hidden = self.get_parameter('hidden_sec').value
        elapsed = time.monotonic() - self._start
        index, phase = divmod(elapsed, visible + hidden)
        return phase < visible, int(index)

    def _on_timer(self):
        dt = 0.1
        if self._load > 0.0:
            self._fatigue += self.get_parameter('fatigue_rate').value \
                * self._load * dt
        else:
            self._fatigue -= self.get_parameter('recovery_rate').value * dt
        self._fatigue = min(max(self._fatigue, 0.0), 1.0)
        self._fatigue_pub.publish(Float32(data=self._fatigue))

        visible, _ = self._cycle()
        if visible:
            t = TransformStamped()
            t.header.stamp = self.get_clock().now().to_msg()
            t.header.frame_id = self.get_parameter('base_frame').value
            t.child_frame_id = self.get_parameter('target_frame').value
            t.transform.translation.x = 0.3
            t.transform.rotation.w = 1.0
            self._tf.sendTransform(t)

    # --- スキル ---

    def _wait(self, goal_handle, duration, load, feedback=None):
        """duration 秒待つ。取り消されたら False."""
        self._load += load
        try:
            steps = max(int(duration / 0.1), 1)
            for i in range(steps):
                if goal_handle.is_cancel_requested:
                    goal_handle.canceled()
                    self._logger.info('取り消された')
                    return False
                if feedback is not None:
                    goal_handle.publish_feedback(feedback((i + 1) / steps))
                time.sleep(0.1)
            return True
        finally:
            self._load -= load

    def _align(self, goal_handle):
        goal = goal_handle.request
        self._logger.info(
            f'[align] {goal.target_frame} へ正対 '
            f'(速度 {goal.velocity_scale:.2f})')
        result = AlignToTarget.Result()
        if not self._cycle()[0]:
            result.message = '目標が見えない'
            goal_handle.abort()
            return result

        def feedback(progress):
            fb = AlignToTarget.Feedback()
            fb.theta_deg = 10.0 * (1.0 - progress)
            fb.distance = 0.25
            fb.holding = progress >= 1.0
            return fb

        # 速度が遅いほど時間がかかる
        scale = goal.velocity_scale if goal.velocity_scale > 0.0 else 0.2
        duration = 2.0 * 0.2 / scale + goal.settle_time
        if not self._wait(goal_handle, duration, 1.0, feedback):
            return result
        if not self._cycle()[0]:
            result.message = '途中で見失った'
            goal_handle.abort()
            return result
        result.theta_deg = 0.0
        result.distance = 0.25
        goal_handle.succeed()
        return result

    def _read(self, goal_handle):
        result = ReadText.Result()
        if not self._wait(goal_handle, 1.0, 0.0):
            return result
        texts = self.get_parameter('texts').value
        result.text = texts[self._cycle()[1] % len(texts)]
        if random.random() < self.get_parameter('read_fail_rate').value:
            result.confidence = 0.3
        else:
            result.confidence = 0.9
        self._logger.info(
            f'[read] "{result.text}" 信頼度 {result.confidence:.1f}')
        goal_handle.succeed()
        return result

    def _speak(self, goal_handle):
        text = goal_handle.request.text
        self._logger.info(f'[speak] 「{text}」')
        if not self._wait(goal_handle, 0.15 * len(text), 0.2):
            return Speak.Result()
        goal_handle.succeed()
        return Speak.Result()

    def _play(self, goal_handle):
        goal = goal_handle.request
        self._logger.info(
            f'[motion] {goal.name} (大きさ {goal.intensity:.2f})')
        # 疲れたモーションは休憩の一部なので疲労を増やさない
        load = 0.0 if goal.name == 'tired' else 0.5
        if not self._wait(goal_handle, 2.0, load):
            return PlayMotion.Result()
        goal_handle.succeed()
        return PlayMotion.Result()

    def _move(self, goal_handle):
        self._logger.info(f'[move] {goal_handle.request.name} へ移動')
        if not self._wait(goal_handle, 1.5, 1.0):
            return MoveToNamedPose.Result()
        goal_handle.succeed()
        return MoveToNamedPose.Result()


def main(args=None):
    rclpy.init(args=args)
    node = MockSkills()
    # 実行中のアクションに取り消し要求を届けるため複数スレッドで回す
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
