# 使い方: 単一ノードを BT から呼べるスキルにする

crane_x7_examples のような「起動したら1回動いて終わる」単一ノードを、BT から呼べる
スキルに書き換える手順。C++ と Python のどちらでも同じ考え方で書ける。

仕組みの説明は [architecture.md](architecture.md) を参照。

## 先に知っておく言葉

このドキュメントに出てくる言葉のうち、アームのノードを書くだけなら使わずに済んでいたもの。

| 言葉 | 意味 | このリポジトリでは |
|---|---|---|
| アクション | 「時間のかかる処理を頼み、途中経過と結果を受け取る」ROS 2 の通信。topic（送りっぱなし）や service（すぐ返る）と違い、**途中で取り消せる** | BT がスキルを呼ぶのに使う（`RunSkill`） |
| goal | アクションで「これをやって」と頼むこと | BT がスキルに送る |
| result | アクションの結果。成功（SUCCEEDED）・失敗（ABORTED）・取り消し（CANCELED）の状態つき | スキルが `run` の戻り値から返す |
| cancel（取り消し） | 実行中の goal を「やめて」と頼むこと | BT が割り込むときに送る。スキルは `stop` で応える |
| executor | ノードのコールバック（topic を受けた、goal が来た、など）を呼ぶ係 | `MultiThreadedExecutor` を使う |
| スレッド | プログラムの中で同時に進む処理の流れ。1本なら1つずつ、2本なら同時に2つ進む | 「アームを動かす」と「取り消しを受ける」を同時に進めるために2本以上要る |
| BT の tick | 木を1回評価すること。`bt_executor` が1秒に10回行う | ― |
| BT の halt | 実行中のノードを止めること。`{mode}` が変わったときなどに起きる | halt された `RunSkill` が cancel を送る |

## 何が変わるか

動作そのもの（どこへ、どう動かすか）は変わらない。変わるのは「いつ・何回・どう止めるか」の部分だけ。

| # | BT なし | BT あり | なぜ変えるか |
|---|---|---|---|
| 1 | spin を1つのスレッドで回す | `MultiThreadedExecutor` で回す | 動作中も取り消しを受け付けるため。1つのスレッドだと、動作が終わるまで取り消しが届かない |
| 2 | `main` に動作をそのまま書く | 動作を関数（`run`）にして `SkillServer` に渡す | 起動時に1回ではなく、BT に呼ばれるたびに実行するため |
| 3 | 動作の結果を見ない | 成否を `return` で返す | BT は成功・失敗で次を決める |
| 4 | ― | 止める関数（`stop`）を書く | BT に割り込まれたとき、動作を止めるため |

手順が複数ある動作（pick and place など）では、もう1つ、**手順の区切りごとに取り消しを確かめる**処理が加わる。

### 動き方の違い

BT なしのノードは、起動すると1回動いて終わる。BT ありのノード（スキル）は、起動すると
**待ち続け**、BT に頼まれるたびに動く。

```mermaid
graph TB
  subgraph A["BT なし: home_once"]
    A1["ros2 run で起動"] --> A2["main() が始まる"]
    A2 --> A3["arm->move()<br/>home へ動く"]
    A3 --> A4["main() が終わる<br/>プロセスも終わる"]
  end
  subgraph B["BT あり: home_server"]
    B1["launch で起動"] --> B2["SkillServer を作る<br/>goal を待つ"]
    B2 --> B3{"BT から goal が来た"}
    B3 --> B4["run(context) を実行<br/>arm->move()"]
    B4 --> B5["結果を BT に返す"]
    B5 --> B2
  end
```

### 変えた4か所が、動いているときにどこで働くか

図の ①〜④ は、上の表の番号と、下のコードの比較のコメントの番号に対応する。

