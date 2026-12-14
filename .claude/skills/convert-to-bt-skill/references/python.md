# Python でスキル版を足す（move_group に頼む）

完成形のサンプル: manipulator_BehaviorTreeController の `examples/python/template/`
（`crane_x7_bt_template_py/home.py`、`pick_and_place.py`、`setup.py`、`launch/bt.launch.py`、`launch/sim.launch.py`）。
ワークスペースにあれば読んで、そこに合わせる。

**アームの計画・実行は move_group（1つ）に頼む。MoveItPy は使わない。**
MoveItPy はノードの中に MoveIt をもう1つ持つことになり、周りの状況（障害物・手に持っている物）も
設定も、他のスキルと共有されないため。Python からは `manipulator_bt_py` の `MoveGroupClient`
（C++ の `MoveGroupInterface` にあたる）を使う。

## 目次

1. SkillServer と MoveGroupClient の使い方
2. 元の実行ファイルを残してスキル版を足す（ファイルの分け方）
3. 元のノードが MoveItPy を使っているとき
4. 短い動作（1手で終わる）: 元と、スキル版の main
5. 手順が多い動作
6. 動き続けるノード（タイマーで追従など）
7. ビルドの設定
8. launch

## 1. SkillServer と MoveGroupClient の使い方

```python
from manipulator_bt_py import MoveGroupClient, SkillServer

move_group = MoveGroupClient('my_skill_move_group')   # move_group と話す専用のノード名

def run(context):            # 動作の本体。成功なら True
    context.canceled()       # 取り消されたか
    context.feedback('いまの手順')
    return move_group.move_to_named('arm', 'home')     # 動けたら True

def stop():                  # 動いている最中のアームを止める。別スレッドから呼ばれる
    move_group.stop()

SkillServer(node, 'スキルの名前', run, stop)   # 木の action_name。アクション名になる
```

`SkillServer`:
- `node` は `rclpy.create_node(...)` で作った普通のノード
- `run` は executor のスレッドで実行される。ノードは必ず `MultiThreadedExecutor` で回す
  （1本だと `run` の間に cancel が届かない）
- 実行中に届いた goal は拒否される。`run` が投げた例外は ABORTED として返る
- `run` が返ったとき、取り消し中なら CANCELED、True なら SUCCEEDED、False なら ABORTED を BT に返す
- `stop` は、取り消しのあと `run` が `context.canceled()` で気づくか返るまで、0.05 秒ごとに繰り返し呼ばれる
  （計画中に届いた取り消しで、計画のあとに動き出した軌道も止めるため）。何度呼ばれても困らない処理にする
  （`move_group.stop()` はそのままでよい）。`run` の側でこの隙間を埋める処理は書かなくてよい

`MoveGroupClient`（動かす関数は、終わるまで待って True / False を返す）:

| 関数 | 中身 |
|---|---|
| `move_to_named(group, name)` | SRDF の名前つき姿勢（`home` など）へ |
| `move_to_joints(group, {関節名: 角度[rad]})` | 関節角へ。グリッパもこれ（`'gripper'`、`crane_x7_gripper_finger_a_joint`） |
| `move_to_pose(group, link, pose_stamped)` | リンクを位置・向きに合わせる（CRANE-X7 の手先は `crane_x7_gripper_base_link`） |
| `stop()` | 送っている goal を取り消し、実行中の軌道を止める。何度呼んでもよい |

- どの関数も最後の引数 `path_constraints` で、その1回の計画だけにかける制限（関節の可動範囲など）を渡せる。
  move_group には残らないので、後で外す処理は要らない
- 速さ・加速度・計画時間は、コンストラクタの `velocity_scale`・`acceleration_scale`・`planning_time` か、同名の属性で変える
- `MoveGroupClient` は自分専用のノードとスレッドを持つので、スキルのノードの executor の作りに関係なく、`run` の中で待てる
- move_group が動いていないと、動かす関数は 10 秒待って False を返す（ログに「move_group は起動している？」）

## 2. 元の実行ファイルを残してスキル版を足す（ファイルの分け方）

元のモジュールは残し、スキル版の `main` だけを持つモジュールを足す。動作の中身（クラス）は元のモジュールに置いたまま、
スキル版から import して使う。

```
my_pkg/pick_and_place.py          元のモジュール。クラスと元の main を残す。クラスに run / stop を足す
my_pkg/pick_and_place_server.py   新しいモジュール。元のクラスを import して、スキル版の main を書く
```

```python
# my_pkg/pick_and_place_server.py（スキル版。新しく足す）
from manipulator_bt_py import SkillServer
import rclpy
from rclpy.executors import MultiThreadedExecutor

from my_pkg.pick_and_place import PickAndPlace   # 動作の中身は元のモジュールのクラス


def main(args=None):
    rclpy.init(args=args)
    node = rclpy.create_node('pick_and_place_server')
    controller = PickAndPlace(move_group_node_name='pick_and_place_server_move_group')
    SkillServer(node, 'pick_and_place', controller.run, controller.stop)
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        rclpy.try_shutdown()
```

