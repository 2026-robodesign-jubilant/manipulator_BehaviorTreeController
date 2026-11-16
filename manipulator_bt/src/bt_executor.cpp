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
// BTノードはプラグイン（共有ライブラリ）として plugin_libs から読み込む。
// ROS ノードと TF バッファは Blackboard のルートに置き、各BTノードが共有する。

#include <atomic>
#include <chrono>
#include <csignal>
#include <fstream>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "ament_index_cpp/get_package_share_directory.hpp"
#include "behaviortree_cpp/bt_factory.h"
#include "behaviortree_cpp/loggers/groot2_publisher.h"
#include "behaviortree_cpp/utils/shared_library.h"
#include "behaviortree_cpp/xml_parsing.h"
#include "rclcpp/rclcpp.hpp"
#include "tf2_ros/buffer.h"
#include "tf2_ros/transform_listener.h"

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
  // Ctrl-C で rclcpp が先に落ちると、動作中のアクションを取り消せない。
  // 自前で止める合図だけ受け取り、取り消しを送ってから終了する
  rclcpp::init(argc, argv, rclcpp::InitOptions(), rclcpp::SignalHandlerOptions::None);
  std::signal(SIGINT, on_signal);
  std::signal(SIGTERM, on_signal);

  auto node = std::make_shared<rclcpp::Node>("bt_executor");
  const auto share = ament_index_cpp::get_package_share_directory("manipulator_bt");

  const auto tree_file = node->declare_parameter<std::string>(
    "tree_file", share + "/trees/read_document.xml");
  const auto plugin_libs = node->declare_parameter<std::vector<std::string>>(
    "plugin_libs",
    {"manipulator_bt_skill_nodes", "manipulator_bt_condition_nodes"});
  const auto tick_rate_hz = node->declare_parameter<double>("tick_rate_hz", 10.0);
  // 0 なら Groot2 への配信をしない
  const auto groot_port = node->declare_parameter<int>("groot_port", 1667);
  // 木が SUCCESS / FAILURE で終わったら、最初からやり直すか
  const auto restart_on_finish = node->declare_parameter<bool>("restart_on_finish", false);
  // 空でなければ、Groot2 用のノード定義をこのパスに書き出して終了する
  const auto dump_models_path = node->declare_parameter<std::string>("dump_models_path", "");

  BT::BehaviorTreeFactory factory;
  for (const auto & lib : plugin_libs) {
    factory.registerFromPlugin(BT::SharedLibrary::getOSName(lib));
  }

  if (!dump_models_path.empty()) {
    std::ofstream(dump_models_path) << BT::writeTreeNodesModelXML(factory) << "\n";
    RCLCPP_INFO(node->get_logger(), "ノード定義を書き出した: %s", dump_models_path.c_str());
    rclcpp::shutdown();
    return 0;
  }

  auto tf_buffer = std::make_shared<tf2_ros::Buffer>(node->get_clock());
  tf2_ros::TransformListener tf_listener(*tf_buffer, node, false);

  auto blackboard = BT::Blackboard::create();
  blackboard->set("node", node);
  blackboard->set("tf_buffer", tf_buffer);

  BT::Tree tree = factory.createTreeFromFile(tree_file, blackboard);
  RCLCPP_INFO(node->get_logger(), "木を読み込んだ: %s", tree_file.c_str());

  std::unique_ptr<BT::Groot2Publisher> groot;
  if (groot_port > 0) {
    groot = std::make_unique<BT::Groot2Publisher>(tree, groot_port);
    RCLCPP_INFO(node->get_logger(), "Groot2 へ配信中 (port %ld)", groot_port);
  }

  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node);

  const auto period = std::chrono::duration_cast<std::chrono::milliseconds>(
    std::chrono::duration<double>(1.0 / tick_rate_hz));

  while (!g_stop) {
    // 先に spin して、届いたアクションの結果や topic を tick に反映させる。
    // spin_some だと action client は1回に1種類しか処理せず feedback を優先するので、
    // feedback を出し続けるスキルでは goal の受理通知が結果の直前まで遅れ、取り消せない
    executor.spin_all(std::chrono::milliseconds(50));
    const BT::NodeStatus status = tree.tickOnce();

    if (status == BT::NodeStatus::SUCCESS || status == BT::NodeStatus::FAILURE) {
      RCLCPP_INFO(node->get_logger(), "木が終了した: %s", BT::toStr(status).c_str());
      if (!restart_on_finish) {
        break;
      }
      tree.haltTree();
    }
    // アクションの結果が届くと emitWakeUpSignal で早めに起きる
    tree.sleep(period);
  }

  // 動作中のアクションを取り消し、その要求が送り出されるまで少し回す
  tree.haltTree();
  for (int i = 0; i < 10; ++i) {
    executor.spin_all(std::chrono::milliseconds(20));
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
  }
  rclcpp::shutdown();
  return 0;
}
