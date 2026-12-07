---
name: convert-to-bt-skill
description: 既存の ROS 2 パッケージ（CRANE-X7 などのアームを MoveIt で動かす単一ノード。C++ の MoveGroupInterface や Python の MoveItPy、crane_x7_examples 風の「起動したら1回動いて終わる」ノード、タイマーで追従し続けるノードなど）を、manipulator_BehaviorTreeController の BT から木の RunSkill ノードで呼べるスキル（SkillServer / RunSkill アクションのサーバ）に書き換える。ユーザーが「このノードを BT で使えるようにしたい」「スキルにして」「BT 用に書き換えて」「RunSkill で呼べるように」「SkillServer に載せて」「チームの BT に統合したい」「木から呼びたい」と言ったとき、manipulator_bt や manipulator_bt_py に依存させたいとき、arm_skill_server のような既存のアクションサーバを BT の形に合わせたいときは、言い回しにかかわらず必ずこのスキルを使う。
---

# 既存のパッケージを BT から呼べるスキルに書き換える

manipulator_BehaviorTreeController は「アームを動かす単一ノードは書けるが、状態遷移は書けない人」
向けの最小構成の BT。動作は1つずつ **スキル** として書き、どれをいつ動かすかは XML の木で書く。
このスキルの仕事は、既存のノードを、そのスキルの形に **動作の中身を変えずに** 書き換えること。

書き換える相手の人は、ROS 2 とアームのノードは書けるが、アクション・executor・スレッドには
慣れていないことが多い。変更は最小限にとどめ、何をなぜ変えたかを説明できるようにする。

## まず全体の決まりを押さえる

| 決まり | 理由 |
|---|---|
| 書き換えたコードは **そのノードの持ち主のリポジトリ** に置く（aruco_follower なら aruco_follower）。BT のリポジトリにもチームのリポジトリにも置かない | BT のリポジトリは汎用の仕組みだけを持つ。チームのリポジトリは木・launch・パラメータだけを持つ |
| 依存は `package.xml` に書く（C++ は `manipulator_bt`、Python は `manipulator_bt_py`）。BT のリポジトリや crane_x7_ros を submodule にしたり、中にコピーしたりしない | 取り込みはチームの `team.repos` が1回だけ行う。二重に入ると colcon が Duplicate package names で止まる |
| スキルは BT のことも、外部の変数（モードやキー入力など）のことも知らなくてよい | 「いつ動かすか・いつ止めるか」は木が決める |
| 同じアームを動かす MoveIt の持ち主が、同時に2つ以上動作しないようにする | コントローラは後から届いた軌道に従い、前の動作を黙って捨てる。BT の `RunSkill` が arm を1つずつにするが、BT の外から動かすものは止められない |

## 手順

### 1. 書き換える前に読む

対象のノードを読み、次をはっきりさせてから手を付ける。分からなければ推測で埋めず、ユーザーに聞く。

- **言語と MoveIt の使い方**: C++ の `MoveGroupInterface`（move_group に頼む）か、Python の `MoveItPy`（自分で持つ）か
- **1回の動作とは何か**: `main` で上から下へ1回動いて終わるなら、その全体が1つのスキルになる。
  タイマーで動き続ける（マーカを追い続ける、など）なら、**どうなったら終わり（成功）か** を決める必要がある。
  例: 「目標が `settle_time` 秒変わらなければ成功」「見失って3秒たったら失敗」
- **いくつのスキルに分けるか**: 木から別々に呼びたい動作（例: 正対、home へ戻る、決まった動き）は別のスキルにする。
  1つのノードから複数のスキルを提供してよい
- **入力**: 目標の位置やフレーム名などの設定は、ノードの **パラメータ** で渡す（`RunSkill` の goal は空なので、木から値を渡す口は無い）。
  動作中に変わる値（センサ、外部の変数）は、スキルが自分で topic を購読する
- **起動時の動作**: 起動しただけでアームを動かす処理（`main` の最初で home へ行く、など）は、スキルにしたら削る。
  動かすのは BT に頼まれたときだけにする

### 2. 4か所を変える

動作そのもの（どこへ、どう動かすか）は変えない。変えるのは次の4か所だけ。

| # | 変えるところ | なぜ |
|---|---|---|
| 1 | spin を `MultiThreadedExecutor` にする | 動作中も cancel を受け付けるため。1つのスレッドだと、`move()` が終わるまで cancel が届かない |
| 2 | 動作の本体を関数 `run(context)` にして `SkillServer` に渡す | 起動時に1回ではなく、BT に呼ばれるたびに実行するため |
| 3 | `run` の最後で成否を返す（true / false） | BT は成功・失敗で次を決める |
| 4 | 止める関数 `stop()` を書く | BT に割り込まれたとき、動いている最中のアームを止めるため。`run` とは別のスレッドから呼ばれる |