元のモジュールで変えてよいのは、次のように **元の main の動き（動く順番・目標）が変わらない** ことだけ:

- クラスに `run(context)` と `stop()` を足す
- 補助関数（`move_arm_to_pose` など）が結果を捨てていたら、`True` / `False` を返すようにする（元の main は戻り値を無視すればよい）
- move_group と話すノードの名前を、元と別にできるよう引数にする（省略時は元の名前に合わせた名前）
- MoveItPy を使っていたら、MoveGroupClient に置き換える（次の 3）

元の `main` に動作の順番が直接書かれていたら、その順番をクラスの関数に移し、元の `main` からもそれを呼ぶようにしてよい。
ただし起動時の home 移動なども含めて、**元の実行ファイルの動きと名前は変えない**。

## 3. 元のノードが MoveItPy を使っているとき

動作の中身は元の実行ファイルとスキル版で1か所を共有するので、**中身の MoveItPy を MoveGroupClient に置き換え、
元の実行ファイルもそれを使う**。動く順番と目標は変えない。変わるのは「起動の前提に move_group が加わる」ことだけなので、
README の起動手順にそれを書く（実機は `crane_x7_examples` の `demo.launch.py`。`crane_x7_control` だけでは足りない）。

| MoveItPy | MoveGroupClient |
|---|---|
| `MoveItPy(node_name=...)`、`get_planning_component('arm')` | `MoveGroupClient('ノード名')` |
| `arm.set_goal_state(configuration_name='home')` → `plan()` → `execute()` | `move_group.move_to_named('arm', 'home')` |
| `RobotState` に関節角を入れて `set_goal_state(robot_state=...)` | `move_group.move_to_joints('arm', {関節名: 角度})` |
| `set_goal_state(pose_stamped_msg=goal, pose_link=link)` | `move_group.move_to_pose('arm', link, goal)` |
| `robot.execute(...).status == 'SUCCEEDED'` | 動かす関数の戻り値（True / False） |
| `arm.set_path_constraints(c)`、後で空の `Constraints()` で外す | 動かす関数の `path_constraints=c`（外す処理は要らない） |
| `get_trajectory_execution_manager().stop_execution()` | `move_group.stop()` |
| `PlanRequestParameters` の速度・加速度・計画時間 | `MoveGroupClient` の `velocity_scale`・`acceleration_scale`・`planning_time` |
| `config/moveit_py.yaml`、launch の `MoveItConfigsBuilder().moveit_cpp(...)` | 消す（move_group が設定を持つ） |

計画を投げずに IK の解の有無だけを見たい、衝突だけを確かめたい、計画しない軌道をそのまま流したい、といったときは、
move_group のサービス・アクション（`/compute_ik`、`/check_state_validity`、`/execute_trajectory`）を直接呼ぶ。
例は aruco_follower の `crane_x7_aruco_pick/arm.py`。`/execute_trajectory` は goal を取り消しても実行中の軌道を
止めないので、止めるときは `/trajectory_execution_event` に `stop` も送る（`MoveGroupClient.stop()` と同じ）。

## 4. 短い動作: 元と、スキル版の main

**元の実行ファイル**（crane_x7_examples_py 風。MoveItPy を使っている）:

```python
def main(args=None):
    rclpy.init(args=args)
    robot = MoveItPy(node_name='home_once')
    arm = robot.get_planning_component('arm')
    params = PlanRequestParameters(robot, 'ompl_rrtc')

    arm.set_start_state_to_current_state()
    arm.set_goal_state(configuration_name='home')
    plan = arm.plan(single_plan_parameters=params)
    if plan:
        robot.execute(plan.trajectory, controllers=[])

    rclpy.shutdown()
```

この程度なら、元の実行ファイルも MoveGroupClient で書き直す（動きは同じ）:

```python
def main(args=None):
    rclpy.init(args=args)
    move_group = MoveGroupClient('home_once_move_group')
    move_group.move_to_named('arm', 'home')
    rclpy.shutdown()
```

**スキル版の実行ファイル**（新しく足す。小さいノードなら中身ごと1つのファイルに書いてもよい）:

```python
from manipulator_bt_py import MoveGroupClient, SkillServer
import rclpy
from rclpy.executors import MultiThreadedExecutor


def main(args=None):
    rclpy.init(args=args)
    node = rclpy.create_node('home_server')                  # スキルを提供するノード
    move_group = MoveGroupClient('home_server_move_group')   # move_group と話すノード

    def run(context):                                        # 2. 動作を関数にする
        context.feedback('home へ移動')
        return move_group.move_to_named('arm', 'home')       # 3. 成否を返す

    def stop():                                              # 4. 止める
        move_group.stop()

    SkillServer(node, 'home', run, stop)

    executor = MultiThreadedExecutor()                       # 1. 複数スレッドで回す
    executor.add_node(node)
    try:
        executor.spin()                                      # 終わらずに goal を待ち続ける
    except KeyboardInterrupt:
        pass
    finally:
        rclpy.try_shutdown()
```

