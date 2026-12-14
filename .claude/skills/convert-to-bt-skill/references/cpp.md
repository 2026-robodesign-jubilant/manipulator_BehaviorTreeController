# C++（MoveGroupInterface）でスキル版を足す

完成形のサンプル: manipulator_BehaviorTreeController の `examples/cpp/template/`
（`src/home_server.cpp`、`src/pick_and_place_server.cpp`、`CMakeLists.txt`、`launch/bt.launch.py`）。
ワークスペースにあれば読んで、そこに合わせる。

## 目次

1. SkillServer の使い方
2. 元の実行ファイルを残してスキル版を足す（ファイルの分け方）
3. 短い動作（1手で終わる）: 元と、スキル版の main
4. 手順が多い動作
5. 動き続けるノード（タイマーで追従など）
6. ビルドの設定
7. launch

## 1. SkillServer の使い方

```cpp
#include "manipulator_bt/skill_server.hpp"
using manipulator_bt::SkillServer;

SkillServer server(
  node,                                        // rclcpp::Node::SharedPtr
  "スキルの名前",                                // 木の action_name。アクション名になる
  [&](SkillServer::Context & context) -> bool {  // run: 動作の本体。成功なら true
    context.canceled();                        //   取り消されたか
    context.feedback("いまの手順");              //   いま何をしているか（ログ・確認用）
    return true;
  },
  [&]() { /* stop: 動いている最中のアームを止める。別スレッドから呼ばれる */ });
```

- `run` は goal ごとに別スレッドで実行される。実行中に届いた goal は拒否される
- `run` が投げた例外は ABORTED として返る（サーバは落ちない）
- `run` が返ったとき、取り消し中なら CANCELED、true なら SUCCEEDED、false なら ABORTED を BT に返す
- `stop` は、取り消しのあと `run` が `context.canceled()` で気づくか返るまで、0.05 秒ごとに繰り返し呼ばれる
  （`move()` の計画中に届いた取り消しで、計画のあとに動き出した軌道も止めるため）。何度呼ばれても困らない処理にする
  （`MoveGroupInterface::stop()` はそのままでよい）。`run` の側でこの隙間を埋める処理は書かなくてよい
- `server` は spin している間ずっと生きている必要がある（`main` のローカル変数でよい。`spin_thread.join()` より前に作る）

## 2. 元の実行ファイルを残してスキル版を足す（ファイルの分け方）

元のファイルにクラスと `main` が同居していたら、クラスをヘッダに移し、`main` を2つ用意する。

```
src/pose_groupstate.cpp           元のファイル。クラスを取り除き、ヘッダを include して main だけ残す
include/my_pkg/pose_groupstate.hpp  クラス（動作の中身）。元の関数に加えて run / stop を持つ
src/pose_groupstate_server.cpp    新しいファイル。ヘッダを include して、スキル版の main を書く
```

```cpp
// include/my_pkg/pose_groupstate.hpp（動作の中身。両方の main から使う）
#pragma once
#include <functional>
#include <memory>
#include <string>
#include <utility>
#include <vector>
#include "manipulator_bt/skill_server.hpp"
#include "moveit/move_group_interface/move_group_interface.hpp"

class PoseGroupstate
{
public:
  explicit PoseGroupstate(rclcpp::Node::SharedPtr node);   // 元のコンストラクタのまま

  // 元からある関数。結果を捨てていたら bool を返すように変える（元の main は無視すればよい）
  bool move_arm_to_named_pose(const std::string & name);

  // スキル版が使う。元の main が並べていた順番を、取り消しを確かめながら実行する
  bool run(manipulator_bt::SkillServer::Context & context);
  void stop();

private:
  std::shared_ptr<moveit::planning_interface::MoveGroupInterface> move_group_arm_;
};
```

元の `main` は、今までどおりの順に関数を呼ぶ（起動時の home 移動なども残す）。スキル版の `main` は
`SkillServer` を作って goal を待つ。どちらも同じクラスを使うので、動作の中身は1か所だけ。

ヘッダにせず、クラスを1つの `.cpp` に置いて両方の実行ファイルでコンパイルしてもよい（小さいノードならその方が簡単）。
いずれにしても **元の実行ファイル名と動きは変えない**。

## 3. 短い動作: 元と、スキル版の main

**元の実行ファイル**（crane_x7_examples 風。動きは変えずに残す）:

```cpp
int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::NodeOptions options;
  options.automatically_declare_parameters_from_overrides(true);
  auto node = rclcpp::Node::make_shared("home_once", options);
  std::thread spin_thread([node]() {rclcpp::spin(node);});

  auto arm = std::make_shared<MoveGroupInterface>(node, "arm");
  arm->setNamedTarget("home");
  arm->move();

  rclcpp::shutdown();
  spin_thread.join();
  return 0;
}
```

**スキル版の実行ファイル**（新しく足す `home_server.cpp`）:

```cpp
int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::NodeOptions options;
  options.automatically_declare_parameters_from_overrides(true);
  auto node = rclcpp::Node::make_shared("home_server", options);

  // 1. 複数スレッドで回す（動作中も cancel を受け付けるため）
  rclcpp::executors::MultiThreadedExecutor executor;
  executor.add_node(node);
  std::thread spin_thread([&executor]() {executor.spin();});

  auto arm = std::make_shared<MoveGroupInterface>(node, "arm");

  SkillServer server(
    node, "home",
    [arm](SkillServer::Context & context) {        // 2. 動作を関数にする
      context.feedback("home へ移動");
      arm->setNamedTarget("home");                 //    中身は元のまま
      return static_cast<bool>(arm->move());       // 3. 成否を返す
    },
    [arm]() {arm->stop();});                       // 4. 止める

  spin_thread.join();                              // 終わらずに goal を待ち続ける
  rclcpp::shutdown();
  return 0;
}
```

