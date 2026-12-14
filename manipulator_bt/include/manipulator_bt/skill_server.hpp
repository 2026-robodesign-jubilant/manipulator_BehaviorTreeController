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

#ifndef MANIPULATOR_BT__SKILL_SERVER_HPP_
#define MANIPULATOR_BT__SKILL_SERVER_HPP_

#include <atomic>
#include <chrono>
#include <functional>
#include <memory>
#include <string>
#include <thread>
#include <utility>

#include "manipulator_bt_msgs/action/run_skill.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_action/rclcpp_action.hpp"

namespace manipulator_bt
{

/**
 * 「アームを動かす関数」を、BT から呼べるスキル（RunSkill アクション）にする.
 *
 * 書くのは2つだけ:
 *   run  … 動作の本体。true で成功、false で失敗。動作の区切りごとに
 *          canceled() を確かめ、true なら false を返して抜ける
 *   stop … 動いている最中のアームを止める（MoveGroupInterface::stop など）。
 *          取り消しが来たときに別のスレッドから呼ばれる。run が canceled() で
 *          取り消しに気づくか run が返るまで、繰り返し呼ばれる（計画中に届いた
 *          取り消しで、そのあと動き出した軌道も止めるため）。何度呼ばれても困らないように書く
 *
 * 同時に実行する goal は1つだけ。実行中に届いた goal は拒否する。
 */
class SkillServer
{
public:
  using Action = manipulator_bt_msgs::action::RunSkill;
  using GoalHandle = rclcpp_action::ServerGoalHandle<Action>;

  // run に渡す。取り消されたかを調べ、いまの状態を feedback で知らせる
  class Context
  {
public:
    explicit Context(std::shared_ptr<GoalHandle> goal_handle)
    : goal_handle_(std::move(goal_handle)) {}

    bool canceled() const
    {
      if (goal_handle_->is_canceling()) {
        cancel_seen_ = true;
      }
      return cancel_seen_;
    }

    // run が取り消しに気づいたら true。そのあとは run に任せ、stop を呼び続けない
    bool cancel_seen() const {return cancel_seen_;}

    void feedback(const std::string & state)
    {
      auto msg = std::make_shared<Action::Feedback>();
      msg->state = state;
      goal_handle_->publish_feedback(msg);
    }

private:
    std::shared_ptr<GoalHandle> goal_handle_;
    mutable std::atomic<bool> cancel_seen_{false};
  };

  using Run = std::function<bool(Context &)>;
  using Stop = std::function<void()>;

  SkillServer(rclcpp::Node::SharedPtr node, const std::string & action_name, Run run, Stop stop)
  : node_(std::move(node)), run_(std::move(run)), stop_(std::move(stop))
  {
    server_ = rclcpp_action::create_server<Action>(
      node_, action_name,
      [this](const rclcpp_action::GoalUUID &, std::shared_ptr<const Action::Goal>) {
        if (busy_) {
          RCLCPP_WARN(node_->get_logger(), "実行中なので新しい goal を拒否する");
          return rclcpp_action::GoalResponse::REJECT;
        }
        busy_ = true;
        return rclcpp_action::GoalResponse::ACCEPT_AND_EXECUTE;
      },
      [this](std::shared_ptr<GoalHandle>) {
        RCLCPP_INFO(node_->get_logger(), "取り消しを受けたので止める");
        stop_();
        return rclcpp_action::CancelResponse::ACCEPT;
      },
      [this](std::shared_ptr<GoalHandle> goal_handle) {
        // 動作は時間がかかるので、コールバックを塞がないよう別スレッドで実行する
        std::thread([this, goal_handle]() {execute(goal_handle);}).detach();
      });
    RCLCPP_INFO(node_->get_logger(), "スキル %s を提供中", action_name.c_str());
  }

private:
  void execute(std::shared_ptr<GoalHandle> goal_handle)
  {
    Context context(goal_handle);
    auto result = std::make_shared<Action::Result>();

    // 取り消しが計画中に届くと、そのときの stop は空振りし、計画のあとに動き出した
    // 軌道は止まらない。run が取り消しに気づくまでは stop を繰り返す
    std::atomic<bool> done{false};
    std::thread watcher([this, &goal_handle, &context, &done]() {
        while (!done) {
          std::this_thread::sleep_for(std::chrono::milliseconds(50));
          if (!done && goal_handle->is_canceling() && !context.cancel_seen()) {
            stop_();
          }
        }
      });

    bool ok = false;
    try {
      ok = run_(context);
    } catch (const std::exception & e) {
      result->message = e.what();
    }
    done = true;
    watcher.join();

    if (goal_handle->is_canceling()) {
      result->message = "取り消した";
      goal_handle->canceled(result);
    } else if (ok) {
      result->message = "成功";
      goal_handle->succeed(result);
    } else {
      if (result->message.empty()) {
        result->message = "動作に失敗した";
      }
      goal_handle->abort(result);
    }
    RCLCPP_INFO(node_->get_logger(), "終了: %s", result->message.c_str());
    busy_ = false;
  }

  rclcpp::Node::SharedPtr node_;
  Run run_;
  Stop stop_;
  rclcpp_action::Server<Action>::SharedPtr server_;
  std::atomic<bool> busy_{false};
};

}  // namespace manipulator_bt

#endif  // MANIPULATOR_BT__SKILL_SERVER_HPP_
