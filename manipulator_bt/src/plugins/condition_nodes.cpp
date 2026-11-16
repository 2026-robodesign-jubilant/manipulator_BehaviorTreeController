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

// topic や TF を読んで true / false にする条件ノード

#include <memory>
#include <optional>
#include <string>

#include "behaviortree_cpp/bt_factory.h"
#include "behaviortree_cpp/condition_node.h"
#include "manipulator_bt/ros_action_node.hpp"
#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/float32.hpp"
#include "tf2/exceptions.h"
#include "tf2_ros/buffer.h"

namespace manipulator_bt
{

/**
 * 疲労度の topic を読み、threshold 以上なら SUCCESS（Nav2 の IsBatteryLow に相当）.
 *
 * 読んだ値は fatigue に書くので、後ろのノードで速度や動きの大きさに使える。
 * まだ一度も受信していなければ疲れていない（0）とみなす。
 */
class IsTired : public BT::ConditionNode
{
public:
  IsTired(const std::string & name, const BT::NodeConfig & config)
  : BT::ConditionNode(name, config), node_(get_ros_node(config))
  {
    // 木を作った時点で購読しておく。初めて tick されたときに購読すると、
    // 休憩の判定など後から評価されるノードが値を持たず、疲れていない扱いになる。
    // そのため topic には Blackboard の参照ではなく固定の名前を書く
    const auto topic = getInput<std::string>("topic").value();
    subscription_ = node_->create_subscription<std_msgs::msg::Float32>(
      topic, 10, [this](std_msgs::msg::Float32::ConstSharedPtr msg) {
        fatigue_ = msg->data;
      });
  }

  static BT::PortsList providedPorts()
  {
    return {
      BT::InputPort<std::string>("topic", "/fatigue", "疲労度 (std_msgs/Float32, 0〜1)"),
      BT::InputPort<double>("threshold", 0.7, "これ以上なら疲れている"),
      BT::OutputPort<double>("fatigue", "受信した疲労度"),
    };
  }

  BT::NodeStatus tick() override
  {
    if (!fatigue_) {
      RCLCPP_WARN_THROTTLE(
        node_->get_logger(), *node_->get_clock(), 5000,
        "[%s] 疲労度をまだ受信していない。0 とみなす", name().c_str());
    }
    const double fatigue = fatigue_.value_or(0.0);
    setOutput("fatigue", fatigue);
    return fatigue >= getInput<double>("threshold").value() ?
           BT::NodeStatus::SUCCESS : BT::NodeStatus::FAILURE;
  }

private:
  rclcpp::Node::SharedPtr node_;
  rclcpp::Subscription<std_msgs::msg::Float32>::SharedPtr subscription_;
  std::optional<double> fatigue_;
};

/**
 * 目標フレームの TF が max_age 以内に更新されていれば SUCCESS.
 *
 * TF のバッファは bt_executor が1つだけ持ち、Blackboard のルートに置く。
 */
class IsTargetVisible : public BT::ConditionNode
{
public:
  IsTargetVisible(const std::string & name, const BT::NodeConfig & config)
  : BT::ConditionNode(name, config),
    node_(get_ros_node(config)),
    tf_buffer_(config.blackboard->get<std::shared_ptr<tf2_ros::Buffer>>("@tf_buffer")) {}

  static BT::PortsList providedPorts()
  {
    return {
      BT::InputPort<std::string>("target_frame", "見えているか調べるフレーム"),
      BT::InputPort<std::string>("base_frame", "base_link", "基準フレーム"),
      BT::InputPort<double>("max_age", 1.0, "これより古い TF は見えていない扱い [s]"),
    };
  }

  BT::NodeStatus tick() override
  {
    const auto target = getInput<std::string>("target_frame");
    if (!target) {
      RCLCPP_ERROR(
        node_->get_logger(), "[%s] target_frame が無い: %s", name().c_str(),
        target.error().c_str());
      return BT::NodeStatus::FAILURE;
    }
    const auto base = getInput<std::string>("base_frame").value();

    try {
      const auto transform = tf_buffer_->lookupTransform(
        base, target.value(), tf2::TimePointZero);
      const double age =
        (node_->now() - rclcpp::Time(transform.header.stamp)).seconds();
      return age <= getInput<double>("max_age").value() ?
             BT::NodeStatus::SUCCESS : BT::NodeStatus::FAILURE;
    } catch (const tf2::TransformException &) {
      return BT::NodeStatus::FAILURE;
    }
  }

private:
  rclcpp::Node::SharedPtr node_;
  std::shared_ptr<tf2_ros::Buffer> tf_buffer_;
};

}  // namespace manipulator_bt

BT_REGISTER_NODES(factory)
{
  factory.registerNodeType<manipulator_bt::IsTired>("IsTired");
  factory.registerNodeType<manipulator_bt::IsTargetVisible>("IsTargetVisible");
}
