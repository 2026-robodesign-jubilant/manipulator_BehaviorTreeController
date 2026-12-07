# 使い方: 単一ノードを BT から呼べるスキルにする

crane_x7_examples のような「起動したら1回動いて終わる」単一ノードを、BT から呼べる
スキルに書き換える手順。C++ と Python のどちらでも同じ考え方で書ける。

仕組みの説明は [architecture.md](architecture.md) を参照。

## 何が変わるか

動作そのもの（どこへ、どう動かすか）は変わらない。変わるのは「いつ・何回・どう止めるか」の部分だけ。

| # | BT なし | BT あり | なぜ変えるか |
|---|---|---|---|
| 1 | spin を1つのスレッドで回す | `MultiThreadedExecutor` で回す | 動作中も取り消しを受け付けるため。1つのスレッドだと、動作が終わるまで取り消しが届かない |
| 2 | `main` に動作をそのまま書く | 動作を関数（`run`）にして `SkillServer` に渡す | 起動時に1回ではなく、BT に呼ばれるたびに実行するため |
| 3 | 動作の結果を見ない | 成否を `return` で返す | BT は成功・失敗で次を決める |
| 4 | ― | 止める関数（`stop`）を書く | BT に割り込まれたとき、動作を止めるため |

手順が複数ある動作（pick and place など）では、もう1つ、**手順の区切りごとに取り消しを確かめる**処理が加わる。

## C++ の場合

`MoveGroupInterface` を使う（crane_x7_examples と同じ）。MoveIt の本体は move_group 1つで、
各スキルはそこへ頼むだけ。

### 比較（home へ戻る）

`-` の行が BT なし、`+` の行が BT あり、印の無い行はどちらも同じ。比較のため、
完成形のコードから要点だけを抜き出している。

```diff
 int main(int argc, char ** argv)
 {
   rclcpp::init(argc, argv);
   rclcpp::NodeOptions options;
   options.automatically_declare_parameters_from_overrides(true);
-  auto node = rclcpp::Node::make_shared("home_once", options);
+  auto node = rclcpp::Node::make_shared("home_server", options);

-  std::thread spin_thread([node]() {rclcpp::spin(node);});
+  rclcpp::executors::MultiThreadedExecutor executor;          // 1. 複数スレッドで回す
+  executor.add_node(node);
+  std::thread spin_thread([&executor]() {executor.spin();});

   auto arm = std::make_shared<MoveGroupInterface>(node, "arm");
   arm->setMaxVelocityScalingFactor(1.0);
   arm->setMaxAccelerationScalingFactor(1.0);

-  arm->setNamedTarget("home");
-  arm->move();
+  SkillServer server(                                         // 2. 動作を関数にして渡す
+    node, "home",                                             //    スキルの名前（木の action_name）
+    [arm](SkillServer::Context & context) {
+      arm->setNamedTarget("home");                            //    ここは元と同じ
+      return static_cast<bool>(arm->move());                  // 3. 成否を返す
+    },
+    [arm]() {arm->stop();});                                  // 4. 止める

-  rclcpp::shutdown();
-  spin_thread.join();
+  spin_thread.join();                                         // 終わらずに goal を待ち続ける
+  rclcpp::shutdown();
   return 0;
 }
```

追加で必要な include と宣言:

```cpp
#include "manipulator_bt/skill_server.hpp"
using manipulator_bt::SkillServer;
```

`CMakeLists.txt` では `manipulator_bt::skill_server` をリンクする:

```cmake
find_package(manipulator_bt REQUIRED)
target_link_libraries(home_server manipulator_bt::skill_server ...)
```

完成形: [examples/cpp/manipulator_bt_crane_x7/src/home_server.cpp](../examples/cpp/manipulator_bt_crane_x7/src/home_server.cpp)

### 手順が多い動作（pick and place）

手順を「名前と関数の組」の列にし、区切りごとに取り消しを確かめる。

