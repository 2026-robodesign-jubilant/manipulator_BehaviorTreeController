# 仕組み

このリポジトリのコードが何をしているかを図でまとめる。使い方は [usage.md](usage.md)。

## ディレクトリとファイル

```
manipulator_BehaviorTreeController/
├── README.md                     リポジトリの入口。最小の例の動かし方、構成、パラメータ
├── LICENSE                       Apache License 2.0
├── deps.repos                    単体でビルドするときに取り込む依存（crane_x7_ros、crane_x7_description）
├── .claude/skills/convert-to-bt-skill/   Claude Code のスキル。既存のノードに、元を残したままこの BT のスキル版を足す手順
│   ├── SKILL.md                  手順の本体（決まり、ファイルの分け方、4か所の変更、落とし穴、報告のしかた）
│   └── references/
│       ├── cpp.md                C++（MoveGroupInterface）でスキル版を足す方法
│       └── python.md             Python（MoveGroupClient）でスキル版を足す方法
├── docs/
│   ├── usage.md                  使い方。単一ノードをスキルにする手順（C++ / Python の比較つき）
│   └── architecture.md           仕組み（このファイル）
│
├── manipulator_bt_msgs/          ── BT とスキルの約束 ──
│   ├── package.xml
│   ├── CMakeLists.txt            アクションの定義からコードを生成する設定
│   └── action/
│       └── RunSkill.action       スキルを呼ぶ共通のアクション。goal は空、成否はアクションの状態で返す
│
├── manipulator_bt/               ── BT 本体（C++） ──
│   ├── package.xml
│   ├── CMakeLists.txt            bt_executor と、ヘッダだけのライブラリ skill_server をビルド・公開する
│   ├── src/
│   │   └── bt_executor.cpp       木を読み込んで回すノード。/bt/mode と外部の変数を Blackboard に書き、Ctrl-C で取り消してから終わる
│   └── include/manipulator_bt/
│       ├── run_skill_node.hpp    BT ノード RunSkill。スキルを名前で呼び、halt されたら取り消す
│       ├── resource_lock.hpp     資源（arm）の使用中を管理する。取り消しが終わるまで手放さない
│       └── skill_server.hpp      C++ でスキルを書くためのライブラリ。run と stop を RunSkill のサーバにする
│
├── manipulator_bt_py/            ── スキルを書くためのライブラリ（Python） ──
│   ├── package.xml
│   ├── setup.py / setup.cfg      Python パッケージとしての設定
│   ├── resource/manipulator_bt_py    ROS 2 にパッケージを登録するための空ファイル
│   └── manipulator_bt_py/
│       ├── __init__.py           SkillServer と MoveGroupClient を from manipulator_bt_py import ... で使えるようにする
│       ├── skill_server.py       Python 版の SkillServer。C++ 版と同じ動き
│       └── move_group_client.py  MoveGroupClient。move_group に計画・実行を頼む（Python 版の MoveGroupInterface）
│
└── examples/                     ── サンプル（書き写して使う） ──
    ├── cpp/                      C++ 版（MoveGroupInterface。move_group に頼む）
    │   ├── template/             基本: /bt/mode で pick と home を切り替える（パッケージ crane_x7_bt_template）
    │   │   ├── package.xml
    │   │   ├── CMakeLists.txt    スキル2つをビルドし、manipulator_bt::skill_server をリンクする
    │   │   ├── src/
    │   │   │   ├── home_server.cpp           スキル home。いちばん短いスキルの例
    │   │   │   └── pick_and_place_server.cpp スキル pick_and_place。crane_x7_examples の手順を9つの手順の列にしたもの
    │   │   ├── trees/
    │   │   │   └── pick_and_home.xml         木。{mode} が pick なら繰り返し、home なら戻って待つ
    │   │   └── launch/
    │   │       ├── bt.launch.py  スキル2つと bt_executor を起動（実機用。先に demo.launch.py を起動）
    │   │       └── sim.launch.py 模擬ハードウェア、move_group、RViz、bt.launch.py をまとめて起動
    │   │
    │   └── template_use_external/    外部の変数（キーボード入力）を使う（パッケージ crane_x7_bt_template_external）
    │       ├── package.xml
    │       ├── CMakeLists.txt    keyboard_input をビルドする。スキルは template のものを使うので無い
    │       ├── src/
    │       │   └── keyboard_input.cpp        キーで bt/pause、bt/stop（Bool）を切り替えて流す。BT とは関係ない普通のノード
    │       ├── trees/
    │       │   └── pick_with_pause_stop.xml  木。{pause} で区切りで止まり、{stop} で途中でも止める
    │       └── launch/
    │           ├── bt.launch.py  template のスキル2つと、bool_inputs: [pause, stop] を登録した bt_executor を起動
    │           └── sim.launch.py template の sim.launch.py に、この bt.launch.py を渡して起動
    │
    └── python/                   Python 版（MoveGroupClient。C++ 版と同じく move_group に頼む）
        ├── template/             基本（パッケージ crane_x7_bt_template_py）
        │   ├── package.xml
        │   ├── setup.py / setup.cfg  スキル2つを実行ファイル（pick_and_place_server、home_server）として登録する
        │   ├── resource/crane_x7_bt_template_py   ROS 2 にパッケージを登録するための空ファイル
        │   ├── crane_x7_bt_template_py/
        │   │   ├── __init__.py
        │   │   ├── home.py       スキル home（Python 版）
        │   │   └── pick_and_place.py スキル pick_and_place（Python 版）。crane_x7_examples_py の手順と同じ
        │   ├── trees/
        │   │   └── pick_and_home.xml 木。C++ 版と同じ内容
        │   └── launch/
        │       ├── bt.launch.py  スキル2つと bt_executor を起動（実機用。先に demo.launch.py で move_group を起動）
        │       └── sim.launch.py 模擬ハードウェア・move_group・bt.launch.py をまとめて起動（C++ 版と同じ組み立て）
        │
        └── template_use_external/    外部の変数（パッケージ crane_x7_bt_template_external_py）
            ├── package.xml
            ├── setup.py / setup.cfg  keyboard_input を実行ファイルとして登録する
            ├── resource/crane_x7_bt_template_external_py   ROS 2 にパッケージを登録するための空ファイル
            ├── crane_x7_bt_template_external_py/
            │   ├── __init__.py
            │   └── keyboard_input.py         キーで bt/pause、bt/stop を切り替えて流す（Python 版）
            ├── trees/
            │   └── pick_with_pause_stop.xml  木。C++ 版と同じ内容
            └── launch/
                ├── bt.launch.py  template のスキル2つ（Python 版）と、外部の変数を登録した bt_executor を起動
                └── sim.launch.py template の sim.launch.py に、この bt.launch.py を渡して起動
```

