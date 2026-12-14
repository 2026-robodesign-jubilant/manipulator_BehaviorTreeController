# Python（MoveItPy）でスキル版を足す

完成形のサンプル: manipulator_BehaviorTreeController の `examples/python/template/`
（`crane_x7_bt_template_py/home.py`、`pick_and_place.py`、`setup.py`、`launch/bt.launch.py`、`config/moveit_py.yaml`）。
ワークスペースにあれば読んで、そこに合わせる。

## 目次

1. SkillServer の使い方
2. 元の実行ファイルを残してスキル版を足す（ファイルの分け方）
3. 短い動作（1手で終わる）: 元と、スキル版の main
4. 手順が多い動作
5. 動き続けるノード（タイマーで追従など）
6. ビルドの設定
7. launch

## 1. SkillServer の使い方

```python
from manipulator_bt_py import SkillServer

def run(context):            # 動作の本体。成功なら True
    context.canceled()       # 取り消されたか
    context.feedback('いまの手順')
    return True

def stop():                  # 動いている最中のアームを止める。別スレッドから呼ばれる
    ...

SkillServer(node, 'スキルの名前', run, stop)   # 木の action_name。アクション名になる
```

- `node` は `rclpy.create_node(...)` で作った普通のノード（MoveItPy が中で作るノードとは別）
- `run` は executor のスレッドで実行される。ノードは必ず `MultiThreadedExecutor` で回す
  （1本だと `run` の間に cancel が届かない）
- 実行中に届いた goal は拒否される。`run` が投げた例外は ABORTED として返る
- `run` が返ったとき、取り消し中なら CANCELED、True なら SUCCEEDED、False なら ABORTED を BT に返す
- `stop` は、取り消しのあと `run` が `context.canceled()` で気づくか返るまで、0.05 秒ごとに繰り返し呼ばれる
  （計画中に届いた取り消しで、計画のあとに動き出した軌道も止めるため）。何度呼ばれても困らない処理にする
  （`stop_execution()` はそのままでよい）。`run` の側でこの隙間を埋める処理は書かなくてよい

## 2. 元の実行ファイルを残してスキル版を足す（ファイルの分け方）

元のモジュールはそのまま残し、スキル版の `main` だけを持つモジュールを足す。動作の中身（クラス）は元のモジュールに置いたまま、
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
    controller = PickAndPlace()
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

元のモジュールで変えてよいのは、次のように **元の main の動きが変わらない** ことだけ:

- クラスに `run(context)` と `stop()` を足す
- 補助関数（`move_arm_to_pose` など）が結果を捨てていたら、`True` / `False` を返すようにする（元の main は戻り値を無視すればよい）
- MoveItPy のノード名を、元と別にできるよう引数にする（例: `PickAndPlace(node_name='pick_and_place_server_moveit')`。省略時は元の名前）

元の `main` に動作の順番が直接書かれていたら、その順番をクラスの関数に移し、元の `main` からもそれを呼ぶようにしてよい。
ただし起動時の home 移動なども含めて、**元の実行ファイルの動きと名前は変えない**。

## 3. 短い動作: 元と、スキル版の main

**元の実行ファイル**（crane_x7_examples_py 風。動きは変えずに残す）:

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

**スキル版の実行ファイル**（新しく足す。小さいノードなら中身ごと1つのファイルに書いてもよい）:

```python
from manipulator_bt_py import SkillServer
from moveit.planning import MoveItPy, PlanRequestParameters
import rclpy
from rclpy.executors import MultiThreadedExecutor


def main(args=None):
    rclpy.init(args=args)
    node = rclpy.create_node('home_server')                  # スキルを提供するノード

    robot = MoveItPy(node_name='home_server_moveit')
    arm = robot.get_planning_component('arm')
    params = PlanRequestParameters(robot, 'ompl_rrtc')
    execution_manager = robot.get_trajectory_execution_manager()

    def run(context):                                        # 2. 動作を関数にする
        context.feedback('home へ移動')
        arm.set_start_state_to_current_state()               #    中身は元のまま
        arm.set_goal_state(configuration_name='home')
        plan = arm.plan(single_plan_parameters=params)
        if not plan or context.canceled():                   #    計画は止められないので後で確かめる
            return False
        status = robot.execute(plan.trajectory, controllers=[])
        return status.status == 'SUCCEEDED'                  # 3. 成否を返す

    def stop():                                              # 4. 止める
        execution_manager.stop_execution()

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

crane_x7_examples_py の `plan_and_execute` は結果を返さないので、そのまま使わず、
`plan()` → `canceled()` の確認 → `execute()` → `.status == 'SUCCEEDED'` の形に置き換える。

## 4. 手順が多い動作

```python
def run(self, context):
    steps = [
        ('グリッパを開く', lambda: self.move_gripper(self.GRIPPER_OPEN)),
        ('物体の上へ', lambda: self.move_arm(self.PICK_X, self.PICK_Y, self.LIFTING_HEIGHT)),
        # ...元の main と同じ順に並べる
    ]
    self.set_constraints()
    try:
        for label, step in steps:
            if context.canceled():
                return False        # 取り消されていたら次へ進まない
            context.feedback(label)
            if not step():
                return False        # 失敗（stop() で止められた場合も）
        return True
    finally:
        # Jazzy の MoveItPy には clear_path_constraints が無いので、空の制約で上書きする
        self.arm.set_path_constraints(Constraints())

def stop(self):
    self.execution_manager.stop_execution()   # アームもグリッパも止まる

def _plan_and_execute(self, component, params):
    plan = component.plan(single_plan_parameters=params)
    if not plan:
        return False
    return self.robot.execute(plan.trajectory, controllers=[]).status == 'SUCCEEDED'
```

元の補助関数が結果を捨てていたら、`True` / `False` を返すように変える。

## 5. 動き続けるノード（タイマーで追従など）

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
                if not self.move_to(target):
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

## 6. ビルドの設定

`setup.py` の `entry_points`（元の実行ファイルは残し、スキル版を足す）:

```python
entry_points={
    'console_scripts': [
        'pick_and_place = my_pkg.pick_and_place:main',                 # 元のまま
        'pick_and_place_server = my_pkg.pick_and_place_server:main',   # 足す
    ],
},
```

`package.xml`:

```xml
<exec_depend>manipulator_bt_py</exec_depend>
<exec_depend>moveit_py</exec_depend>
<exec_depend>rclpy</exec_depend>
```

## 7. launch

```python
moveit_config = (
    MoveItConfigsBuilder('crane_x7')
    .moveit_cpp(file_path=os.path.join(share, 'config', 'moveit_py.yaml'))
    .to_moveit_configs()
)
moveit_config.robot_description = {'robot_description': RobotDescriptionLoader().load()}

Node(
    package='my_package',
    executable='pick_and_place_server',   # スキル版の実行ファイル
    output='screen',
    parameters=[moveit_config.to_dict(), {'settle_time': 1.5}],
)
```

MoveItPy は各スキルが自分で持つので move_group は要らない（CRANE-X7 のコントローラだけ起動しておく）。
`moveit_py.yaml` が無ければ crane_x7_examples_py の `config/crane_x7_moveit_py_examples.yaml` を元にする。
スキルが増えるほど MoveIt も増えて重くなるので、1つのノードで複数のスキルを提供してもよい
（その場合も `SkillServer` を複数作るだけ。アームを同時に動かさない管理は BT が行う）。
