# manipulator_BehaviorTreeController

マニピュレータのスキル（正対・OCR・読み上げ・決まった動き）を BehaviorTree.CPP v4 で組み合わせて動かす。
構成は Nav2 にならい、**BT は流れの指揮だけを担当し、実際の処理は各スキルのアクションサーバに任せる**。

ROS 2 Jazzy / BehaviorTree.CPP 4.10（`ros-jazzy-behaviortree-cpp`）

## パッケージ

| パッケージ | 中身 |
|---|---|
| `manipulator_skill_msgs` | BT から呼ぶスキルのアクション定義。スキル側はこれだけに依存すればよく、BT のコードは知らなくてよい |
| `manipulator_bt` | 木を実行する `bt_executor`、BT ノードのプラグイン、木の XML |
| `manipulator_bt_mocks` | ロボット無しで木を試すための偽のスキルサーバ |

```mermaid
graph LR
  BT["bt_executor<br/>trees/*.xml"] -- AlignToTarget --> A["aruco_follower など"]
  BT -- ReadText --> O["OCR"]
  BT -- Speak --> T["読み上げ"]
  BT -- PlayMotion / MoveToNamedPose --> A
  F["疲労度の配信"] -- /fatigue --> BT
  A -- TF --> BT
```

## スキルとの約束（アクション）

| BT ノード | アクション（既定のサーバ名） | 成功の条件 |
|---|---|---|
| `AlignToTarget` | `AlignToTarget`（`align_to_target`） | 目標の正面で `settle_time` 静止した |
| `ReadText` | `ReadText`（`read_text`） | 読めて、信頼度が `min_confidence` 以上（判定は BT 側） |
| `Speak` | `Speak`（`speak`） | 読み終わった |
| `PlayMotion` | `PlayMotion`（`play_motion`） | 動きが終わった |
| `MoveToNamedPose` | `MoveToNamedPose`（`move_to_named_pose`） | 姿勢に着いた |

サーバ名は各ノードの `server_name` ポートで変えられる。

スキルサーバを実装するときの決まり:

- 失敗したら abort する。BT は SUCCEEDED 以外をすべて FAILURE として扱う
- **取り消し（cancel）に応じる**。疲れたときの割り込みや Ctrl-C で、BT は動作中の goal を取り消す
- rclpy でサーバを書く場合は `MultiThreadedExecutor` と `ReentrantCallbackGroup` を使う。実行中にも取り消し要求を受け取れるようにするため（`manipulator_bt_mocks/mock_skills.py` が例）

条件ノードは topic と TF を読む:

| BT ノード | 読むもの |
|---|---|
| `IsTired` | `/fatigue`（`std_msgs/Float32`、0〜1）。`threshold` 以上なら SUCCESS、値を `fatigue` に書く |
| `IsTargetVisible` | `base_frame` → `target_frame` の TF が `max_age` 以内に更新されていれば SUCCESS |

## 木（XML）

| ファイル | 内容 |
|---|---|
| `manipulator_bt/trees/read_document.xml` | 紙を探す → 正対する → 読む → 読み上げる → 次の紙を待つ、を繰り返す。疲れたら休む |
| `manipulator_bt/trees/template.xml` | **新しい木を作るときの雛形**。使えるノードとポートの一覧、書くときの注意をコメントにまとめてある |
| `manipulator_bt/trees/nodes_model.xml` | Groot2 用のノード定義。Groot2 で木を編集するときに読み込む |

`read_document.xml` では、疲れを2段階で出す。

- `rest_threshold`（0.7）: 読み上げが終わった区切りで休む。動作の途中では止めない
- `exhausted_threshold`（1.0）: 作業を途中で打ち切って休む。動作中の goal は取り消される

ノードを足したり変えたりしたら、`nodes_model.xml` を作り直す:

```bash
ros2 run manipulator_bt bt_executor --ros-args -p dump_models_path:=$(pwd)/manipulator_bt/trees/nodes_model.xml
```

## ビルド

```bash
cd <ワークスペース>/src && rosdep install -r -y -i --from-paths .
cd <ワークスペース> && colcon build --symlink-install
source install/setup.bash
```

## 実行

ロボット無しで試す（偽のスキルサーバと一緒に起動する）:

```bash
ros2 launch manipulator_bt_mocks mock_demo.launch.py
```

偽のサーバは、目標の TF を一定時間ごとに消して紙の差し替えを真似る。疲労度は動作中に増え、休んでいる間に減る。
疲れの分岐を試すときは、疲労が早く溜まるようにする:

```bash
ros2 run manipulator_bt_mocks mock_skills --ros-args -p fatigue_rate:=0.15 -p recovery_rate:=0.04
```

本物のスキルサーバに対して実行する:

```bash
ros2 launch manipulator_bt bt_executor.launch.py tree_file:=<木の XML>
```

### bt_executor のパラメータ（`manipulator_bt/config/bt_executor.yaml`）

| パラメータ | 既定値 | 意味 |
|---|---|---|
| `tree_file` | `trees/read_document.xml` | 実行する木 |
| `plugin_libs` | 同梱の2つ | 読み込む BT ノードのプラグイン。自作のノードはここに足す |
| `tick_rate_hz` | 10.0 | tick の周期 |
| `groot_port` | 1667 | Groot2 で実行中の木を見るためのポート。0 なら配信しない |
| `restart_on_finish` | false | 木が終わったら最初からやり直すか |
| `dump_models_path` | 空 | 指定すると Groot2 用のノード定義を書き出して終了する |

## BT ノードを足す

1. `manipulator_bt/src/plugins/` にクラスを書く。アクションを呼ぶノードは `RosActionNode<ActionT>` を継承し、`setGoal` と（必要なら）`onResult` を実装する
2. ファイルの最後の `BT_REGISTER_NODES` で登録する
3. 新しい共有ライブラリにした場合は、`CMakeLists.txt` に追加し、`plugin_libs` にも足す
4. `nodes_model.xml` を作り直す

ROS ノードと TF バッファは、`bt_executor` が Blackboard のルートに `node`、`tf_buffer` として置いている。
プラグインからは `get_ros_node(config)` で取り出す。
