// Copyright 2026 YamamotoSoya
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

// キーボード入力を外部の変数として流すノード。BT とは関係のない、普通の publisher。
//
//   p … pause を切り替える（topic bt/pause, std_msgs/Bool）
//   s … stop を切り替える（topic bt/stop, std_msgs/Bool）
//   q … 終了
//
// 端末のキー入力を読むので、launch ではなく別の端末で ros2 run で起動する。

#include <poll.h>
#include <termios.h>
#include <unistd.h>

#include <chrono>
#include <cstdio>

#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/bool.hpp"

namespace
{

// 端末を「1文字ずつ・表示しない」モードにし、終わったら元に戻す
class RawTerminal
{
public:
  RawTerminal()
  {
    if (!isatty(STDIN_FILENO) || tcgetattr(STDIN_FILENO, &original_) != 0) {
      return;  // パイプなどから読むときはそのまま
    }
    termios raw = original_;
    raw.c_lflag &= ~(ICANON | ECHO);
    tcsetattr(STDIN_FILENO, TCSANOW, &raw);
    active_ = true;
  }
  ~RawTerminal()
  {
    if (active_) {
      tcsetattr(STDIN_FILENO, TCSANOW, &original_);
    }
  }

private:
  termios original_{};
  bool active_ = false;
};

}  // namespace

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  auto node = rclcpp::Node::make_shared("keyboard_input");
  auto pause_pub = node->create_publisher<std_msgs::msg::Bool>("bt/pause", 10);
  auto stop_pub = node->create_publisher<std_msgs::msg::Bool>("bt/stop", 10);

  bool pause = false;
  bool stop = false;
  auto publish = [&]() {
      std_msgs::msg::Bool msg;
      msg.data = pause;
      pause_pub->publish(msg);
      msg.data = stop;
      stop_pub->publish(msg);
    };

  std::printf("p: pause の切り替え / s: stop の切り替え / q: 終了\n");
  std::fflush(stdout);

  RawTerminal terminal;
  auto last_publish = std::chrono::steady_clock::now();
  while (rclcpp::ok()) {
    // キー入力を 0.1 秒だけ待つ
    pollfd fd{STDIN_FILENO, POLLIN, 0};
    if (poll(&fd, 1, 100) > 0) {
      char key = 0;
      if (read(STDIN_FILENO, &key, 1) <= 0 || key == 'q') {
        break;
      }
      if (key == 'p') {
        pause = !pause;
      } else if (key == 's') {
        stop = !stop;
      } else {
        continue;
      }
      std::printf("pause=%s stop=%s\n", pause ? "true" : "false", stop ? "true" : "false");
      std::fflush(stdout);
      publish();
      last_publish = std::chrono::steady_clock::now();
    }
    // 後から起動した bt_executor にも届くよう、0.5 秒ごとに今の値を流し直す
    if (std::chrono::steady_clock::now() - last_publish > std::chrono::milliseconds(500)) {
      publish();
      last_publish = std::chrono::steady_clock::now();
    }
    rclcpp::spin_some(node);
  }

  rclcpp::shutdown();
  return 0;
}
