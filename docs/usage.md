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
| Blackboard | 木の中で使う変数の置き場所。XML では `{名前}` で読む | `bt_executor` が `{mode}` や外部の変数（`{pause}` など）を書く |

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

完成形: [examples/cpp/template/src/home_server.cpp](../examples/cpp/template/src/home_server.cpp)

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

完成形: [examples/cpp/template/src/pick_and_place_server.cpp](../examples/cpp/template/src/pick_and_place_server.cpp)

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

完成形: [examples/python/template/crane_x7_bt_template_py/home.py](../examples/python/template/crane_x7_bt_template_py/home.py)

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

完成形: [examples/python/template/crane_x7_bt_template_py/pick_and_place.py](../examples/python/template/crane_x7_bt_template_py/pick_and_place.py)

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

## 外部の変数を使う（template_use_external）

ここまでの例では、外から木に入る値は `/bt/mode`（文字列）だけだった。ここでは、
**別のノードが流している値（外部の変数）を、木の中の判断に使う**例を示す。

例として、キーボードで2つの値を切り替える。

| キー | 外部の変数 | 木の動き |
|---|---|---|
| `p` | `pause`（true / false） | true の間、pick and place を **1回終えたところで** 止めて待つ（区切りで止まる） |
| `s` | `stop`（true / false） | true になったら、pick and place を **途中でも** 打ち切って home へ戻り、待つ |

サンプル: [examples/cpp/template_use_external](../examples/cpp/template_use_external)（C++）、
[examples/python/template_use_external](../examples/python/template_use_external)（Python）

### 3つの役割

```mermaid
graph LR
  KB["keyboard_input<br/>（外部の変数を流すノード）<br/>BT とは関係ない普通のノード"]
  subgraph EXE["bt_executor"]
    BB[("Blackboard<br/>{pause} {stop}")]
    TREE["木<br/>pick_with_pause_stop.xml<br/>pause == false ?<br/>stop == false ?"]
    BB --> TREE
  end
  SK["スキル<br/>pick_and_place / home<br/>template のものをそのまま使う"]
  KB -- "topic bt/pause<br/>topic bt/stop<br/>（std_msgs/Bool）" --> BB
  TREE == "RunSkill<br/>やって・やめて" ==> SK
```

| 役割 | 何をするか | template からの変更 |
|---|---|---|
| 外部の変数を流すノード（`keyboard_input`） | キーを読んで、`bt/pause`、`bt/stop` に true / false を流す | 新しく書く（BT とは関係のない、普通の publisher） |
| BT（`bt_executor` と木） | 外部の変数を Blackboard に登録し、木の中で条件として使う | `bool_inputs` で変数を登録し、木を書く |
| スキル（`pick_and_place`、`home`） | 頼まれた動作をする | **なし**（template のものをそのまま起動している） |

スキルは `pause` や `stop` のことを知らない。BT に「やめて」と言われたら `stop()` で止まるだけ。

### BT を使わない場合との比較

同じことを BT なしの単一ノードで書くと、判断と割り込みが動作のコードの中に入り込む。

**BT なし**（Python、要点だけ）:

```python
class Worker(Node):
    def __init__(self):
        super().__init__('worker')
        self.pause = False
        self.stop = False
        self.create_subscription(Bool, 'bt/pause', self.on_pause, 10)
        self.create_subscription(Bool, 'bt/stop', self.on_stop, 10)

    def on_pause(self, msg):
        self.pause = msg.data

    def on_stop(self, msg):
        self.stop = msg.data
        if self.stop:
            execution_manager.stop_execution()     # ③ 動いている最中なら止める

    def loop(self):                                 # 別スレッドで回す
        self.move_home()
        while rclpy.ok():
            while self.pause:                       # ① 区切りで止まって待つ
                time.sleep(0.2)
            for step in self.pick_and_place_steps:
                if self.stop:                       # ② 手順ごとに確かめる
                    break
                step()
            if self.stop:                           # ③ 打ち切ったら home へ戻って待つ
                self.move_home()
                while self.stop:
                    time.sleep(0.2)
```