```mermaid
sequenceDiagram
  participant BT as BT（bt_executor）
  participant EX as ① executor.spin()<br/>（通信の係）
  participant SS as ② SkillServer
  participant RUN as ② run(context)<br/>（動作の係）
  participant ARM as MoveIt
  BT->>EX: goal（home をやって）
  EX->>SS: goal を受け付ける
  SS->>RUN: 別のスレッドで run を始める
  RUN->>ARM: arm->setNamedTarget("home")<br/>arm->move()
  Note over RUN,ARM: move() は動き終わるまで戻らない
  ARM-->>RUN: 動き終わった
  RUN-->>SS: ③ return true（成功）
  SS-->>BT: result（SUCCEEDED）
  Note over BT,ARM: ここからは割り込まれた場合
  BT->>EX: cancel（やめて）
  EX->>SS: cancel を受け付ける
  SS->>ARM: ④ stop() で止める
  ARM-->>RUN: move() が失敗として戻る
  RUN-->>SS: ③ return false
  SS-->>BT: result（CANCELED）
```

ポイントは、**① 通信の係と ② 動作の係が別々に動いている**こと。`move()` が動き終わるのを
待っている間も、通信の係が cancel を受け取れるので、④ `stop()` で途中で止められる。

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

### なぜ MultiThreadedExecutor が要るのか（①）

コードの中でスレッドがどう分かれているかを図にする。

```mermaid
graph LR
  subgraph T0["main のスレッド"]
    M1["SkillServer server(...)<br/>を作る"] --> M2["spin_thread.join()<br/>ここで待ち続ける"]
  end
  subgraph T1["spin_thread（executor.spin()）<br/>MultiThreadedExecutor なので中で複数のスレッドが動く"]
    S1["goal を受け付ける"]
    S2["cancel を受け付ける<br/>→ stop() を呼ぶ"]
    S3["MoveIt からの返事を受け取る"]
  end
  subgraph T2["SkillServer が goal ごとに立てるスレッド"]
    R1["run(context)<br/>arm->move() で待つ"]
  end
  S1 -- "スレッドを立てる" --> R1
  S2 -. "stop() で止める" .-> R1
  S3 -. "move() に返事を届ける" .-> R1
```

もし BT なしと同じ `rclcpp::spin(node)`（1本のスレッド）のままだと、MoveIt からの返事を
受け取る処理と cancel を受け付ける処理が順番待ちになる。`MultiThreadedExecutor` にすると、
`run` が `move()` で待っている間も、cancel をすぐに受け付けられる。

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

このループの1周ごとの流れと、割り込まれたときにどこで抜けるか:

```mermaid
graph TB
  S["run(context) の始まり<br/>set_constraints()"] --> L{"次の手順はある?<br/>for (... : steps)"}
  L -- ない --> OK["return true<br/>9つの手順を全部終えた"]
  L -- ある --> C{"context.canceled()"}
  C -- "true（取り消された）" --> NG1["return false<br/>次の手順に進まない"]
  C -- false --> F["context.feedback(label)<br/>いまの手順を知らせる"]
  F --> ST["step()<br/>例: move_arm(...) で動く"]
  ST --> R{"step() の結果"}
  R -- "true（動けた）" --> L
  R -- "false（失敗した）" --> NG2["return false"]
  X["stop()<br/>（別のスレッドから）"] -. "動作を止める" .-> ST
  NG1 --> E["ClearOnExit が<br/>関節の制限を外す"]
  NG2 --> E
  OK --> E
```

`stop()` で止められた `step()` は false を返すので、ループは「失敗した」の側から抜ける。
`SkillServer` は、`run` が false を返したときに「取り消し中だったか」を見て、
取り消し中なら CANCELED、そうでなければ ABORTED を BT に返す。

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

C++ 版と Python 版で、同じ役割のコードの対応:

