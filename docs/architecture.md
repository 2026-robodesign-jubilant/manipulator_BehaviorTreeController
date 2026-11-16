# アーキテクチャ

manipulator_BehaviorTreeController は、マニピュレータの「スキル」を BehaviorTree.CPP の
木で組み合わせて動かすための仕組み。特定の作業には依存しない。

具体的な使い方の例は [example/architecture.md](example/architecture.md)
（紙を読み上げるロボット）を参照。

## 考え方

Nav2 と同じく、**BT は指揮をするだけで、計算や動作はすべてスキルサーバに任せる**。

| 役割 | 受け持つもの | 中身 |
|---|---|---|
| 指揮 | `bt_executor` と木の XML | どのスキルをいつ呼ぶか、失敗したらどうするか、割り込み |
| 実行 | スキルサーバ（ROS 2 のアクションサーバ） | 動作計画、認識、発話など、時間のかかる処理 |
| 約束事 | アクションの定義（`.action`） | スキルに何を渡し、何が返るか |

Nav2 との対応:

| Nav2 | このリポジトリ |
|---|---|
| `bt_navigator` | `bt_executor` |
| `BtActionNode` | `RosActionNode`（`include/manipulator_bt/ros_action_node.hpp`） |
| `nav2_msgs` | `manipulator_skill_msgs` |
| planner / controller / behavior server | 各スキルサーバ（別リポジトリ） |
| `IsBatteryLow` などの条件ノード | `IsTired`、`IsTargetVisible` |
| 木の XML をパラメータで差し替える | `tree_file` パラメータ |

## パッケージと依存の向き

```mermaid
graph LR
  BT["manipulator_bt<br/>bt_executor + BTノード"] --> MSG["manipulator_skill_msgs<br/>アクションの定義"]
  SKILL["スキルサーバ<br/>（各プロジェクトのリポジトリ）"] --> MSG
  MOCK["manipulator_bt_mocks<br/>偽のスキルサーバ"] --> MSG
  BT --> BTCPP["behaviortree_cpp<br/>（apt）"]
```

| パッケージ | 中身 |
|---|---|
| `manipulator_skill_msgs` | スキルのアクション定義。コードは無い |
| `manipulator_bt` | 木を tick する `bt_executor`、BTノードのプラグイン、木の XML |
| `manipulator_bt_mocks` | ロボット無しで木を試すための偽のスキルサーバ |

**スキル側が依存するのは `manipulator_skill_msgs` だけ**で、BT のコードは知らない。
そのため、スキルはこのリポジトリと独立に開発・テストでき、BT 以外（状態機械や
コマンドライン）からも同じアクションで呼べる。

### manipulator_bt の中身

```
manipulator_bt/
├── src/bt_executor.cpp                  木を読み込んで tick し続けるノード
├── include/manipulator_bt/
│   └── ros_action_node.hpp              アクションを呼ぶBTノードの基底クラス
├── src/plugins/
│   ├── skill_action_nodes.cpp           アクションを呼ぶBTノード（プラグイン）
│   └── condition_nodes.cpp              条件ノード（プラグイン）
├── trees/
│   ├── template.xml                     新しい木の雛形
│   ├── nodes_model.xml                  Groot2 用のノード定義（自動生成）
│   └── read_document.xml                例の木
├── config/bt_executor.yaml              bt_executor のパラメータ
└── launch/bt_executor.launch.py
```

## データの受け渡し

### 3つの経路

```mermaid
graph LR
  subgraph EXE["bt_executor"]
    TREE["木"]
    BB[("Blackboard")]
    TREE <--> BB
  end

  SK["スキルサーバ"]
  SRC["topic / TF を出すノード"]

  TREE -- "① アクション goal" --> SK
  SK -. "① result / feedback" .-> TREE
  SRC -- "② topic / TF" --> TREE
  SRC -- "③ 流れ続けるデータ" --> SK
```

| 経路 | 何を流すか | 例 |
|---|---|---|
| ① アクション | スキルの実行と、その結果 | 正対する、文字を読む |
| ② topic / TF → 条件ノード | BT が**判断に使う**値。条件ノードが購読し、true / false に要約する | 疲労度、目標が見えているか |
| ③ topic → スキルサーバ | 高頻度で**流れ続ける**データ。BT は通さない | カメラ画像、関節角度 |

判断の目安:

- **次のスキルに一度渡すもの** → アクションの result を Blackboard に書き、次の goal で読む
- **BT が判断に使うもの** → 条件ノードが topic を購読して true / false にする
- **流れ続けるもの** → 使うスキルサーバが直接購読する

スキルサーバ同士は直接やり取りしない。あるスキルの結果を別のスキルに渡すときも
Blackboard を経由する。こうしておくと、木の XML を読めばスキル間の受け渡しが全部わかる。

### Blackboard

Blackboard には2種類のものが入る。