**BT あり**（変数の登録と、木）:

```python
# launch/bt.launch.py（bt_executor のパラメータ）
parameters=[{
    'tree_file': os.path.join(share, 'trees', 'pick_with_pause_stop.xml'),
    'bool_inputs': ['pause', 'stop'],   # topic bt/pause、bt/stop を {pause}、{stop} に入れる
}],
```

```xml
<!-- trees/pick_with_pause_stop.xml -->
<Sequence>
  <RunSkill action_name="home"/>
  <Repeat num_cycles="-1">
    <Sequence>
      <!-- ① 区切りで止まる -->
      <Fallback>
        <ScriptCondition code="pause == false"/>
        <SubTree ID="WaitWhilePaused" _autoremap="true"/>
      </Fallback>
      <!-- ②③ 途中でも止める -->
      <Fallback>
        <ReactiveSequence>
          <ScriptCondition code="stop == false"/>
          <RunSkill action_name="pick_and_place"/>
        </ReactiveSequence>
        <SubTree ID="StopAndWait" _autoremap="true"/>
      </Fallback>
    </Sequence>
  </Repeat>
</Sequence>
```

| | BT なし | BT あり |
|---|---|---|
| 外部の変数を受け取る | 動作のノードが自分で購読する | `bool_inputs` に名前を書くだけ（`bt_executor` が購読して `{pause}` に入れる） |
| ① 区切りで止まる | `while self.pause: sleep` | `ScriptCondition pause == false` + `Fallback` + 待つサブツリー |
| ② 動作中も確かめる | 手順ごとに `if self.stop` を書く | `ReactiveSequence` が毎 tick 確かめる |
| ③ 途中で打ち切る | `stop_execution()` を自分で呼び、ループを抜ける | `ReactiveSequence` が halt → `RunSkill` が取り消す → スキルの `stop()` |
| 打ち切ったあと | `move_home()` と待つ処理を書く | `StopAndWait` サブツリー |
| 動作のコード | 外部の変数の処理と混ざる | 外部の変数を知らない（template のまま） |

### 木の形

```mermaid
graph TB
  S0["Sequence"] --> H0["RunSkill home"]
  S0 --> REP["Repeat（無限）"]
  REP --> S1["Sequence"]
  S1 --> F1["Fallback<br/>① 区切りで止まる"]
  F1 --> C1["ScriptCondition<br/>pause == false"]
  F1 --> W1["WaitWhilePaused<br/>pause が false に戻るまで待つ"]
  S1 --> F2["Fallback<br/>②③ 途中でも止める"]
  F2 --> RS["ReactiveSequence<br/>毎 tick 先頭から確かめる"]
  RS --> C2["ScriptCondition<br/>stop == false"]
  RS --> P["RunSkill pick_and_place"]
  F2 --> W2["StopAndWait<br/>home へ戻り、stop が false に戻るまで待つ"]
```

- **`Fallback` + 条件**: 条件が true（止める必要がない）なら次へ進み、false なら右の子（待つ）を実行する。条件は pick and place を **始める前に1回だけ** 確かめるので、動作の途中では止まらない
- **`ReactiveSequence` + 条件**: 子が動いている間も、**毎 tick 先頭の条件から確かめ直す**。条件が false になると、動いている `RunSkill` を halt する

### pause と stop を切り替えたときの流れ

```mermaid
sequenceDiagram
  participant K as keyboard_input
  participant BT as 木
  participant P as pick_and_place スキル
  participant H as home スキル

  Note over BT,P: pick and place の途中
  K->>BT: p（pause = true）
  Note over BT: いまの pick and place はそのまま続ける
  P-->>BT: 成功（1回分が終わった）
  BT->>BT: pause == false ? → false
  Note over BT: WaitWhilePaused で待つ（アームは止まったまま）
  K->>BT: p（pause = false）
  BT->>P: 次の pick and place
  K->>BT: s（stop = true）
  BT->>P: halt → 取り消し（途中でも止める）
  P-->>BT: 取り消した
  BT->>H: home
  H-->>BT: 成功
  Note over BT: StopAndWait で待つ
  K->>BT: s（stop = false）
  BT->>P: pick and place を再開
```

