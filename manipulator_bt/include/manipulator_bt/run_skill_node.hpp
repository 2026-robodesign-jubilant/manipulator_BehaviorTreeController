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

#ifndef MANIPULATOR_BT__RUN_SKILL_NODE_HPP_
#define MANIPULATOR_BT__RUN_SKILL_NODE_HPP_

#include <chrono>
#include <memory>
#include <optional>
#include <string>

#include "behaviortree_cpp/action_node.h"
#include "manipulator_bt/resource_lock.hpp"
#include "manipulator_bt_msgs/action/run_skill.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_action/rclcpp_action.hpp"

namespace manipulator_bt
{

/**
 * スキル（RunSkill アクションのサーバ）を1回呼ぶBTノード.
 *
 *   <RunSkill action_name="pick_and_place"/>
 *
 * どのスキルもこのノード1つで呼べるので、スキルを足すときに C++ の BT ノードを
 * 書く必要はない。スキルの成否がそのままこのノードの SUCCESS / FAILURE になる。
 *
 * スキルのサーバがまだ起動していなければ、server_timeout まで RUNNING で待つ。
 * resource（既定 "arm"）が同じスキルは同時に動かさない。使用中なら空くまで
 * RUNNING で待つ。halt されたら goal を取り消し、取り消しが終わるまで資源を
 * 手放さない（ResourceLock）。
 */
class RunSkill : public BT::StatefulActionNode
{
public:
  using Action = manipulator_bt_msgs::action::RunSkill;
  using GoalHandle = rclcpp_action::ClientGoalHandle<Action>;

  RunSkill(
    const std::string & name, const BT::NodeConfig & config,
    rclcpp::Node::SharedPtr node, std::shared_ptr<ResourceLock> lock)
  : BT::StatefulActionNode(name, config), node_(std::move(node)), lock_(std::move(lock)) {}

  static BT::PortsList providedPorts()
  {
    return {
      BT::InputPort<std::string>("action_name", "呼ぶスキル（アクションサーバ）の名前"),
      BT::InputPort<std::string>(
        "resource", "arm", "同時に使えない資源の名前。空なら制限しない"),
      BT::InputPort<double>("server_timeout", 10.0, "サーバが現れるまで待つ時間 [s]"),
    };
  }

private:
  // 送った goal 1つ分の状態。halt したあとも、結果が届くまでコールバックが持ち続ける
  struct Request
  {
    std::string resource;
    typename GoalHandle::SharedPtr handle;
    std::optional<typename GoalHandle::WrappedResult> result;
    bool rejected = false;
    bool halted = false;
  };

  BT::NodeStatus onStart() override
  {
    auto action_name = getInput<std::string>("action_name");
    if (!action_name) {
      RCLCPP_ERROR(logger(), "[%s] action_name が無い", name().c_str());
      return BT::NodeStatus::FAILURE;
    }
    if (!client_ || action_name.value() != action_name_) {
      action_name_ = action_name.value();
      client_ = rclcpp_action::create_client<Action>(node_, action_name_);
    }
    resource_ = getInput<std::string>("resource").value();
    waiting_ = true;
    started_ = node_->now();
    return onRunning();
  }

  BT::NodeStatus onRunning() override
  {
    if (waiting_) {
      // サーバが起動するまで待つ。起動の順番に関係なく木を回し始められる
      if (!client_->action_server_is_ready()) {
        const double timeout = getInput<double>("server_timeout").value();
        if ((node_->now() - started_).seconds() > timeout) {
          RCLCPP_ERROR(
            logger(), "[%s] スキル %s のサーバが %.0fs 待っても見つからない",
            name().c_str(), action_name_.c_str(), timeout);
          waiting_ = false;
          return BT::NodeStatus::FAILURE;
        }
        RCLCPP_INFO_THROTTLE(
          logger(), *node_->get_clock(), 2000, "[%s] スキル %s のサーバを待っている",
          name().c_str(), action_name_.c_str());
        return BT::NodeStatus::RUNNING;
      }
      // 資源が空くまで待つ。前のスキルが止まりきるまでここで止まる
      if (!lock_->tryAcquire(resource_, this)) {
        return BT::NodeStatus::RUNNING;
      }
      if (lock_->takeForcedFlag()) {
        RCLCPP_WARN(
          logger(), "[%s] 前のスキルの取り消しが終わらないので %s を取り上げた",
          name().c_str(), resource_.c_str());
      }
      waiting_ = false;
      sendGoal();
      return BT::NodeStatus::RUNNING;
    }

    if (request_->rejected) {
      return finish(BT::NodeStatus::FAILURE, "拒否された");
    }
    if (!request_->result) {
      return BT::NodeStatus::RUNNING;
    }
    switch (request_->result->code) {
      case rclcpp_action::ResultCode::SUCCEEDED:
        return finish(BT::NodeStatus::SUCCESS, "成功");
      case rclcpp_action::ResultCode::CANCELED:
        return finish(BT::NodeStatus::FAILURE, "サーバ側で取り消された");
      default:
        return finish(
          BT::NodeStatus::FAILURE, "失敗: " + request_->result->result->message);
    }
  }