| 種類 | 中身 | 置く人 | 取り出し方 |
|---|---|---|---|
| 共有する道具 | `node`（`rclcpp::Node`）、`tf_buffer`（`tf2_ros::Buffer`） | `bt_executor` が起動時にルートへ置く | C++ から `config.blackboard->get<...>("@node")` |
| 受け渡す値 | 目標のフレーム名、スキルの結果など | `Script` や BTノードの出力ポート | XML で `{名前}` |

- `@` はルートの Blackboard を指す。SubTree の中からでも、`bt_executor` が置いた
  同じものを取れる。BTノードごとに ROS ノードや TF リスナーを作らずに済む。
- SubTree に `_autoremap="true"` を付けると、親と同じ名前の値を共有する。
- 値の初期化は木の先頭の `Script` で行う（例 `target_frame := 'marker_0'`）。

## 実行の仕組み

### 実行ループ

`bt_executor` は1本のスレッドで次を繰り返す（既定 10 Hz）。

```mermaid
graph LR
  SPIN["spin<br/>（spin_all, 最大 50 ms）<br/>届いた応答・topic を処理"] --> TICK["tick<br/>木を1回評価"]
  TICK --> DONE{"SUCCESS /<br/>FAILURE?"}
  DONE -- いいえ --> SLEEP["sleep<br/>次の周期まで"]
  DONE -- "はい" --> RESTART{"restart_on_finish"}
  RESTART -- true --> HALT["木を halt して<br/>最初から"] --> SLEEP
  RESTART -- false --> END["終了"]
  SLEEP --> SPIN
```

- アクションの応答や topic のコールバックは **spin の中でしか呼ばれない**。tick と
  同時に走ることはないので、BTノードのメンバに排他は要らない。
- アクションの結果を受け取ると、BTノードが `emitWakeUpSignal` を出す。直後の sleep は
  待たずに終わり、すぐ次の tick で結果を反映する。
- `spin_some` ではなく `spin_all` を使う。`spin_some` だと action client が1回に1種類の
  応答しか処理せず feedback を優先するので、feedback を出し続けるスキルでは goal の
  受理通知が結果の直前まで遅れ、その間に割り込んでも取り消せない。
- Ctrl-C（SIGINT / SIGTERM）を受けたら、木を halt して動作中のアクションに取り消しを
  送り、それが送り出されるまで少し spin してから終了する。rclcpp の既定のシグナル処理は
  切ってある（先に rclcpp が落ちると取り消しを送れないため）。

### アクションノードの一生（RosActionNode）

アクションを呼ぶBTノードはすべて `RosActionNode<ActionT>` を継承する。

```mermaid
sequenceDiagram
  participant L as bt_executor のループ
  participant N as RosActionNode
  participant S as スキルサーバ

  L->>N: tick（初回）→ onStart
  N->>N: サーバを探す（server_timeout まで）
  N->>N: setGoal: ポートから goal を組み立てる
  N->>S: async_send_goal
  N-->>L: RUNNING
  S-->>N: goal 受理（spin の中で受け取る）
  loop 結果が届くまで
    L->>L: spin
    S-->>N: feedback → onFeedback
    L->>N: tick → onRunning
    N-->>L: RUNNING
  end
  alt 結果が届いた
    S-->>N: result
    L->>N: tick → onRunning
    N-->>L: SUCCEEDED なら onResult の判定、それ以外は FAILURE
  else 親が halt した（割り込み）
    L->>N: halt → onHalted
    N->>S: async_cancel_goal
    Note over N: 以降に届く応答は通し番号で捨てる
  end
```

| 状況 | BTノードの返り値 |
|---|---|
| SUCCEEDED | `onResult` の判定に従う（既定は SUCCESS） |
| ABORTED / CANCELED / goal の拒否 | FAILURE |
| サーバが `server_timeout` 内に見つからない | FAILURE |
| `setGoal` が false を返した（必要なポートが無いなど） | FAILURE |
| halt された | goal を取り消す。受理前なら、受理された時点で取り消す |

全アクションノードに共通のポート:

| ポート | 既定 | 意味 |
|---|---|---|
| `server_name` | ノードごとの既定名 | 呼ぶアクションサーバの名前 |
| `server_timeout` | 1.0 | サーバが見つかるまで待つ時間 [s] |

### 割り込み

割り込みは BehaviorTree.CPP の halt で表す。`ReactiveSequence` / `ReactiveFallback` は
毎 tick 先頭の子から確かめ直すので、条件が変わると、実行中の後ろの子を halt する。

```xml
<ReactiveSequence>
  <Inverter><IsTired threshold="1.0"/></Inverter>   <!-- 毎 tick 確かめる -->
  <SubTree ID="Work"/>                                <!-- 条件が崩れたら halt -->
</ReactiveSequence>
```

halt されたアクションノードは goal を取り消すので、スキルサーバ側の動作も止まる。
スキルサーバは取り消し要求を受け付け、実行中に `is_cancel_requested` を確かめる
必要がある（「スキルサーバを作るときの決まり」を参照）。

