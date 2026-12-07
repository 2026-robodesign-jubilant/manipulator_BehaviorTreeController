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
キーボード入力を外部の変数として流すノード。BT とは関係のない、普通の publisher.

  p … pause を切り替える（topic bt/pause, std_msgs/Bool）
  s … stop を切り替える（topic bt/stop, std_msgs/Bool）
  q … 終了

端末のキー入力を読むので、launch ではなく別の端末で ros2 run で起動する。
C++ 版は examples/cpp/template_use_external/src/keyboard_input.cpp。
"""

import select
import sys
import termios
import time
import tty

import rclpy
from std_msgs.msg import Bool


def main(args=None):
    rclpy.init(args=args)
    node = rclpy.create_node('keyboard_input_py')
    pause_pub = node.create_publisher(Bool, 'bt/pause', 10)
    stop_pub = node.create_publisher(Bool, 'bt/stop', 10)

    state = {'pause': False, 'stop': False}

    def publish():
        pause_pub.publish(Bool(data=state['pause']))
        stop_pub.publish(Bool(data=state['stop']))

    print('p: pause の切り替え / s: stop の切り替え / q: 終了', flush=True)

    # 端末を「1文字ずつ・表示しない」モードにし、終わったら元に戻す
    original = None
    if sys.stdin.isatty():
        original = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin)

    last_publish = time.monotonic()
    try:
        while rclpy.ok():
            # キー入力を 0.1 秒だけ待つ
            ready, _, _ = select.select([sys.stdin], [], [], 0.1)
            if ready:
                key = sys.stdin.read(1)
                if key in ('', 'q'):
                    break
                if key == 'p':
                    state['pause'] = not state['pause']
                elif key == 's':
                    state['stop'] = not state['stop']
                else:
                    continue
                print(f"pause={str(state['pause']).lower()} "
                      f"stop={str(state['stop']).lower()}", flush=True)
                publish()
                last_publish = time.monotonic()
            # 後から起動した bt_executor にも届くよう、0.5 秒ごとに今の値を流し直す
            if time.monotonic() - last_publish > 0.5:
                publish()
                last_publish = time.monotonic()
            rclpy.spin_once(node, timeout_sec=0.0)
    except KeyboardInterrupt:
        pass
    finally:
        if original is not None:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, original)
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