## 5. 手順が多い動作

```python
def run(self, context):
    steps = [
        ('グリッパを開く', lambda: self.move_gripper(self.GRIPPER_OPEN)),
        ('物体の上へ', lambda: self.move_arm(self.PICK_X, self.PICK_Y, self.LIFTING_HEIGHT)),
        # ...元の main と同じ順に並べる
    ]
    for label, step in steps:
        if context.canceled():
            return False        # 取り消されていたら次へ進まない
        context.feedback(label)
        if not step():
            return False        # 失敗（stop() で止められた場合も）
    return True

def stop(self):
    self.move_group.stop()      # アームもグリッパも止まる

def move_arm(self, x, y, z):
    goal = PoseStamped()
    # ...位置と向き
    # 関節の制限（肘が机に突っ込む解を抑えるなど）は、この計画だけにかける
    return self.move_group.move_to_pose(
        'arm', 'crane_x7_gripper_base_link', goal, self.arm_constraints)
```

元の補助関数が結果を捨てていたら、`True` / `False` を返すように変える。
関節の制限は計画のリクエストに入るだけで move_group に残らないので、`try` / `finally` で外す処理は要らない。

## 6. 動き続けるノード（タイマーで追従など）

`create_timer` で「見る → 判断 → 動く」を繰り返していたノードは、そのループをクラスの `run` に書き、
**終わる条件** を足す。「見る」「判断する」「動く」はクラスの関数に分け、元のタイマーのコールバックと `run` の両方から呼ぶ。
元の実行ファイルはタイマーで動き続けるまま残す。スキル版ではタイマーを作らない（BT に呼ばれていないときは動かない）。
タイマーを作るのが元のクラスのコンストラクタなら、引数（例: `use_timer=True`）で切り替えられるようにし、スキル版は `False` で作る。

```python
def run(self, context):
    self.reset_memory()          # 前回の目標の記憶を捨てる（別のスキルがアームを動かしたかもしれない）
    last_seen = time.monotonic()
    stable_since = None
    while rclpy.ok():
        if context.canceled():
            return False
        target = self.lookup_target()               # 元の on_timer の前半
        now = time.monotonic()
        if target is None:
            if now - last_seen > self.lost_timeout:
                return False                        # 見失った → 失敗
        else:
            last_seen = now
            if self.needs_to_move(target):          # 元の on_timer の判断
                stable_since = None
                if not self.move_to(target):        # move_group.move_to_pose(...)
                    return False
            else:
                stable_since = stable_since or now
                if now - stable_since >= self.settle_time:
                    return True                     # 一定時間動かずに済んだ → 成功
        time.sleep(self.control_period)
    return False
```

`settle_time`、`lost_timeout`、`control_period` はノードのパラメータにする。
TF を読むなら、TransformListener は `spin_thread=True` で作ると、動作中も TF を受け取り続けられる。
元のタイマーのノードが 1 スレッドで回っていても、`MoveGroupClient` は自分のスレッドで返事を受け取るので、タイマーの中で待ってよい。

## 7. ビルドの設定

`setup.py` の `entry_points`（元の実行ファイルは残し、スキル版を足す）:

```python
entry_points={
    'console_scripts': [
        'pick_and_place = my_pkg.pick_and_place:main',                 # 元のまま
        'pick_and_place_server = my_pkg.pick_and_place_server:main',   # 足す
    ],
},
```

`package.xml`（`moveit_py` は消す）:

```xml
<exec_depend>manipulator_bt_py</exec_depend>
<exec_depend>moveit_msgs</exec_depend>
<exec_depend>rclpy</exec_depend>
```

`config/moveit_py.yaml` があれば消し、`setup.py` の `data_files` からも外す。

## 8. launch

スキルのノードには MoveIt の設定を渡さない（move_group が持っている）。move_group は別に起動しておく
（実機は `crane_x7_examples` の `demo.launch.py`、チームでは `jubilant_bringup` の `robot.launch.py`）。

```python
Node(
    package='my_package',
    executable='pick_and_place_server',   # スキル版の実行ファイル
    output='screen',
    parameters=[{'settle_time': 1.5}],
)
```

実機なしで試す launch では、模擬ハードウェア（`crane_x7_control` の `use_mock_components:=true`）と move_group を一緒に起動する。
組み立て方はサンプルの `examples/python/template/launch/sim.launch.py` を写す。