```diff
-  controller.move_gripper_angle(GRIPPER_OPEN);
-  controller.control_arm(PICK_X, PICK_Y, LIFTING_HEIGHT, ...);
-  controller.control_arm(PICK_X, PICK_Y, PICK_Z, ...);
-  controller.move_gripper_angle(GRIPPER_GRASP);
-  // ...
+  const std::vector<std::pair<std::string, std::function<bool()>>> steps = {
+    {"グリッパを開く", [this] {return move_gripper(GRIPPER_OPEN);}},
+    {"物体の上へ",     [this] {return move_arm(PICK_X, PICK_Y, LIFTING_HEIGHT);}},
+    {"下ろす",         [this] {return move_arm(PICK_X, PICK_Y, GRASP_Z);}},
+    {"掴む",           [this] {return move_gripper(GRIPPER_GRASP);}},
+    // ...
+  };
+  for (const auto & [label, step] : steps) {
+    if (context.canceled()) return false;   // 取り消されていたら次へ進まない
+    context.feedback(label);                // いまの手順を知らせる
+    if (!step()) return false;              // 失敗（止められた場合も）なら抜ける
+  }
+  return true;
```

`stop()` ではアームとグリッパの両方を止める（どちらが動いているか分からないため）。

完成形: [examples/cpp/manipulator_bt_crane_x7/src/pick_and_place_server.cpp](../examples/cpp/manipulator_bt_crane_x7/src/pick_and_place_server.cpp)

## Python の場合

`MoveItPy` を使う（crane_x7_examples_py と同じ）。MoveItPy は各スキルが自分の中に持つので、
move_group は要らない。

### 比較（home へ戻る）

```diff
+from manipulator_bt_py import SkillServer
 from moveit.planning import MoveItPy, PlanRequestParameters
 import rclpy
+from rclpy.executors import MultiThreadedExecutor


 def main(args=None):
     rclpy.init(args=args)
+    node = rclpy.create_node('home_server_py')                # スキルを提供する ROS ノード

-    robot = MoveItPy(node_name='home_once')
+    robot = MoveItPy(node_name='home_server_py_moveit')
     arm = robot.get_planning_component('arm')
     params = PlanRequestParameters(robot, 'ompl_rrtc')
+    execution_manager = robot.get_trajectory_execution_manager()

-    arm.set_start_state_to_current_state()
-    arm.set_goal_state(configuration_name='home')
-    plan = arm.plan(single_plan_parameters=params)
-    if plan:
-        robot.execute(plan.trajectory, controllers=[])
+    def run(context):                                          # 2. 動作を関数にする
+        arm.set_start_state_to_current_state()                #    ここは元と同じ
+        arm.set_goal_state(configuration_name='home')
+        plan = arm.plan(single_plan_parameters=params)
+        if not plan or context.canceled():                    #    計画は止められないので後で確かめる
+            return False
+        status = robot.execute(plan.trajectory, controllers=[])
+        return status.status == 'SUCCEEDED'                   # 3. 成否を返す
+
+    def stop():                                                # 4. 止める
+        execution_manager.stop_execution()
+
+    SkillServer(node, 'home', run, stop)
+    executor = MultiThreadedExecutor()                         # 1. 複数スレッドで回す
+    executor.add_node(node)
+    executor.spin()                                            # 終わらずに goal を待ち続ける

     rclpy.shutdown()
```

完成形: [examples/python/manipulator_bt_crane_x7_py/manipulator_bt_crane_x7_py/home.py](../examples/python/manipulator_bt_crane_x7_py/manipulator_bt_crane_x7_py/home.py)

### 手順が多い動作（pick and place）

C++ と同じく、手順の列にして区切りごとに確かめる。関節の制限は `try` / `finally` で必ず外す。

