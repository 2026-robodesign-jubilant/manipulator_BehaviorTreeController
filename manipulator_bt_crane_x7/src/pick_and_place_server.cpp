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

// crane_x7_examples の pick_and_place を、BT から呼べるスキルにしたもの。
// 動作の手順は元の例と同じ。違うのは次の2点だけ:
//   - main で1回動かす代わりに、goal が来るたびに run() を実行する
//   - 手順の区切りごとに取り消されたかを確かめ、止める関数 stop() を用意する

#include <functional>
#include <memory>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include "angles/angles.h"
#include "geometry_msgs/msg/pose.hpp"
#include "manipulator_bt_crane_x7/skill_server.hpp"
#include "moveit/move_group_interface/move_group_interface.hpp"
#include "rclcpp/rclcpp.hpp"
#include "tf2_geometry_msgs/tf2_geometry_msgs.hpp"

using MoveGroupInterface = moveit::planning_interface::MoveGroupInterface;
using manipulator_bt_crane_x7::SkillServer;

class PickAndPlace
{
public:
  // グリッパの開閉角度
  inline static const double GRIPPER_OPEN = angles::from_degrees(60.0);
  inline static const double GRIPPER_GRASP = angles::from_degrees(20.0);

  // アプローチ・退避時の高さ [m]
  static constexpr double LIFTING_HEIGHT = 0.3;
  // 掴む位置と置く位置 [m]。手先は真下を向ける（roll -180, yaw -90 [deg]）
  static constexpr double PICK_X = 0.2;
  static constexpr double PICK_Y = 0.0;
  static constexpr double PLACE_X = 0.2;
  static constexpr double PLACE_Y = 0.2;
  static constexpr double GRASP_Z = 0.13;

  explicit PickAndPlace(rclcpp::Node::SharedPtr node)
  {
    arm_ = std::make_shared<MoveGroupInterface>(node, "arm");
    arm_->setMaxVelocityScalingFactor(1.0);
    arm_->setMaxAccelerationScalingFactor(1.0);
    gripper_ = std::make_shared<MoveGroupInterface>(node, "gripper");
  }

  // 1回分のピック＆プレース。取り消されるか失敗したら false
  bool run(SkillServer::Context & context)
  {
    // 肘が机や自身に突っ込む解を抑える。途中で抜けても必ず外す
    set_constraints();
    struct ClearOnExit
    {
      PickAndPlace * self;
      ~ClearOnExit() {self->arm_->clearPathConstraints();}
    } clear_on_exit{this};

    const std::vector<std::pair<std::string, std::function<bool()>>> steps = {
      {"グリッパを開く", [this] {return move_gripper(GRIPPER_OPEN);}},
      {"物体の上へ", [this] {return move_arm(PICK_X, PICK_Y, LIFTING_HEIGHT);}},
      {"下ろす", [this] {return move_arm(PICK_X, PICK_Y, GRASP_Z);}},
      {"掴む", [this] {return move_gripper(GRIPPER_GRASP);}},
      {"持ち上げる", [this] {return move_arm(PICK_X, PICK_Y, LIFTING_HEIGHT);}},
      {"置く位置の上へ", [this] {return move_arm(PLACE_X, PLACE_Y, LIFTING_HEIGHT);}},
      {"下ろす", [this] {return move_arm(PLACE_X, PLACE_Y, GRASP_Z);}},
      {"離す", [this] {return move_gripper(GRIPPER_OPEN);}},
      {"持ち上げる", [this] {return move_arm(PLACE_X, PLACE_Y, LIFTING_HEIGHT);}},
    };
    for (const auto & [label, step] : steps) {
      if (context.canceled()) {
        return false;
      }
      context.feedback(label);
      if (!step()) {
        return false;
      }
    }
    return true;
  }

  // 動いている最中のアームとグリッパを止める（取り消し用）
  void stop()
  {
    arm_->stop();
    gripper_->stop();
  }

private:
  bool move_arm(double x, double y, double z)
  {
    geometry_msgs::msg::Pose pose;
    pose.position.x = x;
    pose.position.y = y;
    pose.position.z = z;
    tf2::Quaternion q;
    q.setRPY(angles::from_degrees(-180.0), 0.0, angles::from_degrees(-90.0));
    pose.orientation = tf2::toMsg(q);
    arm_->setPoseTarget(pose);
    return static_cast<bool>(arm_->move());
  }

  bool move_gripper(double angle)
  {
    auto joint_values = gripper_->getCurrentJointValues();
    joint_values[0] = angle;
    gripper_->setJointValueTarget(joint_values);
    return static_cast<bool>(gripper_->move());
  }

  void set_constraints()
  {
    moveit_msgs::msg::Constraints constraints;
    constraints.name = "arm_constraints";
    moveit_msgs::msg::JointConstraint joint_constraint;
    joint_constraint.joint_name = "crane_x7_lower_arm_fixed_part_joint";
    joint_constraint.tolerance_above = angles::from_degrees(30);
    joint_constraint.tolerance_below = angles::from_degrees(30);
    joint_constraint.weight = 1.0;
    constraints.joint_constraints.push_back(joint_constraint);
    joint_constraint.joint_name = "crane_x7_upper_arm_revolute_part_twist_joint";
    joint_constraint.weight = 0.8;
    constraints.joint_constraints.push_back(joint_constraint);
    arm_->setPathConstraints(constraints);
  }

  std::shared_ptr<MoveGroupInterface> arm_;
  std::shared_ptr<MoveGroupInterface> gripper_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::NodeOptions options;
  options.automatically_declare_parameters_from_overrides(true);
  auto node = rclcpp::Node::make_shared("pick_and_place_server", options);

  // MoveGroupInterface は動作の完了を待つ間も spin が要るので、複数スレッドで回す
  rclcpp::executors::MultiThreadedExecutor executor;
  executor.add_node(node);
  std::thread spin_thread([&executor]() {executor.spin();});

  PickAndPlace controller(node);
  SkillServer server(
    node, "pick_and_place",
    [&controller](SkillServer::Context & context) {return controller.run(context);},
    [&controller]() {controller.stop();});

  spin_thread.join();
  rclcpp::shutdown();
  return 0;
}