### どのファイルを触るか

| やりたいこと | 触るファイル |
|---|---|
| 動作の順番や分岐を変える | `examples/*/*/trees/` の木の XML |
| 外部の変数を足す | `bt.launch.py` の `bool_inputs` / `float_inputs` に名前を足し、その topic（`bt/<名前>`）を流すノードを用意する |
| 新しいスキルを足す（C++） | `examples/cpp/template/src/` に cpp を足し、`CMakeLists.txt` と `launch/bt.launch.py` に追加 |
| 新しいスキルを足す（Python） | `examples/python/template/crane_x7_bt_template_py/` に py を足し、`setup.py` の `entry_points` と `launch/bt.launch.py` に追加 |
| pick and place の位置を変える | `pick_and_place_server.cpp` または `pick_and_place.py` の定数（`PICK_X` など） |
| BT の動き自体を変える（普段は触らない） | `manipulator_bt/`、`manipulator_bt_py/`、`manipulator_bt_msgs/` |

## パッケージ

```mermaid
graph TB
  subgraph CORE["共通部（このリポジトリの本体）"]
    MSG["manipulator_bt_msgs<br/>RunSkill.action"]
    BT["manipulator_bt（C++）<br/>bt_executor / RunSkill / ResourceLock<br/>SkillServer（C++）"]
    PY["manipulator_bt_py（Python）<br/>SkillServer（Python）<br/>MoveGroupClient"]
  end
  subgraph EX["サンプル（examples/）"]
    CPP["cpp/template<br/>home_server / pick_and_place_server<br/>MoveGroupInterface"]
    PYX["python/template<br/>home / pick_and_place<br/>MoveGroupClient"]
    CPPE["cpp/template_use_external<br/>keyboard_input"]
    PYXE["python/template_use_external<br/>keyboard_input"]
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
  CPPE -. "スキルを借りる" .-> CPP
  PYXE -. "スキルを借りる" .-> PYX
```