  void onHalted() override
  {
    if (waiting_ || !request_) {
      // まだ goal を送っていない。資源も取っていない
      waiting_ = false;
      return;
    }
    auto request = request_;
    request_.reset();
    request->halted = true;
    lock_->markReleasing(request->resource, this);
    if (request->result || request->rejected) {
      // もう終わっていた
      lock_->release(request->resource, this);
    } else if (request->handle) {
      RCLCPP_INFO(logger(), "[%s] 中断したので %s を取り消す", name().c_str(), action_name_.c_str());
      client_->async_cancel_goal(request->handle);
    }
    // 受理前なら goal_response_callback が受理した時点で取り消す。
    // 資源は result_callback が、取り消しが終わったときに手放す
  }

  void sendGoal()
  {
    auto request = std::make_shared<Request>();
    request->resource = resource_;
    request_ = request;
    RCLCPP_INFO(logger(), "[%s] %s を開始", name().c_str(), action_name_.c_str());

    // コールバックは this ではなく request と lock を持つ。halt したあとに届いた
    // 応答でも、資源を手放す処理だけは必ず行うため
    auto lock = lock_;
    const void * owner = this;
    auto client = client_;
    rclcpp_action::Client<Action>::SendGoalOptions options;
    options.goal_response_callback =
      [this, request, lock, owner, client](typename GoalHandle::SharedPtr handle) {
        if (!handle) {
          request->rejected = true;
          if (request->halted) {
            lock->release(request->resource, owner);
          } else {
            emitWakeUpSignal();
          }
          return;
        }
        request->handle = handle;
        if (request->halted) {
          // 受理を待つ間に halt された。動き出す前に取り消す
          client->async_cancel_goal(handle);
        }
      };
    options.result_callback =
      [this, request, lock, owner](const typename GoalHandle::WrappedResult & result) {
        request->result = result;
        if (request->halted) {
          // 取り消しが終わった。ここで初めて次のスキルに資源を渡す
          lock->release(request->resource, owner);
        } else {
          emitWakeUpSignal();
        }
      };
    client_->async_send_goal(Action::Goal(), options);
  }

  BT::NodeStatus finish(BT::NodeStatus status, const std::string & what)
  {
    lock_->release(resource_, this);
    request_.reset();
    if (status == BT::NodeStatus::SUCCESS) {
      RCLCPP_INFO(logger(), "[%s] %s: %s", name().c_str(), action_name_.c_str(), what.c_str());
    } else {
      RCLCPP_WARN(logger(), "[%s] %s: %s", name().c_str(), action_name_.c_str(), what.c_str());
    }
    return status;
  }

  rclcpp::Logger logger() const {return node_->get_logger();}

  rclcpp::Node::SharedPtr node_;
  std::shared_ptr<ResourceLock> lock_;
  rclcpp_action::Client<Action>::SharedPtr client_;
  std::string action_name_;
  std::string resource_;
  std::shared_ptr<Request> request_;
  // サーバの起動か資源が空くのを待っている（goal はまだ送っていない）
  bool waiting_ = false;
  rclcpp::Time started_;
};

}  // namespace manipulator_bt

#endif  // MANIPULATOR_BT__RUN_SKILL_NODE_HPP_