| 役割 | C++ | Python |
|---|---|---|
| ① 複数スレッドで回す | `MultiThreadedExecutor` + `std::thread spin_thread` | `MultiThreadedExecutor` + `executor.spin()` |
| ② 動作を関数にして渡す | ラムダ `[arm](SkillServer::Context & context) {...}` | `def run(context):` |
| ③ 成否を返す | `return static_cast<bool>(arm->move());` | `return status.status == 'SUCCEEDED'` |
| ④ 止める | `[arm]() {arm->stop();}` | `def stop(): execution_manager.stop_execution()` |
| MoveIt に頼む | `arm->setNamedTarget("home")` → `arm->move()` | `arm.set_goal_state(...)` → `arm.plan(...)` → `robot.execute(...)` |

Python 版では、MoveIt の「計画（`plan`）」と「実行（`execute`）」が分かれている。`stop()` で
止められるのは実行の途中だけなので、計画が終わったあとに `context.canceled()` を確かめ、
取り消されていたら実行しない。

```mermaid
graph LR
  P["arm.plan()<br/>計画（止められない）"] --> C{"context.canceled()"}
  C -- true --> N["return False<br/>動かさない"]
  C -- false --> E["robot.execute()<br/>実行（stop() で止められる）"]
  E --> R["return status.status == 'SUCCEEDED'"]
```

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

この XML を木の形で描くと、次のようになる。上から下へ評価され、`Switch2` が `{mode}` の値で
どの枝を動かすかを選ぶ。

```mermaid
graph TB
  SW["Switch2 variable={mode}<br/>case_1=pick case_2=home"]
  SW -- "mode が pick" --> REP["Repeat num_cycles=-1<br/>成功するたびにやり直す"]
  SW -- "mode が home" --> SEQ["Sequence<br/>左から順に"]
  SW -- "それ以外" --> W1["SubTree Wait<br/>何もせずに待つ"]
  REP --> P["RunSkill<br/>action_name=pick_and_place"]
  SEQ --> H["RunSkill<br/>action_name=home"]
  SEQ --> W2["SubTree Wait<br/>何もせずに待つ"]
```

`{mode}` を変えたときに起きること（`pick` から `home` へ）:

```mermaid
sequenceDiagram
  participant U as ros2 topic pub
  participant SW as Switch2
  participant P as RunSkill（pick_and_place）
  participant H as RunSkill（home）
  participant S as スキルのノード
  U->>SW: /bt/mode を home に
  SW->>P: halt（pick の枝を止める）
  P->>S: cancel（pick_and_place をやめて）
  SW->>H: home の枝を始める
  Note over H: アームが使用中なので待つ
  S-->>P: CANCELED（止まった）
  Note over P,H: ここでアームが空く
  H->>S: goal（home をやって）
  S-->>H: SUCCEEDED
  Note over SW,H: Sequence が次の Wait に進み、待ち続ける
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

## run の戻り値が木でどう使われるか

`run` が返した true / false は、アクションの状態を経由して、木の中の `RunSkill` の結果になる。
木はその結果を見て、次に何をするかを決める。

```mermaid
graph LR
  subgraph SKILL["スキルのノード"]
    R1["run が true を返した"]
    R2["run が false を返した<br/>（取り消し中ではない）"]
    R3["run が false を返した<br/>（取り消し中）"]
  end
  subgraph ACT["アクションの状態"]
    A1["SUCCEEDED"]
    A2["ABORTED"]
    A3["CANCELED"]
  end
  subgraph TREE["木の中の RunSkill"]
    T1["SUCCESS"]
    T2["FAILURE"]
    T3["（もう止められているので<br/>結果は使われない）"]
  end
  R1 --> A1 --> T1
  R2 --> A2 --> T2
  R3 --> A3 --> T3
```

| `RunSkill` の結果 | `Repeat` の中だと | `Sequence` の中だと | `Fallback` の中だと |
|---|---|---|---|
| SUCCESS | もう一度やる | 次の子へ進む | そこで成功として終わる |
| FAILURE | `Repeat` も失敗で終わる | `Sequence` も失敗で終わる | 次の子（別の手）を試す |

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