| パッケージ | 中身 | 利用者が触るか |
|---|---|---|
| `manipulator_bt_msgs` | BT とスキルの約束（`RunSkill` アクション）。goal は空、成否はアクションの状態で返す | 触らない |
| `manipulator_bt` | 木を回す `bt_executor`、スキルを呼ぶ BT ノード `RunSkill`、アームの使用中を管理する `ResourceLock`、C++ でスキルを書くための `SkillServer` | `SkillServer` を使う |
| `manipulator_bt_py` | Python でスキルを書くための `SkillServer` | `SkillServer` を使う |
| `examples/*/template` | スキル2つ、木、起動ファイル（C++ / Python） | 書き写して使う |
| `examples/*/template_use_external` | 外部の変数を流すノード、木、起動ファイル。スキルは template のもの | 書き写して使う |

## プロセスとデータの流れ

```mermaid
graph LR
  PUB["ros2 topic pub"] -- "topic /bt/mode" --> EXE
  KB["外部の変数を流すノード<br/>（例: keyboard_input）"] -- "topic bt/pause など" --> EXE

  subgraph EXE["bt_executor"]
    BB[("Blackboard<br/>{mode} と外部の変数")]
    TREE["木<br/>pick_and_home.xml"]
    RS["RunSkill"]
    LOCK["ResourceLock<br/>arm の使用中"]
    BB --> TREE --> RS
    RS <--> LOCK
  end

  RS == "RunSkill アクション<br/>pick_and_place" ==> PP["pick_and_place_server"]
  RS == "RunSkill アクション<br/>home" ==> HM["home_server"]

  PP --> MV["move_group（1つ）<br/>C++: MoveGroupInterface<br/>Python: MoveGroupClient"]
  HM --> MV
  MV == "FollowJointTrajectory" ==> CTRL["crane_x7_arm_controller<br/>crane_x7_gripper_controller"]
```

| 経路 | 種類 | 中身 |
|---|---|---|
| `/bt/mode` | topic（`std_msgs/String`） | 外からの切り替え。`bt_executor` が Blackboard の `{mode}` に書く |
| `bt/<名前>` | topic（`std_msgs/Bool` / `Float64`） | 外部の変数。`bool_inputs` / `float_inputs` に書いた名前ごとに、`bt_executor` が `{名前}` に書く |
| `RunSkill` | アクション | BT がスキルを呼ぶ。名前（`pick_and_place`、`home`）で区別する |
| `FollowJointTrajectory` | アクション | MoveIt がコントローラに軌道を送る（crane_x7_ros の仕組み） |

## bt_executor の動き

```mermaid
graph TB
  A["パラメータを読む<br/>tree_file / initial_mode<br/>bool_inputs / float_inputs など"] --> B["RunSkill を登録<br/>（ROS ノードと ResourceLock を渡す）"]
  B --> C["Blackboard に {mode} = initial_mode"]
  C --> D["/bt/mode と bt/&lt;名前&gt; を購読<br/>外部の変数は false / 0.0 で登録"]
  D --> E["XML から木を作る"]
  E --> F["spin_all<br/>届いた結果と topic を処理"]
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
    loop run が取り消しに気づくまで 0.05 秒ごと
      SS->>ST: stop()
    end
    MV-->>RUN: 動作が失敗で戻る
  end
  RUN-->>SS: true / false
  SS-->>BT: 取り消し中なら CANCELED、true なら SUCCEEDED、false なら ABORTED
```

`stop()` を繰り返すのは、取り消しが計画中に届いたときのため。計画中はまだ軌道が動いていないので、
最初の `stop()` は空振りし、計画のあとに動き出した軌道は最後まで動いてしまう。`run` が
`context.canceled()` で取り消しに気づいたら、そのあとは `run` に任せて繰り返しをやめる
（`run` が取り消しの後始末でアームを動かしても止めない）。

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