## 拡張のしかた

### スキルを1つ増やす

```mermaid
graph LR
  A["① .action を定義<br/>manipulator_skill_msgs"] --> B["② スキルサーバを実装<br/>各プロジェクトのリポジトリ"]
  A --> C["③ BTノードを書く<br/>RosActionNode を継承"]
  C --> D["④ プラグインとして登録<br/>BT_REGISTER_NODES + plugin_libs"]
  D --> E["⑤ 木の XML で使う"]
```

1. **アクションを定義する**: `manipulator_skill_msgs/action/` に `.action` を足し、
   `CMakeLists.txt` に追加する。成否はアクションの状態（SUCCEEDED / ABORTED）で返し、
   result にはスキルの結果だけを入れる。
2. **スキルサーバを実装する**: 各プロジェクトのリポジトリで、そのアクションのサーバを書く。
   ロボット無しで試すなら `manipulator_bt_mocks` に偽物を足す。
3. **BTノードを書く**: `RosActionNode<ActionT>` を継承し、次を実装する。

   ```cpp
   class FooNode : public RosActionNode<Foo>
   {
   public:
     FooNode(const std::string & name, const BT::NodeConfig & config)
     : RosActionNode(name, config, "foo") {}          // 既定のサーバ名

     static BT::PortsList providedPorts()
     {
       return providedBasicPorts({                     // 共通ポートに足す
         BT::InputPort<std::string>("target"),
         BT::OutputPort<double>("score"),
       });
     }

   protected:
     bool setGoal(Goal & goal) override;                // ポート → goal
     BT::NodeStatus onResult(const WrappedResult & r) override;  // result → 出力ポート
   };
   ```

4. **登録する**: cpp ファイルの最後に `BT_REGISTER_NODES` を書き、`CMakeLists.txt` で
   共有ライブラリにする（`BT_PLUGIN_EXPORT` を定義する）。新しいライブラリにしたときは
   `config/bt_executor.yaml` の `plugin_libs` に名前を足す。
5. **木で使う**: XML に `<Foo target="..." score="{score}"/>` と書く。
   `bt_executor` を `dump_models_path` 付きで実行して `trees/nodes_model.xml` を
   作り直すと、Groot2 にも出る。

ポート名に `name` と `ID` は使えない（BehaviorTree.CPP の予約語）。

### 条件ノードを増やす

topic や TF を読んで判断するだけなら `BT::ConditionNode` を継承する。

- topic の購読は**コンストラクタで始める**。初めて tick されたときに購読すると、
  後から評価されるノードがまだ値を持っておらず、誤った判定をする。
- ROS ノードは `get_ros_node(config)`、TF は `@tf_buffer` から取る。
- 判断に使った値は出力ポートに書いておくと、後ろのノードで使える
  （例: `IsTired` は疲労度を `fatigue` に書く）。

### 木を書く

`trees/template.xml` をコピーして書き始める。使えるノードとポートは先頭のコメントに
まとめてある。実行するときは `tree_file` で差し替える。

```bash
ros2 launch manipulator_bt bt_executor.launch.py tree_file:=/path/to/my_tree.xml
```

`RetryUntilSuccessful` の中身がすぐに失敗し続けると、1回の tick の中で回り続けて
spin が止まる（応答も topic も届かなくなる）。`Sleep` を挟むなどして、1回の試行で
一度は RUNNING を返すようにする。

## スキルサーバを作るときの決まり

| 決まり | 理由 |
|---|---|
| 成否はアクションの状態で返す（成功 `succeed()`、失敗 `abort()`） | BTノードは状態で SUCCESS / FAILURE を決める |
| 取り消し要求を受け付け、実行中に確かめて止まる | 割り込まれたときに動作を残さないため |
| 実行中も取り消し要求を処理できるようにする（Python なら `MultiThreadedExecutor`） | 実行のコールバックが終わるまで取り消しが届かなくなる |
| 時間のかかる処理は1つのアクションにまとめ、途中経過は feedback で返す | BT は結果だけを見て次を決める |
| 流れ続けるデータ（画像など）は自分で購読する | BT を通すと遅くなり、木も読みにくくなる |

## bt_executor のパラメータ

| パラメータ | 既定 | 意味 |
|---|---|---|
| `tree_file` | `share/manipulator_bt/trees/read_document.xml` | 実行する木 |
| `plugin_libs` | `[manipulator_bt_skill_nodes, manipulator_bt_condition_nodes]` | 読み込むBTノードのプラグイン |
| `tick_rate_hz` | 10.0 | tick の周期 |
| `groot_port` | 1667 | Groot2 へ実行状態を配信するポート。0 なら配信しない |
| `restart_on_finish` | false | 木が終わったら最初からやり直すか |
| `dump_models_path` | 空 | 空でなければ、Groot2 用のノード定義を書き出して終了する |