手順が複数ある動作では、さらに **手順の区切りごとに `context.canceled()` を確かめ、true なら false を返して抜ける**。
手順を「名前と関数の組」の列にすると、確かめる処理を1か所に書ける。

言語ごとの具体的な書き方と、変更前後のコードは、該当するほうを読む:

- C++（`MoveGroupInterface`）: [references/cpp.md](references/cpp.md)
- Python（`MoveItPy`）: [references/python.md](references/python.md)

### 3. 後片付けを必ず通す

`run` は途中の `return false` から抜けることがある（取り消し・失敗）。動作中に設定したもの
（関節の制限 `setPathConstraints` など）は、どこから抜けても外れるようにする。
C++ はデストラクタで外す小さな構造体、Python は `try` / `finally` を使う。

途中で取り消されると、物を掴んだまま止まることがある。後始末（グリッパを開く等）が要るかを
ユーザーに確かめ、要るなら `run` の中で取り消しに気づいたときに行うか、別のスキルにする。

### 4. ビルドと起動の設定

- **C++**: `find_package(manipulator_bt REQUIRED)` と `target_link_libraries(... manipulator_bt::skill_server ...)`、
  `package.xml` に `<depend>manipulator_bt</depend>`
- **Python**: `package.xml` に `<exec_depend>manipulator_bt_py</exec_depend>`、`setup.py` の `entry_points` に実行ファイルを登録
- **launch**: スキルのノードに MoveIt の設定（`MoveItConfigsBuilder(...).to_moveit_configs().to_dict()`）をパラメータで渡す。
  C++ は move_group が動いている前提（実機なら crane_x7_examples の `demo.launch.py`）。
  Python は MoveItPy の設定ファイル（`.moveit_cpp(file_path=...)`）も渡す
- 元の単一ノード（BT なしで動かす版）は、ユーザーが望むなら単体確認用に残してよい。
  ただし **BT 版と同時に起動しない** ことを README やコメントに書く（MoveIt の持ち主が2つになる）

### 5. 木から呼ぶ

```xml
<RunSkill action_name="スキルの名前"/>              <!-- アームを使う（既定 resource="arm"） -->
<RunSkill action_name="speak" resource=""/>       <!-- アームを使わないスキルは並行して動ける -->
```

木と launch（このプロジェクトでどう組み合わせるか）は、チームのリポジトリに置く。スキルのリポジトリには置かない。

### 6. 確かめる

できる範囲で、次の順に確かめる。シミュレーションは PC の負荷が大きいので、同時に1つだけ動かす。

1. ビルドが通る（警告も見る）
2. スキル単体: `ros2 action send_goal /<スキル名> manipulator_bt_msgs/action/RunSkill "{}" --feedback`
   で成功が返る。送っている途中で Ctrl-C を押すと取り消され、アームが止まる
3. 木から: `bt_executor` に木を渡して起動し、割り込み（`{mode}` の切り替えなど）で
   前の動作が止まりきってから次が動く

確かめられなかったこと（実機、取り消しの挙動など）は、報告でそのまま伝える。

## Jazzy で踏みやすい落とし穴

| 落とし穴 | 対処 |
|---|---|
| Python の `MoveItPy` の `PlanningComponent` に `clear_path_constraints` が無い | 空の制約で上書きする: `arm.set_path_constraints(Constraints())` |
| `MoveItPy` の `plan()` は途中で止められない | `plan()` のあとに `context.canceled()` を確かめ、取り消されていたら `execute()` しない |
| `robot.execute()` の戻り値は bool ではない | `.status == 'SUCCEEDED'` で判定する（取り消されると `PREEMPTED`） |
| 往復する関節角の列は TOTG（`apply_totg_time_parameterization`）で時間を割り当てられない（180° の折り返しは未対応） | 各点で速度0にして、時間を自分で割り当てる。動かす前に経路の干渉を確かめる |
| 起動直後に動かすと、コントローラや move_group の準備前で失敗する | launch でスキルの起動を数秒遅らせる。`RunSkill` はサーバが現れるまで待つので、BT 側は順番を気にしなくてよい |

## 報告のしかた

書き換えが終わったら、次の形でまとめる。

```
## 書き換えたもの
- <パッケージ名>: スキル <名前>（<何をするか>）
## 4か所の変更
1. spin: ...
2. run: <元のどの処理を移したか>
3. 成否: <何を成功・失敗とみなすか>
4. stop: <何を止めるか>
（手順ごとの取り消し確認・後片付けを入れた場所）
## 木からの呼び方
<RunSkill action_name="..."/>  …必要なパラメータ・前提
## 確かめたこと / 確かめていないこと
```
