# manipulator_BehaviorTreeController

CRANE-X7 を動かすノードは書けるけれど、状態遷移（「この条件ならこの動作に切り替える」）を
書くのは難しい、という人のための最小構成の BT（ビヘイビアツリー）。

動作（スキル）はこれまでどおり1つずつノードとして書き、どの動作をいつ動かすかは
XML の木で書く。木を回す部分と「アームを同時に2つの動作で動かさない」管理は
このリポジトリが受け持つ。

ROS 2 Jazzy / [BehaviorTree.CPP](https://github.com/BehaviorTree/BehaviorTree.CPP) v4（Nav2 の BT と同じもの）/ MoveIt

## 最小の例: pick and place と home を切り替える

```bash
# 実機なし（模擬ハードウェア）
ros2 launch manipulator_bt_crane_x7 sim.launch.py use_rviz:=false

# 別の端末で切り替える
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: pick}"   # pick and place を繰り返す
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: home}"   # home へ戻って待つ
```

pick and place の途中で `home` に切り替えると、pick and place を取り消し、アームが
止まりきってから home へ動く。

実機では、先に `ros2 launch crane_x7_examples demo.launch.py port_name:=/dev/ttyUSB0` を
起動し、`ros2 launch manipulator_bt_crane_x7 bt.launch.py` でスキルと BT を起動する。

## 構成

```mermaid
graph LR
  PUB["ros2 topic pub<br/>/bt/mode"] -- "/bt/mode" --> BT["bt_executor<br/>木: pick_and_home.xml"]
  BT == "RunSkill" ==> PP["pick_and_place_server"]
  BT == "RunSkill" ==> HM["home_server"]
  PP -- MoveGroupInterface --> MG["move_group"]
  HM -- MoveGroupInterface --> MG
  MG == FollowJointTrajectory ==> CTRL["crane_x7_arm_controller"]
```

| パッケージ | 中身 |
|---|---|
| `manipulator_bt_msgs` | スキルを呼ぶ共通のアクション `RunSkill`（成否だけを返す） |
| `manipulator_bt` | 木を回す `bt_executor` と、スキルを呼ぶ BT ノード `RunSkill` |
| `manipulator_bt_crane_x7` | CRANE-X7 のスキル2つ（pick and place、home）、木、起動ファイル |

MoveIt の計画・実行は move_group 1つが行い、各スキルはそこへ頼むだけ
（crane_x7_examples と同じ `MoveGroupInterface`）。

## 木の書き方

[manipulator_bt_crane_x7/trees/pick_and_home.xml](manipulator_bt_crane_x7/trees/pick_and_home.xml):

```xml
<Switch2 variable="{mode}" case_1="pick" case_2="home">
  <Repeat num_cycles="-1">                      <!-- mode = pick -->
    <RunSkill action_name="pick_and_place"/>
  </Repeat>
  <Sequence>                                    <!-- mode = home -->
    <RunSkill action_name="home"/>
    <SubTree ID="Wait"/>
  </Sequence>
  <SubTree ID="Wait"/>                          <!-- それ以外 -->
</Switch2>
```

- `{mode}` は topic `/bt/mode` の値（`bt_executor` が書き込む）
- `Switch2` は `switch` 文と同じ。`{mode}` が変わると、動いている子を止めて別の子を始める
- `<RunSkill action_name="..."/>` でスキルを名前で呼ぶ。スキルが成功すれば SUCCESS、失敗すれば FAILURE

よく使う BehaviorTree.CPP の標準ノード:

| やりたいこと | ノード |
|---|---|
| 順番に実行する | `Sequence` |
| 成功するまで順に試す（失敗したら別の手） | `Fallback` |
| 値で分岐する（switch 文） | `Switch2`、`Switch3` ... |
| 繰り返す（-1 で無限） | `Repeat num_cycles` |
| 失敗したらやり直す | `RetryUntilSuccessful num_attempts` |
| 待つ | `Sleep msec` |

## スキルを足す

スキルは「アームを動かす関数」を `SkillServer` に渡したノード。C++ の BT ノードを書く必要はない。
いちばん短い例が [home_server.cpp](manipulator_bt_crane_x7/src/home_server.cpp):

```cpp
SkillServer server(
  node, "home",                                     // スキルの名前（木の action_name）
  [arm](SkillServer::Context & context) {           // 動作の本体。true で成功
    arm->setNamedTarget("home");
    return static_cast<bool>(arm->move());
  },
  [arm]() {arm->stop();});                          // 取り消されたときに止める
```

1. crane_x7_examples のような単一ノードの `main` の中身を、`run`（上の2つ目の関数）に移す
2. 動作の区切りごとに `context.canceled()` を確かめ、true なら false を返して抜ける
   （[pick_and_place_server.cpp](manipulator_bt_crane_x7/src/pick_and_place_server.cpp) を参照）
3. `stop` で、動いている最中のアームを止める（`MoveGroupInterface::stop()`）
4. `CMakeLists.txt` の `foreach(skill ...)` に足し、起動ファイルで起動する
5. 木に `<RunSkill action_name="スキルの名前"/>` と書く

## アームを同時に動かさない仕組み

コントローラは、新しい軌道が届くと動いている軌道を捨てて新しいほうに従う。2つの動作が
同時にアームを動かすと、互いに上書きし合う。そこで BT 側でアームの使用中を管理する。

- `RunSkill` は既定で資源 `arm` を使う。`arm` が使用中なら、空くまで待ってから始める
- 割り込まれた（halt された）`RunSkill` は、スキルを取り消し、**スキルが止まりきるまで
  `arm` を手放さない**。次の動作は前の動作が止まってから動き出す
- 取り消しが `release_timeout`（既定 5 秒）を過ぎても終わらなければ、警告を出して手放す
- アームを使わないスキルは `<RunSkill action_name="..." resource=""/>` にすると並行して動ける

BT を通らずにアームを動かすもの（RViz の MotionPlanning パネルで計画・実行する、
crane_x7_examples を同時に動かす、など）はこの管理の外にあるので、BT を動かしている
間は使わないこと。

### bt_executor のパラメータ

| パラメータ | 既定 | 意味 |
|---|---|---|
| `tree_file` | （必須） | 実行する木の XML |
| `initial_mode` | `home` | `/bt/mode` が届くまでの `{mode}` |
| `tick_rate_hz` | 10.0 | 木を評価する周期 |
| `release_timeout` | 5.0 | 割り込んだスキルが止まるのを待つ上限 [s] |
| `groot_port` | 1667 | [Groot2](https://www.behaviortree.dev/groot/) で実行中の木を見るときのポート。0 で無効 |

### RunSkill のポート

| ポート | 既定 | 意味 |
|---|---|---|
| `action_name` | （必須） | 呼ぶスキルの名前 |
| `resource` | `arm` | 同時に使えない資源。空なら制限しない |
| `server_timeout` | 10.0 | スキルのサーバが起動するまで待つ時間 [s] |

## ビルド

CRANE-X7 のパッケージ（crane_x7_ros、crane_x7_description）は `deps.repos` に入っている。

```bash
cd <ワークスペース>/src
git clone https://github.com/2026-robodesign-jubilant/manipulator_BehaviorTreeController.git
vcs import . < manipulator_BehaviorTreeController/deps.repos
cd .. && rosdep install -r -y -i --from-paths src
colcon build --symlink-install
```

チームのワークスペース（robodesign2026_jubilant）では `team.repos` が CRANE-X7 を取り込むので、
`deps.repos` は使わない（二重に取り込むと colcon が止まる）。