```python
steps = [
    ('グリッパを開く', lambda: self.move_gripper(self.GRIPPER_OPEN)),
    ('物体の上へ', lambda: self.move_arm(self.PICK_X, self.PICK_Y, self.LIFTING_HEIGHT)),
    # ...
]
self.set_constraints()
try:
    for label, step in steps:
        if context.canceled():
            return False
        context.feedback(label)
        if not step():
            return False
    return True
finally:
    self.arm.set_path_constraints(Constraints())   # Jazzy には clear_path_constraints が無い
```

完成形: [examples/python/manipulator_bt_crane_x7_py/manipulator_bt_crane_x7_py/pick_and_place.py](../examples/python/manipulator_bt_crane_x7_py/manipulator_bt_crane_x7_py/pick_and_place.py)

## C++ 版と Python 版の違い

| | C++ | Python |
|---|---|---|
| MoveIt の使い方 | `MoveGroupInterface` で move_group に頼む | `MoveItPy` を各スキルが持つ |
| MoveIt の本体 | move_group 1つ | スキルの数だけ（スキルが増えると重くなる） |
| 止め方 | `MoveGroupInterface::stop()` | `get_trajectory_execution_manager().stop_execution()` |
| 前提として起動するもの | CRANE-X7 と move_group（`demo.launch.py`） | CRANE-X7 のコントローラだけ |
| ライブラリ | `manipulator_bt/skill_server.hpp`（`manipulator_bt::skill_server`） | `manipulator_bt_py`（`from manipulator_bt_py import SkillServer`） |

どちらも同じ `RunSkill` アクションを提供するので、BT からは区別がつかない。C++ のスキルと
Python のスキルを1つの木の中で混ぜて使える。

## 木を書く

スキルは `<RunSkill action_name="スキルの名前"/>` で呼ぶ。C++ でも Python でも同じ。

```xml
<Switch2 variable="{mode}" case_1="pick" case_2="home">
  <Repeat num_cycles="-1">
    <RunSkill action_name="pick_and_place"/>
  </Repeat>
  <Sequence>
    <RunSkill action_name="home"/>
    <SubTree ID="Wait"/>
  </Sequence>
  <SubTree ID="Wait"/>
</Switch2>
```

`{mode}` は topic `/bt/mode` の値。切り替えは:

```bash
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: pick}"
```

よく使う BehaviorTree.CPP の標準ノード:

| やりたいこと | ノード |
|---|---|
| 順番に実行する | `Sequence` |
| 成功するまで順に試す（失敗したら別の手） | `Fallback` |
| 値で分岐する（switch 文） | `Switch2`、`Switch3` ... |
| 繰り返す（-1 で無限） | `Repeat num_cycles` |
| 失敗したらやり直す | `RetryUntilSuccessful num_attempts` |
| 何もせずに待つ | `KeepRunningUntilFailure` + `AlwaysSuccess` |

アームを使わないスキル（読み上げなど）は `resource=""` を付けると、アームのスキルと並行して動ける。

```xml
<RunSkill action_name="speak" resource=""/>
```

## スキルを足す手順のまとめ

1. 単一ノードの `main` の中身を `run` に移す
2. 手順が複数あれば、区切りごとに `context.canceled()` を確かめる
3. `run` の最後で成否を返す
4. `stop` で、動いている最中のアームを止める
5. spin を `MultiThreadedExecutor` にする
6. ビルドの設定に足す（C++ は `CMakeLists.txt`、Python は `setup.py` の `entry_points`）と、起動ファイルで起動する
7. 木に `<RunSkill action_name="スキルの名前"/>` と書く

## 動かす

```bash
# C++ 版（模擬ハードウェア）
ros2 launch manipulator_bt_crane_x7 sim.launch.py

# Python 版（模擬ハードウェア）
ros2 launch manipulator_bt_crane_x7_py sim.launch.py

# 切り替え（別の端末で）
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: pick}"
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: home}"
```

C++ 版と Python 版は、同時に起動しないこと（同じ名前のスキルが2つずつになる）。