`MoveGroupInterface` は spin が回っている状態で作る（元の例と同じく、spin のスレッドを先に立てる）。

## 4. 手順が多い動作

元の `main` に並んでいた動作を、「名前と関数の組」の列にする。

```cpp
bool run(SkillServer::Context & context)
{
  // 途中で抜けても関節の制限を必ず外す
  set_constraints();
  struct ClearOnExit
  {
    MyController * self;
    ~ClearOnExit() {self->arm_->clearPathConstraints();}
  } clear_on_exit{this};

  const std::vector<std::pair<std::string, std::function<bool()>>> steps = {
    {"グリッパを開く", [this] {return move_gripper(GRIPPER_OPEN);}},
    {"物体の上へ",     [this] {return move_arm(PICK_X, PICK_Y, LIFTING_HEIGHT);}},
    // ...元の main と同じ順に並べる
  };
  for (const auto & [label, step] : steps) {
    if (context.canceled()) {
      return false;          // 取り消されていたら次へ進まない
    }
    context.feedback(label);
    if (!step()) {
      return false;          // 失敗（stop() で止められた場合も）
    }
  }
  return true;
}

void stop()
{
  arm_->stop();              // どちらが動いているか分からないので両方止める
  gripper_->stop();
}
```

元の補助関数（`move_arm_to_pose` など）が `void` で `move()` の結果を捨てていたら、
`bool` を返すように変える（`return static_cast<bool>(arm_->move());`）。

## 5. 動き続けるノード（タイマーで追従など）

タイマーのコールバックで「見る → 判断 → 動く」を繰り返していたノードは、そのループをクラスの `run` に書き、
**終わる条件** を足す。「見る」「判断する」「動く」はクラスの関数に分け、元のタイマーのコールバックと `run` の両方から呼ぶ。
元の実行ファイルはタイマーで動き続けるまま残し、スキル版の実行ファイルにはタイマーを作らない（BT に呼ばれていないときは動かない）。

```cpp
bool run(SkillServer::Context & context)
{
  const auto period = std::chrono::milliseconds(500);   // 元のタイマーの周期
  auto stable_since = std::optional<rclcpp::Time>{};
  auto last_seen = node_->now();

  while (rclcpp::ok()) {
    if (context.canceled()) {
      return false;
    }
    auto target = lookup_target();          // 元の on_timer の前半
    if (!target) {
      if ((node_->now() - last_seen).seconds() > lost_timeout_) {
        return false;                       // 見失った → 失敗
      }
    } else {
      last_seen = node_->now();
      if (needs_to_move(*target)) {         // 元の on_timer の判断
        stable_since.reset();
        if (!move_to(*target)) {
          return false;
        }
      } else {
        stable_since = stable_since.value_or(node_->now());
        if ((node_->now() - *stable_since).seconds() >= settle_time_) {
          return true;                      // 一定時間動かずに済んだ → 成功
        }
      }
    }
    std::this_thread::sleep_for(period);
  }
  return false;
}
```

`settle_time_`、`lost_timeout_` などはノードのパラメータにする。前回の目標を覚えていて
「動かなくてよい」と判断する仕組みがあるなら、`run` の始めでその記憶を捨てる
（前回の goal のあとに別のスキルがアームを動かしているかもしれないため）。

## 6. ビルドの設定

`CMakeLists.txt`:

```cmake
find_package(manipulator_bt REQUIRED)
find_package(moveit_ros_planning_interface REQUIRED)
find_package(rclcpp REQUIRED)

# 元の実行ファイル（設定はそのまま。クラスをヘッダに移したら include を足す）
add_executable(pose_groupstate src/pose_groupstate.cpp)
target_include_directories(pose_groupstate PRIVATE include)
...

# スキル版の実行ファイル（足す）
add_executable(pose_groupstate_server src/pose_groupstate_server.cpp)
target_include_directories(pose_groupstate_server PRIVATE include)
target_compile_features(pose_groupstate_server PUBLIC cxx_std_17)
target_link_libraries(pose_groupstate_server
  manipulator_bt::skill_server
  moveit_ros_planning_interface::moveit_move_group_interface
  rclcpp::rclcpp)
install(TARGETS pose_groupstate pose_groupstate_server DESTINATION lib/${PROJECT_NAME})
```

クラスのヘッダが `manipulator_bt/skill_server.hpp` を include するなら、元の実行ファイルも
`manipulator_bt::skill_server` をリンクする（ヘッダだけのライブラリなので、元の動きには影響しない）。

`package.xml`:

```xml
<depend>manipulator_bt</depend>
<depend>moveit_ros_planning_interface</depend>
<depend>rclcpp</depend>
```

`manipulator_bt::skill_server` をリンクすれば、`rclcpp_action` と `manipulator_bt_msgs` も付いてくる。

## 7. launch

```python
from crane_x7_description.robot_description_loader import RobotDescriptionLoader
from moveit_configs_utils import MoveItConfigsBuilder

moveit_config = MoveItConfigsBuilder('crane_x7').to_moveit_configs()
moveit_config.robot_description = {'robot_description': RobotDescriptionLoader().load()}

Node(
    package='my_package',
    executable='pose_groupstate_server',   # スキル版の実行ファイル
    output='screen',
    parameters=[moveit_config.to_dict(), {'settle_time': 1.5}],
)
```

`MoveGroupInterface` は move_group に頼むので、move_group が動いている前提
（実機なら `ros2 launch crane_x7_examples demo.launch.py port_name:=/dev/ttyUSB0`）。
