# 仕組み

このリポジトリのコードが何をしているかを図でまとめる。使い方は [usage.md](usage.md)。

## パッケージ

```mermaid
graph TB
  subgraph CORE["共通部（このリポジトリの本体）"]
    MSG["manipulator_bt_msgs<br/>RunSkill.action"]
    BT["manipulator_bt（C++）<br/>bt_executor / RunSkill / ResourceLock<br/>SkillServer（C++）"]
    PY["manipulator_bt_py（Python）<br/>SkillServer（Python）"]
  end
  subgraph EX["サンプル（examples/）"]
    CPP["cpp/manipulator_bt_crane_x7<br/>home_server / pick_and_place_server<br/>MoveGroupInterface"]
    PYX["python/manipulator_bt_crane_x7_py<br/>home / pick_and_place<br/>MoveItPy"]
  end
  BTCPP["BehaviorTree.CPP v4（apt）"]
  CRANE["crane_x7_ros（deps.repos）"]

  BT --> MSG
  BT --> BTCPP
  PY --> MSG
  CPP --> BT
  PYX --> PY
  CPP --> CRANE
  PYX --> CRANE
```

| パッケージ | 中身 | 利用者が触るか |
|---|---|---|
| `manipulator_bt_msgs` | BT とスキルの約束（`RunSkill` アクション）。goal は空、成否はアクションの状態で返す | 触らない |
| `manipulator_bt` | 木を回す `bt_executor`、スキルを呼ぶ BT ノード `RunSkill`、アームの使用中を管理する `ResourceLock`、C++ でスキルを書くための `SkillServer` | `SkillServer` を使う |
| `manipulator_bt_py` | Python でスキルを書くための `SkillServer` | `SkillServer` を使う |
| `examples/cpp/...` | C++ のスキル2つ、木、起動ファイル | 書き写して使う |
| `examples/python/...` | Python のスキル2つ、木、起動ファイル | 書き写して使う |

## プロセスとデータの流れ

```mermaid
graph LR
  PUB["ros2 topic pub"] -- "topic /bt/mode" --> EXE

  subgraph EXE["bt_executor"]
    BB[("Blackboard<br/>{mode}")]
    TREE["木<br/>pick_and_home.xml"]
    RS["RunSkill"]
    LOCK["ResourceLock<br/>arm の使用中"]
    BB --> TREE --> RS
    RS <--> LOCK
  end

  RS == "RunSkill アクション<br/>pick_and_place" ==> PP["pick_and_place_server"]
  RS == "RunSkill アクション<br/>home" ==> HM["home_server"]

  PP --> MV["MoveIt<br/>C++: move_group<br/>Python: 各スキルの MoveItPy"]
  HM --> MV
  MV == "FollowJointTrajectory" ==> CTRL["crane_x7_arm_controller<br/>crane_x7_gripper_controller"]
```

| 経路 | 種類 | 中身 |
|---|---|---|
| `/bt/mode` | topic（`std_msgs/String`） | 外からの切り替え。`bt_executor` が Blackboard の `{mode}` に書く |
| `RunSkill` | アクション | BT がスキルを呼ぶ。名前（`pick_and_place`、`home`）で区別する |
| `FollowJointTrajectory` | アクション | MoveIt がコントローラに軌道を送る（crane_x7_ros の仕組み） |

## bt_executor の動き

```mermaid
graph TB
  A["パラメータを読む<br/>tree_file / initial_mode など"] --> B["RunSkill を登録<br/>（ROS ノードと ResourceLock を渡す）"]
  B --> C["Blackboard に {mode} = initial_mode"]
  C --> D["/bt/mode を購読"]
  D --> E["XML から木を作る"]
  E --> F["spin_all<br/>届いた結果と /bt/mode を処理"]
  F --> G["tickOnce<br/>木を1回評価"]
  G --> H{"木が終わった?"}
  H -- いいえ --> I["sleep<br/>（結果が届けば早めに起きる）"] --> F
  H -- はい --> J["終了"]
  K["Ctrl-C"] -.-> L["木を halt<br/>動作中のスキルを取り消す"] -.-> J
```

spin（通信の処理）と tick（木の評価）は同じスレッドで交互に行う。アクションの結果や
`/bt/mode` のコールバックが tick と同時に走ることはないので、BT ノードに排他は要らない。

## RunSkill の動き

```mermaid
stateDiagram-v2
  [*] --> 待機: tick（onStart）
  待機 --> 待機: サーバがまだ無い（server_timeout まで RUNNING）
  待機 --> 失敗: server_timeout を過ぎた
  待機 --> 待機: arm が使用中（RUNNING）
  待機 --> 実行中: arm を取れた → goal を送る
  実行中 --> 実行中: 結果を待つ（RUNNING）
  実行中 --> 成功: SUCCEEDED → arm を返す
  実行中 --> 失敗: ABORTED / 拒否 → arm を返す
  実行中 --> 取り消し中: halt された → 取り消しを送る
  取り消し中 --> [*]: CANCELED が届いた → arm を返す
  成功 --> [*]
  失敗 --> [*]
```

