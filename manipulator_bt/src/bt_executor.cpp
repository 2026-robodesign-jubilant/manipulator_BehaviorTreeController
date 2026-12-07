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

// XML の木を読み込んで tick し続けるノード（Nav2 の bt_navigator に相当）。
//
// - BT ノード RunSkill を登録する。スキルはこれで名前を指定して呼ぶ
// - topic bt/mode（std_msgs/String）を Blackboard の {mode} に書く。
//   木の中で Switch などに使い、外から動作を切り替える
// - パラメータ bool_inputs / float_inputs に並べた名前の topic を、同じ名前の
//   Blackboard の変数に書く（外部の変数）。例: bool_inputs: [pause] なら
//   topic bt/pause（std_msgs/Bool）を {pause} に書く。木の中で条件に使う
// - Ctrl-C を受けたら木を halt し、動作中のスキルを取り消してから終わる

#include <atomic>
#include <chrono>
#include <csignal>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "behaviortree_cpp/bt_factory.h"
#include "behaviortree_cpp/loggers/groot2_publisher.h"
#include "manipulator_bt/resource_lock.hpp"
#include "manipulator_bt/run_skill_node.hpp"
#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/bool.hpp"
#include "std_msgs/msg/float64.hpp"
#include "std_msgs/msg/string.hpp"

namespace
{

std::atomic<bool> g_stop{false};

void on_signal(int)
{
  g_stop = true;
}

}  // namespace

int main(int argc, char ** argv)
{
  // Ctrl-C で rclcpp が先に落ちると、動作中のスキルを取り消せない。
  // 自前で止める合図だけ受け取り、取り消しを送ってから終了する
  rclcpp::init(argc, argv, rclcpp::InitOptions(), rclcpp::SignalHandlerOptions::None);
  std::signal(SIGINT, on_signal);
  std::signal(SIGTERM, on_signal);

  auto node = std::make_shared<rclcpp::Node>("bt_executor");
  const auto tree_file = node->declare_parameter<std::string>("tree_file", "");
  const auto tick_rate_hz = node->declare_parameter<double>("tick_rate_hz", 10.0);
  // 起動直後の {mode}。bt/mode が届くまではこの値
  const auto initial_mode = node->declare_parameter<std::string>("initial_mode", "home");
  // 割り込まれたスキルの取り消しを待つ上限 [s]。過ぎたら次のスキルに資源を渡す
  const auto release_timeout = node->declare_parameter<double>("release_timeout", 5.0);
  // 0 なら Groot2 への配信をしない
  const auto groot_port = node->declare_parameter<int>("groot_port", 1667);
  // 外部の変数。名前ごとに topic bt/<名前> を購読し、Blackboard の {名前} に書く
  const auto bool_inputs = node->declare_parameter<std::vector<std::string>>(
    "bool_inputs", std::vector<std::string>{});
  const auto float_inputs = node->declare_parameter<std::vector<std::string>>(
    "float_inputs", std::vector<std::string>{});

  if (tree_file.empty()) {
    RCLCPP_FATAL(node->get_logger(), "tree_file パラメータで木の XML を指定すること");
    return 1;
  }

  auto lock = std::make_shared<manipulator_bt::ResourceLock>(
    std::chrono::duration<double>(release_timeout));
  BT::BehaviorTreeFactory factory;
  factory.registerNodeType<manipulator_bt::RunSkill>("RunSkill", node, lock);

  auto blackboard = BT::Blackboard::create();
  blackboard->set<std::string>("mode", initial_mode);

  // コールバックは下のループの spin の中、tick と同じスレッドで呼ばれる
  auto mode_sub = node->create_subscription<std_msgs::msg::String>(
    "bt/mode", 10, [&](std_msgs::msg::String::ConstSharedPtr msg) {
      const auto current = blackboard->get<std::string>("mode");
      if (msg->data != current) {
        RCLCPP_INFO(node->get_logger(), "mode: %s -> %s", current.c_str(), msg->data.c_str());
        blackboard->set<std::string>("mode", msg->data);
      }
    });

  // 外部の変数。topic が届くまでは false / 0.0
  std::vector<rclcpp::SubscriptionBase::SharedPtr> input_subs;
  for (const auto & name : bool_inputs) {
    blackboard->set<bool>(name, false);
    input_subs.push_back(node->create_subscription<std_msgs::msg::Bool>(
      "bt/" + name, 10, [&, name](std_msgs::msg::Bool::ConstSharedPtr msg) {
        if (msg->data != blackboard->get<bool>(name)) {
          RCLCPP_INFO(node->get_logger(), "%s: %s", name.c_str(), msg->data ? "true" : "false");
        }
        blackboard->set<bool>(name, msg->data);
      }));
  }
  for (const auto & name : float_inputs) {
    blackboard->set<double>(name, 0.0);
    input_subs.push_back(node->create_subscription<std_msgs::msg::Float64>(
      "bt/" + name, 10, [&, name](std_msgs::msg::Float64::ConstSharedPtr msg) {
        blackboard->set<double>(name, msg->data);
      }));
  }

  BT::Tree tree = factory.createTreeFromFile(tree_file, blackboard);
  RCLCPP_INFO(
    node->get_logger(), "木を読み込んだ: %s（mode=%s）", tree_file.c_str(), initial_mode.c_str());

  std::unique_ptr<BT::Groot2Publisher> groot;
  if (groot_port > 0) {
    groot = std::make_unique<BT::Groot2Publisher>(tree, groot_port);
  }

  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node);
  const auto period = std::chrono::duration_cast<std::chrono::milliseconds>(
    std::chrono::duration<double>(1.0 / tick_rate_hz));

  while (!g_stop) {
    // 届いたスキルの結果や mode を、tick の前に反映させる。spin_some だと
    // action client が1回に1種類の応答しか処理せず、受理の通知が遅れる
    executor.spin_all(std::chrono::milliseconds(50));

    const BT::NodeStatus status = tree.tickOnce();
    if (status == BT::NodeStatus::SUCCESS || status == BT::NodeStatus::FAILURE) {
      RCLCPP_INFO(node->get_logger(), "木が終了した: %s", BT::toStr(status).c_str());
      break;
    }
    // スキルの結果が届くと emitWakeUpSignal で早めに起きる
    tree.sleep(period);
  }

  // 動作中のスキルを取り消し、その要求が送り出されるまで少し回す
  tree.haltTree();
  for (int i = 0; i < 10; ++i) {
    executor.spin_all(std::chrono::milliseconds(20));
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
  }
  rclcpp::shutdown();
  return 0;
}
