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

// manipulator_skill_msgs の各アクションを呼ぶBTノード

#include <string>

#include "behaviortree_cpp/bt_factory.h"
#include "manipulator_bt/ros_action_node.hpp"
#include "manipulator_skill_msgs/action/align_to_target.hpp"
#include "manipulator_skill_msgs/action/move_to_named_pose.hpp"
#include "manipulator_skill_msgs/action/play_motion.hpp"
#include "manipulator_skill_msgs/action/read_text.hpp"
#include "manipulator_skill_msgs/action/speak.hpp"

namespace manipulator_bt
{

using manipulator_skill_msgs::action::AlignToTarget;
using manipulator_skill_msgs::action::MoveToNamedPose;
using manipulator_skill_msgs::action::PlayMotion;
using manipulator_skill_msgs::action::ReadText;
using manipulator_skill_msgs::action::Speak;

// 目標フレームの正面へ正対し、静止したら SUCCESS
class AlignToTargetNode : public RosActionNode<AlignToTarget>
{
public:
  AlignToTargetNode(const std::string & name, const BT::NodeConfig & config)
  : RosActionNode(name, config, "align_to_target") {}

  static BT::PortsList providedPorts()
  {
    return providedBasicPorts({
      BT::InputPort<std::string>("target_frame", "正対する対象のフレーム"),
      BT::InputPort<double>("settle_time", 1.5, "この時間 [s] 静止したら成功"),
      BT::InputPort<double>("velocity_scale", 0.0, "0 ならサーバの既定"),
      BT::InputPort<double>("timeout", 0.0, "0 なら無制限 [s]"),
    });
  }

protected:
  bool setGoal(Goal & goal) override
  {
    auto frame = getInput<std::string>("target_frame");
    if (!frame) {
      RCLCPP_ERROR(logger(), "[%s] target_frame が無い: %s", name().c_str(),
        frame.error().c_str());
      return false;
    }
    goal.target_frame = frame.value();
    goal.settle_time = static_cast<float>(getInput<double>("settle_time").value());
    goal.velocity_scale = static_cast<float>(getInput<double>("velocity_scale").value());
    goal.timeout = static_cast<float>(getInput<double>("timeout").value());
    return true;
  }

  BT::NodeStatus onResult(const WrappedResult & result) override
  {
    RCLCPP_INFO(
      logger(), "[%s] 正対した theta=%.0fdeg 距離=%.3fm", name().c_str(),
      result.result->theta_deg, result.result->distance);
    return BT::NodeStatus::SUCCESS;
  }
};

// 紙面の文字を読む。信頼度が min_confidence 未満なら FAILURE
class ReadTextNode : public RosActionNode<ReadText>
{
public:
  ReadTextNode(const std::string & name, const BT::NodeConfig & config)
  : RosActionNode(name, config, "read_text") {}

  static BT::PortsList providedPorts()
  {
    return providedBasicPorts({
      BT::InputPort<double>("min_confidence", 0.6, "これ未満なら失敗扱い"),
      BT::OutputPort<std::string>("text", "読めた文字列"),
      BT::OutputPort<double>("confidence", "信頼度 0〜1"),
    });
  }

protected:
  bool setGoal(Goal & goal) override
  {
    goal.min_confidence = static_cast<float>(getInput<double>("min_confidence").value());
    return true;
  }

  BT::NodeStatus onResult(const WrappedResult & result) override
  {
    const double min_confidence = getInput<double>("min_confidence").value();
    setOutput("text", result.result->text);
    setOutput("confidence", static_cast<double>(result.result->confidence));
    if (result.result->confidence < min_confidence) {
      RCLCPP_WARN(
        logger(), "[%s] 信頼度が低い %.2f < %.2f", name().c_str(),
        result.result->confidence, min_confidence);
      return BT::NodeStatus::FAILURE;
    }
    RCLCPP_INFO(
      logger(), "[%s] 読めた (%.2f): %s", name().c_str(),
      result.result->confidence, result.result->text.c_str());
    return BT::NodeStatus::SUCCESS;
  }
};

class SpeakNode : public RosActionNode<Speak>
{
public:
  SpeakNode(const std::string & name, const BT::NodeConfig & config)
  : RosActionNode(name, config, "speak") {}

  static BT::PortsList providedPorts()
  {
    return providedBasicPorts({
      BT::InputPort<std::string>("text", "読み上げる文字列"),
    });
  }

protected:
  bool setGoal(Goal & goal) override
  {
    auto text = getInput<std::string>("text");
    if (!text) {
      RCLCPP_ERROR(logger(), "[%s] text が無い: %s", name().c_str(), text.error().c_str());
      return false;
    }
    goal.text = text.value();
    return true;
  }
};

class PlayMotionNode : public RosActionNode<PlayMotion>
{
public:
  PlayMotionNode(const std::string & name, const BT::NodeConfig & config)
  : RosActionNode(name, config, "play_motion") {}

  static BT::PortsList providedPorts()
  {
    return providedBasicPorts({
      BT::InputPort<std::string>("motion", "動きの名前（tired, look_around など）"),
      BT::InputPort<double>("intensity", 1.0, "動きの大きさ 0〜1"),
    });
  }

protected:
  bool setGoal(Goal & goal) override
  {
    auto motion = getInput<std::string>("motion");
    if (!motion) {
      RCLCPP_ERROR(logger(), "[%s] motion が無い: %s", name().c_str(), motion.error().c_str());
      return false;
    }
    goal.name = motion.value();
    goal.intensity = static_cast<float>(getInput<double>("intensity").value());
    return true;
  }
};

class MoveToNamedPoseNode : public RosActionNode<MoveToNamedPose>
{
public:
  MoveToNamedPoseNode(const std::string & name, const BT::NodeConfig & config)
  : RosActionNode(name, config, "move_to_named_pose") {}

  static BT::PortsList providedPorts()
  {
    return providedBasicPorts({
      BT::InputPort<std::string>("pose", "姿勢の名前（home, watch など）"),
    });
  }

protected:
  bool setGoal(Goal & goal) override
  {
    auto pose = getInput<std::string>("pose");
    if (!pose) {
      RCLCPP_ERROR(logger(), "[%s] pose が無い: %s", name().c_str(), pose.error().c_str());
      return false;
    }
    goal.name = pose.value();
    return true;
  }
};

}  // namespace manipulator_bt

BT_REGISTER_NODES(factory)
{
  factory.registerNodeType<manipulator_bt::AlignToTargetNode>("AlignToTarget");
  factory.registerNodeType<manipulator_bt::ReadTextNode>("ReadText");
  factory.registerNodeType<manipulator_bt::SpeakNode>("Speak");
  factory.registerNodeType<manipulator_bt::PlayMotionNode>("PlayMotion");
  factory.registerNodeType<manipulator_bt::MoveToNamedPoseNode>("MoveToNamedPose");
}