シミュレーションでは、C++ 版・Python 版とも次のとおり動くことを確認している。

- `pause` を true にしても、動作中の pick and place は最後まで終わり、そこで止まる。false に戻すと再開する
- `stop` を true にすると、pick and place が途中でも 0.04 秒ほどで止まり、home へ戻って待つ。false に戻すと再開する

### 外部の変数の登録のしかた

`bt_executor` のパラメータに、変数の名前を並べる。

| パラメータ | topic | 型 | Blackboard の変数 | 届く前の値 |
|---|---|---|---|---|
| `bool_inputs: [pause, stop]` | `bt/pause`、`bt/stop` | `std_msgs/Bool` | `{pause}`、`{stop}` | `false` |
| `float_inputs: [speed]` | `bt/speed` | `std_msgs/Float64` | `{speed}` | `0.0` |

- topic の名前は `bt/<変数名>` に決まっている。別の名前で流しているノードを使うときは、起動時に付け替える
  （例: `ros2 run my_pkg my_node --ros-args -r /my_value:=/bt/speed`）
- `{変数}` には、最後に届いた値が入っている。木は1秒に10回それを見て判断する
- 外部の変数を流すノードは、0.5 秒ごとなどに今の値を流し直すとよい。`bt_executor` を後から
  起動しても、すぐに今の値が入る（`keyboard_input` はそうしている）

### 木の中での条件の書き方

`ScriptCondition` の `code` に、変数を使った式を書く。式が true なら SUCCESS、false なら FAILURE になる。

| 書きたい条件 | `code` |
|---|---|
| `pause` が false | `pause == false` |
| `speed` が 0.5 以上 | `speed >= 0.5` |
| `speed` が 0.5 未満 | `speed &lt; 0.5`（XML の中では `<` を `&lt;` と書く） |
| 両方 | `pause == false &amp;&amp; speed >= 0.5`（`&&` は `&amp;&amp;` と書く） |

書くときの注意:

- **止めたくない動作は `ReactiveSequence` の外に置く。** 中に置いたものは、条件が崩れると
  途中で止められる。`StopAndWait` の home を外に置いているのはそのため
- **待つ処理（`RetryUntilSuccessful`）の中には `Sleep` を入れる。** 入れないと、条件が満たされ
  ない間、1回の tick の中で回り続けて topic の受信が止まる

### 外部の変数を動作の中身に使いたいとき

外部の変数で「どの動作をするか・いつ止めるか」を決めるのは BT の仕事。一方、「値によって
動き方を変える」（速さを変える、角度を変えるなど）ときは、**スキルが自分で topic を購読する**。
BT は関わらない。

```python
# スキルの中（例: 速さを外部の変数で変える）
self.create_subscription(Float64, 'bt/speed', self.on_speed, 10)

def run(context):
    params.max_velocity_scaling_factor = self.speed
    ...
```

`RunSkill` の goal は空なので、BT からスキルに値を渡す手段は無い。

## 動かす

```bash
# template（/bt/mode で pick と home を切り替える）
ros2 launch crane_x7_bt_template sim.launch.py         # C++ 版（模擬ハードウェア）
ros2 launch crane_x7_bt_template_py sim.launch.py      # Python 版（模擬ハードウェア）
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: pick}"   # 別の端末で
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: home}"

# template_use_external（キーボードで pause と stop を切り替える）
ros2 launch crane_x7_bt_template_external sim.launch.py      # C++ 版（模擬ハードウェア）
ros2 launch crane_x7_bt_template_external_py sim.launch.py   # Python 版（模擬ハードウェア）
ros2 run crane_x7_bt_template_external keyboard_input        # 別の端末で（Python 版なら _py の方）
```

C++ 版と Python 版、template と template_use_external は、同時に起動しないこと
（同じ名前のスキルが2つずつになる）。

`keyboard_input` は端末のキー入力を読むので、launch ではなく別の端末で `ros2 run` で起動する。
