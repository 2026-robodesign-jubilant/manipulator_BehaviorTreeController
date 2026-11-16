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

#ifndef MANIPULATOR_BT__ROS_ACTION_NODE_HPP_
#define MANIPULATOR_BT__ROS_ACTION_NODE_HPP_

#include <chrono>
#include <memory>
#include <optional>
#include <string>

#include "behaviortree_cpp/action_node.h"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_action/rclcpp_action.hpp"

namespace manipulator_bt
{

// bt_executor が Blackboard のルートに置いた ROS ノードを取り出す。
// SubTree の中からでも同じノードを使えるよう、"@" でルートを指す
inline rclcpp::Node::SharedPtr get_ros_node(const BT::NodeConfig & config)
{
  return config.blackboard->get<rclcpp::Node::SharedPtr>("@node");
}

/**
 * ROS 2 のアクションを1回呼ぶBTノードの基底（Nav2 の BtActionNode に相当）.
 *
 * onStart で goal を送り、結果が届くまで RUNNING を返す。SUCCEEDED なら
 * onResult の判定に従い、ABORTED / CANCELED / 拒否は FAILURE にする。
 * halt されたら goal を取り消すので、ReactiveSequence などで割り込んでも
 * サーバ側の動作が残らない。
 *
 * コールバックは bt_executor が tick の合間に回す spin で呼ばれ、tick と
 * 同じスレッドで動く。そのためメンバに排他は要らない。
 */
template<class ActionT>
class RosActionNode : public BT::StatefulActionNode
{
public:
  using Goal = typename ActionT::Goal;
  using Feedback = typename ActionT::Feedback;
  using GoalHandle = rclcpp_action::ClientGoalHandle<ActionT>;
  using WrappedResult = typename GoalHandle::WrappedResult;

  RosActionNode(
    const std::string & name, const BT::NodeConfig & config,
    const std::string & default_server_name)
  : BT::StatefulActionNode(name, config),
    node_(get_ros_node(config)),
    default_server_name_(default_server_name)
  {
  }

  // 派生クラスの providedPorts から呼び、共通のポートを足す
  static BT::PortsList providedBasicPorts(BT::PortsList addition)
  {
    BT::PortsList ports = {
      BT::InputPort<std::string>(
        "server_name", "", "アクションサーバ名。空ならノードごとの既定名"),
      BT::InputPort<double>(
        "server_timeout", 1.0, "サーバが見つかるまで待つ時間 [s]"),
    };
    ports.insert(addition.begin(), addition.end());
    return ports;
  }

protected:
  // goal を組み立てる。false なら送らずに FAILURE
  virtual bool setGoal(Goal & goal) = 0;

  // SUCCEEDED のときだけ呼ばれる。結果を出力ポートへ書くのはここ
  virtual BT::NodeStatus onResult(const WrappedResult & /*result*/)
  {
    return BT::NodeStatus::SUCCESS;
  }

  virtual void onFeedback(const Feedback & /*feedback*/) {}

  rclcpp::Logger logger() const {return node_->get_logger();}

  rclcpp::Node::SharedPtr node_;

private:
  BT::NodeStatus onStart() override
  {
    if (!ensureServer()) {
      return BT::NodeStatus::FAILURE;
    }

    Goal goal;
    if (!setGoal(goal)) {
      return BT::NodeStatus::FAILURE;
    }

    result_.reset();
    goal_handle_.reset();
    rejected_ = false;
    const auto id = ++request_id_;

    typename rclcpp_action::Client<ActionT>::SendGoalOptions options;
    options.goal_response_callback =
      [this, id](typename GoalHandle::SharedPtr handle) {
        if (id != request_id_) {
          // 受理を待つ間に halt された。動き出す前に取り消す
          if (handle) {
            client_->async_cancel_goal(handle);
          }
          return;
        }
        if (!handle) {
          rejected_ = true;
        } else {
          goal_handle_ = handle;
        }
        emitWakeUpSignal();
      };
    options.feedback_callback =
      [this, id](
      typename GoalHandle::SharedPtr, const std::shared_ptr<const Feedback> feedback) {
        if (id == request_id_) {
          onFeedback(*feedback);
        }
      };
    options.result_callback =
      [this, id](const WrappedResult & result) {
        if (id == request_id_) {
          result_ = result;
          emitWakeUpSignal();
        }
      };
    client_->async_send_goal(goal, options);
    return BT::NodeStatus::RUNNING;
  }

  BT::NodeStatus onRunning() override
  {
    if (rejected_) {
      RCLCPP_WARN(logger(), "[%s] goal が拒否された", name().c_str());
      return BT::NodeStatus::FAILURE;
    }
    if (!result_) {
      return BT::NodeStatus::RUNNING;
    }

    const WrappedResult result = *result_;
    result_.reset();
    goal_handle_.reset();

    switch (result.code) {
      case rclcpp_action::ResultCode::SUCCEEDED:
        return onResult(result);
      case rclcpp_action::ResultCode::ABORTED:
        RCLCPP_WARN(logger(), "[%s] サーバが abort した", name().c_str());
        return BT::NodeStatus::FAILURE;
      case rclcpp_action::ResultCode::CANCELED:
        RCLCPP_WARN(logger(), "[%s] サーバ側で取り消された", name().c_str());
        return BT::NodeStatus::FAILURE;
      default:
        RCLCPP_WARN(logger(), "[%s] 結果コードが不明", name().c_str());
        return BT::NodeStatus::FAILURE;
    }
  }

  void onHalted() override
  {
    // 以降に届く応答は捨てる。受理前なら goal_response_callback が取り消す
    ++request_id_;
    if (goal_handle_) {
      RCLCPP_INFO(logger(), "[%s] 中断したので goal を取り消す", name().c_str());
      client_->async_cancel_goal(goal_handle_);
    }
    goal_handle_.reset();
    result_.reset();
  }

  bool ensureServer()
  {
    std::string server_name;
    getInput("server_name", server_name);
    if (server_name.empty()) {
      server_name = default_server_name_;
    }
    if (!client_ || server_name != server_name_) {
      server_name_ = server_name;
      client_ = rclcpp_action::create_client<ActionT>(node_, server_name_);
    }
    if (client_->action_server_is_ready()) {
      return true;
    }

    double timeout = 1.0;
    getInput("server_timeout", timeout);
    if (client_->wait_for_action_server(std::chrono::duration<double>(timeout))) {
      return true;
    }
    RCLCPP_ERROR(
      logger(), "[%s] アクションサーバ %s が見つからない",
      name().c_str(), server_name_.c_str());
    return false;
  }

  std::string default_server_name_;
  std::string server_name_;
  typename rclcpp_action::Client<ActionT>::SharedPtr client_;
  typename GoalHandle::SharedPtr goal_handle_;
  std::optional<WrappedResult> result_;
  bool rejected_ = false;
  // 送った goal の通し番号。halt 後に届いた古い応答を見分ける
  unsigned int request_id_ = 0;
};

}  // namespace manipulator_bt

#endif  // MANIPULATOR_BT__ROS_ACTION_NODE_HPP_
