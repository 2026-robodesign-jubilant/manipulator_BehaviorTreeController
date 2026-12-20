# manipulator_BehaviorTreeController

CRANE-X7 の状態遷移を、BehaviorTree（BT）で書くためのパッケージ。
ロボット設計製作論 2026 チーム Jubilant で、各メンバーのパッケージ（紙への正対・読み上げ・押印・眠気）を 1 本の木でつなぐ土台として使っている。
実際の木と起動のしかたは [robodesign2026_jubilant](https://github.com/2026-robodesign-jubilant/robodesign2026_jubilant)、
つないだときに決めた約束と、見つかった問題の記録は、その [`docs/integration/`](https://github.com/2026-robodesign-jubilant/robodesign2026_jubilant/tree/main/docs/integration) にある。

動作（スキル）はこれまでどおり1つずつノードとして書き、どの動作をいつ動かすかは
XML の木で書く。木を回す部分と「アームを同時に2つの動作で動かさない」管理は
このリポジトリが受け持つ。スキルは C++ でも Python でも書ける。

ROS 2 Jazzy / [BehaviorTree.CPP](https://github.com/BehaviorTree/BehaviorTree.CPP) v4（Nav2 の BT と同じもの）/ MoveIt

| ドキュメント | 中身 |
|---|---|
| [docs/usage.md](docs/usage.md) | 使い方。単一ノードを BT から呼べるスキルにする手順（C++ / Python の比較つき） |
| [docs/architecture.md](docs/architecture.md) | 仕組み。各コードが何をしているかの図 |

## 最小の例: pick and place と home を切り替える

```bash
# 実機なし（模擬ハードウェア）。C++ 版か Python 版のどちらか一方を起動する
ros2 launch crane_x7_bt_template sim.launch.py use_rviz:=false   # C++
ros2 launch crane_x7_bt_template_py sim.launch.py                # Python

# 別の端末で切り替える
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: pick}"   # pick and place を繰り返す
ros2 topic pub -1 /bt/mode std_msgs/msg/String "{data: home}"   # home へ戻って待つ
```

pick and place の途中で `home` に切り替えると、pick and place を取り消し、アームが
止まりきってから home へ動く。

実機の場合:

| | 先に起動するもの | そのあと |
|---|---|---|
| C++ 版 | `ros2 launch crane_x7_examples demo.launch.py port_name:=/dev/ttyUSB0`（move_group を含む） | `ros2 launch crane_x7_bt_template bt.launch.py` |
| Python 版 | `ros2 launch crane_x7_examples demo.launch.py port_name:=/dev/ttyUSB0`（C++ 版と同じ） | `ros2 launch crane_x7_bt_template_py bt.launch.py` |

## 構成

```
manipulator_BehaviorTreeController/
├── manipulator_bt_msgs/                 BT とスキルの約束（RunSkill アクション）
├── manipulator_bt/                      C++: bt_executor、RunSkill、ResourceLock、SkillServer
├── manipulator_bt_py/                   Python: SkillServer、MoveGroupClient（move_group に頼む）
├── examples/
│   ├── cpp/                         C++ のサンプル（MoveGroupInterface）
│   │   ├── template/                基本: /bt/mode で pick と home を切り替える
│   │   └── template_use_external/   外部の変数（キーボード入力）で止める
│   └── python/                      Python のサンプル（MoveGroupClient）
│       ├── template/
│       └── template_use_external/
├── docs/
└── deps.repos                           CRANE-X7（crane_x7_ros、crane_x7_description）
```

```mermaid
graph LR
  PUB["ros2 topic pub<br/>/bt/mode"] -- "/bt/mode" --> BT["bt_executor<br/>木: pick_and_home.xml"]
  BT == "RunSkill" ==> PP["pick_and_place スキル"]
  BT == "RunSkill" ==> HM["home スキル"]
  PP --> MV["MoveIt"]
  HM --> MV
  MV == FollowJointTrajectory ==> CTRL["CRANE-X7 のコントローラ"]
```

## 外部の変数を使う例: キーボードで止める

`template_use_external` は、別のノードが流している値（外部の変数）を木の判断に使う例。
キーボードの `p` で `pause`（1回分を終えたところで止まる）、`s` で `stop`（途中でも止めて home へ戻る）を切り替える。
スキルは template のものをそのまま使い、変数の登録（`bool_inputs`）と木だけが違う。

```bash
ros2 launch crane_x7_bt_template_external sim.launch.py use_rviz:=false   # C++（Python 版は _py）
ros2 run crane_x7_bt_template_external keyboard_input                     # 別の端末で
```

詳しくは [docs/usage.md](docs/usage.md) の「外部の変数を使う」。

## スキルを書く

単一ノードの動作を `run` に、止める処理を `stop` に書いて `SkillServer` に渡す。

```cpp
// C++（MoveGroupInterface）
SkillServer server(node, "home",
  [arm](SkillServer::Context & context) {
    arm->setNamedTarget("home");
    return static_cast<bool>(arm->move());
  },
  [arm]() {arm->stop();});
```

```python
# Python（MoveGroupClient）
move_group = MoveGroupClient('home_server_move_group')

def run(context):
    return move_group.move_to_named('arm', 'home')

def stop():
    move_group.stop()

SkillServer(node, 'home', run, stop)
```

アームの計画・実行は、C++ も Python も move_group（1つ）に頼む。周りの状況（障害物・手に持っている物）と
MoveIt の設定を、全スキルで共有するため。Python からは MoveItPy ではなく、`manipulator_bt_py` の
`MoveGroupClient`（C++ の `MoveGroupInterface` にあたる小さなクライアント）を使う。

木からは、どちらも `<RunSkill action_name="home"/>` で呼ぶ。詳しい手順は [docs/usage.md](docs/usage.md)。

Claude Code を使っているなら、このリポジトリにある Claude Code のスキル
[convert-to-bt-skill](.claude/skills/convert-to-bt-skill/SKILL.md) に、既存のノードへスキル版を足させられる
（「このノードを BT から呼べるスキルにして」と頼むと使われる）。元の実行ファイルは残すので、
各自のリポジトリでの単体試験はそのまま続けられる。

## 木を書く

[examples/cpp/template/trees/pick_and_home.xml](examples/cpp/template/trees/pick_and_home.xml)
（Python 版も同じ木）:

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
間は使わないこと。詳しくは [docs/architecture.md](docs/architecture.md)。

### bt_executor のパラメータ

| パラメータ | 既定 | 意味 |
|---|---|---|
| `tree_file` | （必須） | 実行する木の XML |
| `initial_mode` | `home` | `/bt/mode` が届くまでの `{mode}` |
| `tick_rate_hz` | 10.0 | 木を評価する周期 |
| `release_timeout` | 5.0 | 割り込んだスキルが止まるのを待つ上限 [s] |
| `groot_port` | 1667 | [Groot2](https://www.behaviortree.dev/groot/) で実行中の木を見るときのポート。0 で無効 |
| `bool_inputs` | `[]` | 外部の変数（true / false）の名前。topic `bt/<名前>`（`std_msgs/Bool`）を `{名前}` に書く |
| `float_inputs` | `[]` | 外部の変数（数値）の名前。topic `bt/<名前>`（`std_msgs/Float64`）を `{名前}` に書く |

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
