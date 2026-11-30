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

// アームを SRDF の名前つき姿勢 home へ戻すスキル。
// いちばん短いスキルの例として、run() と stop() だけを書いている。

#include <memory>
#include <thread>

#include "manipulator_bt_crane_x7/skill_server.hpp"
#include "moveit/move_group_interface/move_group_interface.hpp"
#include "rclcpp/rclcpp.hpp"

using MoveGroupInterface = moveit::planning_interface::MoveGroupInterface;
using manipulator_bt_crane_x7::SkillServer;

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::NodeOptions options;
  options.automatically_declare_parameters_from_overrides(true);
  auto node = rclcpp::Node::make_shared("home_server", options);

  rclcpp::executors::MultiThreadedExecutor executor;
  executor.add_node(node);
  std::thread spin_thread([&executor]() {executor.spin();});

  auto arm = std::make_shared<MoveGroupInterface>(node, "arm");
  arm->setMaxVelocityScalingFactor(1.0);
  arm->setMaxAccelerationScalingFactor(1.0);

  SkillServer server(
    node, "home",
    [arm](SkillServer::Context & context) {
      context.feedback("home へ移動");
      arm->setNamedTarget("home");
      return static_cast<bool>(arm->move());
    },
    [arm]() {arm->stop();});

  spin_thread.join();
  rclcpp::shutdown();
  return 0;
}
