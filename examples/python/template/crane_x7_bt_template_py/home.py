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
C++ 版は examples/cpp/template/src/home_server.cpp。
"""

from manipulator_bt_py import MoveGroupClient, SkillServer
import rclpy
from rclpy.executors import MultiThreadedExecutor


def main(args=None):
    rclpy.init(args=args)
    node = rclpy.create_node('home_server_py')

    # 計画・実行は move_group に頼む（C++ の MoveGroupInterface にあたる）
    move_group = MoveGroupClient('home_server_py_move_group')

    def run(context):
        context.feedback('home へ移動')
        return move_group.move_to_named('arm', 'home')

    def stop():
        move_group.stop()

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
