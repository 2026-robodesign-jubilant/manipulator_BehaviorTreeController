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
「アームを動かす関数」を、BT から呼べるスキル（RunSkill アクション）にする.

C++ 版（manipulator_bt/skill_server.hpp）と同じことを Python で行う。

書くのは2つだけ:
    run(context)  動作の本体。成功なら True、失敗なら False。動作の区切りごとに
                  context.canceled() を確かめ、True なら False を返して抜ける
    stop()        動いている最中のアームを止める。取り消しが来たときに、
                  run とは別のスレッドから呼ばれる。run が context.canceled() で
                  取り消しに気づくか run が返るまで、繰り返し呼ばれる（計画中に
                  届いた取り消しで、そのあと動き出した軌道も止めるため）。
                  何度呼ばれても困らないように書く

ノードは MultiThreadedExecutor で回すこと。1つのスレッドだと、run が動いている間に
取り消しが届かない。

同時に実行する goal は1つだけ。実行中に届いた goal は拒否する。
"""

import threading

from manipulator_bt_msgs.action import RunSkill
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup


class SkillServer:
    """run と stop を受け取り、RunSkill アクションのサーバとして提供する."""

    class Context:
        """run に渡す。取り消されたかを調べ、いまの状態を feedback で知らせる."""

        def __init__(self, goal_handle):
            self._goal_handle = goal_handle
            # run が取り消しに気づいたら True。そのあとは run に任せ、stop を呼び続けない
            self.cancel_seen = False

        def canceled(self):
            """取り消しを受けていれば True."""
            if self._goal_handle.is_cancel_requested:
                self.cancel_seen = True
            return self.cancel_seen

        def feedback(self, state):
            """いま何をしているかを知らせる（ログ・確認用）."""
            self._goal_handle.publish_feedback(RunSkill.Feedback(state=state))

    def __init__(self, node, action_name, run, stop):
        self._node = node
        self._run = run
        self._stop = stop
        self._busy = threading.Lock()
        self._server = ActionServer(
            node, RunSkill, action_name,
            execute_callback=self._execute,
            goal_callback=self._on_goal,
            cancel_callback=self._on_cancel,
            callback_group=ReentrantCallbackGroup())
        node.get_logger().info(f'スキル {action_name} を提供中')

    def _on_goal(self, _goal):
        if not self._busy.acquire(blocking=False):
            self._node.get_logger().warn('実行中なので新しい goal を拒否する')
            return GoalResponse.REJECT
        return GoalResponse.ACCEPT

    def _on_cancel(self, _goal_handle):
        self._node.get_logger().info('取り消しを受けたので止める')
        self._stop()
        return CancelResponse.ACCEPT

    def _keep_stopping(self, goal_handle, context, done):
        # 取り消しが計画中に届くと、そのときの stop は空振りし、計画のあとに動き出した
        # 軌道は止まらない。run が取り消しに気づくまでは stop を繰り返す
        while not done.wait(0.05):
            if goal_handle.is_cancel_requested and not context.cancel_seen:
                self._stop()

    def _execute(self, goal_handle):
        result = RunSkill.Result()
        context = SkillServer.Context(goal_handle)
        done = threading.Event()
        watcher = threading.Thread(
            target=self._keep_stopping, args=(goal_handle, context, done), daemon=True)
        watcher.start()
        try:
            ok = bool(self._run(context))
        except Exception as ex:  # 例外でもサーバを落とさず、失敗として返す
            ok = False
            result.message = str(ex)
        finally:
            done.set()
            watcher.join()
            self._busy.release()

        if goal_handle.is_cancel_requested:
            result.message = '取り消した'
            goal_handle.canceled()
        elif ok:
            result.message = '成功'
            goal_handle.succeed()
        else:
            result.message = result.message or '動作に失敗した'
            goal_handle.abort()
        self._node.get_logger().info(f'終了: {result.message}')
        return result