ポイントは「取り消し中」。halt された `RunSkill` 自身はすぐに終わるが、**arm は取り消しが
完了するまで持ち続ける**。そのため、次の `RunSkill` は前の動作が止まりきってから動き出す。

これができるのは、アクションのコールバックが `RunSkill` 自身ではなく、goal ごとの状態
（`Request`）と `ResourceLock` を持っているから。halt したあとに届いた結果でも、
arm を返す処理だけは必ず行われる。

## ResourceLock

```mermaid
classDiagram
  class ResourceLock {
    -holders_ : 資源名 → 持ち主, 取り消し中か, いつから
    -release_timeout_
    +tryAcquire(name, owner) bool
    +release(name, owner)
    +markReleasing(name, owner)
    +takeForcedFlag() bool
  }
  class RunSkill {
    -request_ : Request
    -waiting_ : bool
    +onStart()
    +onRunning()
    +onHalted()
  }
  class Request {
    +resource
    +handle
    +result
    +rejected
    +halted
  }
  RunSkill --> ResourceLock : arm を取る・返す
  RunSkill --> Request : goal 1つ分の状態
  Request ..> ResourceLock : 取り消しが終わったら返す
```

| 関数 | やること |
|---|---|
| `tryAcquire` | 空いていれば持ち主にして true。使用中なら false。名前が空なら常に true（資源を使わない） |
| `release` | 持ち主なら手放す |
| `markReleasing` | 取り消しを送った印を付け、時間を測り始める |
| `takeForcedFlag` | 直前の `tryAcquire` が強制的に取り上げたか |

取り消しが `release_timeout`（既定 5 秒）を過ぎても終わらなければ、`tryAcquire` が強制的に
取り上げる（スキルのサーバが落ちた場合などに、木が止まり続けないように）。

## SkillServer（C++ / Python 共通の動き）

```mermaid
sequenceDiagram
  participant BT as RunSkill（BT）
  participant SS as SkillServer
  participant RUN as run（別スレッド）
  participant ST as stop
  participant MV as MoveIt

  BT->>SS: goal
  alt 実行中
    SS-->>BT: 拒否
  else 空いている
    SS-->>BT: 受理
    SS->>RUN: run(context) を別スレッドで開始
    loop 手順ごと
      RUN->>RUN: context.canceled() を確かめる
      RUN->>MV: 動かす（終わるまで待つ）
    end
  end
  opt 途中で取り消し
    BT->>SS: 取り消し
    SS->>ST: stop()
    ST->>MV: 止める
    MV-->>RUN: 動作が失敗で戻る
  end
  RUN-->>SS: true / false
  SS-->>BT: 取り消し中なら CANCELED、true なら SUCCEEDED、false なら ABORTED
```

| | C++（`manipulator_bt/skill_server.hpp`） | Python（`manipulator_bt_py/skill_server.py`） |
|---|---|---|
| 使い方 | `SkillServer(node, "name", run, stop)` | `SkillServer(node, 'name', run, stop)` |
| `run` の型 | `bool(SkillServer::Context &)` | `run(context) -> bool` |
| 別スレッドでの実行 | `std::thread` | rclpy の `MultiThreadedExecutor` の中で実行 |
| 同時に1つだけ | `std::atomic<bool>` | `threading.Lock` |
| `run` の例外 | ABORTED として返す | ABORTED として返す |

`Context` は、`canceled()`（取り消されたか）と `feedback(文字列)`（いまの状態を知らせる）の
2つだけを持つ。

## 割り込みの全体像

`/bt/mode` を `pick` から `home` に変えたときに起きること。

```mermaid
sequenceDiagram
  participant U as ros2 topic pub
  participant E as bt_executor
  participant SW as Switch2
  participant RP as RunSkill（pick_and_place）
  participant RH as RunSkill（home）
  participant L as ResourceLock
  participant P as pick_and_place_server
  participant H as home_server

  Note over RP,P: pick and place の途中
  U->>E: /bt/mode = home
  E->>SW: tick（{mode} が変わった）
  SW->>RP: halt
  RP->>L: markReleasing（arm はまだ返さない）
  RP->>P: 取り消し
  SW->>RH: tick
  RH->>L: tryAcquire → 使用中なので待つ（RUNNING）
  P->>P: stop() → 動作が止まる
  P-->>RP: CANCELED
  RP->>L: release（ここで arm が空く）
  E->>RH: 次の tick
  RH->>L: tryAcquire → 取れた
  RH->>H: goal
  H-->>RH: SUCCEEDED
```

シミュレーションでは、取り消しを送ってから 0.01〜0.05 秒でスキルが止まり、そのあとに
home が始まることを確認している（C++ 版・Python 版とも）。

## この仕組みの外にあるもの

BT を通らずにアームを動かすものは、`ResourceLock` で止められない。

| 外にあるもの | 対策 |
|---|---|
| RViz の MotionPlanning パネル（move_group） | BT を動かしている間は、RViz で計画・実行しない |
| crane_x7_examples などを同時に動かす | 同時に起動しない |
| スキルを `ros2 action send_goal` で直接呼ぶ | BT を動かしている間は直接呼ばない |
