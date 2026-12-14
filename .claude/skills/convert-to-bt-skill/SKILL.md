---
name: convert-to-bt-skill
description: 既存の ROS 2 パッケージ（CRANE-X7 などのアームを MoveIt で動かす単一ノード。C++ の MoveGroupInterface や Python の MoveItPy・move_group のアクション、crane_x7_examples 風の「起動したら1回動いて終わる」ノード、タイマーで追従し続けるノードなど）を、manipulator_BehaviorTreeController の BT から木の RunSkill ノードで呼べるスキル（SkillServer / RunSkill アクションのサーバ）にする。元の単体で動く実行ファイルは残し、スキル版を別の実行ファイルとして足す。ユーザーが「このノードを BT で使えるようにしたい」「スキルにして」「BT 用に書き換えて」「RunSkill で呼べるように」「SkillServer に載せて」「チームの BT に統合したい」「木から呼びたい」と言ったとき、manipulator_bt や manipulator_bt_py に依存させたいとき、arm_skill_server のような既存のアクションサーバを BT の形に合わせたいときは、言い回しにかかわらず必ずこのスキルを使う。
---

# 既存のパッケージに、BT から呼べるスキル版を足す

manipulator_BehaviorTreeController は「アームを動かす単一ノードは書けるが、状態遷移は書けない人」
向けの最小構成の BT。動作は1つずつ **スキル** として書き、どれをいつ動かすかは XML の木で書く。
このスキルの仕事は、既存のノードに、そのスキルの形の実行ファイルを **動作の中身を変えずに** 足すこと。
**元の実行ファイルは消さない。** ノードの持ち主は、これまでどおり自分のリポジトリで単体試験を続ける。

書き換える相手の人は、ROS 2 とアームのノードは書けるが、アクション・executor・スレッドには
慣れていないことが多い。変更は最小限にとどめ、何をなぜ変えたかを説明できるようにする。

## まず全体の決まりを押さえる

| 決まり | 理由 |
|---|---|
| 書き換えたコードは **そのノードの持ち主のリポジトリ** に置く（aruco_follower なら aruco_follower）。BT のリポジトリにもチームのリポジトリにも置かない | BT のリポジトリは汎用の仕組みだけを持つ。チームのリポジトリは木・launch・パラメータだけを持つ |
| **元の実行ファイルは残し、スキル版を別の実行ファイルとして足す**（例: `pose_groupstate` はそのまま、`pose_groupstate_server` を足す）。動作の中身はクラスやモジュールに1つだけ置き、両方から使う | 持ち主は単体で動かして試し続ける。中身を1か所にしておけば、片方だけ直して食い違うことがない |
| 依存は `package.xml` に書く（C++ は `manipulator_bt`、Python は `manipulator_bt_py`）。BT のリポジトリを submodule にしたり、中にコピーしたりしない | 取り込みはチームの `team.repos` が1回だけ行う。二重に入ると colcon が Duplicate package names で止まる |
| リポジトリが crane_x7 を **submodule で持っていても、外したり変えたりしない** | 持ち主の単体試験に使っている。チームは `--recursive` なしで `vcs import` するので、submodule は取り込まれず重複しない。ただし submodule のコミットが `team.repos` の crane_x7 とずれていたら、報告で伝える（単体では動くのにチームでは動かない原因になる） |
| スキルは BT のことも、外部の変数（モードやキー入力など）のことも知らなくてよい | 「いつ動かすか・いつ止めるか」は木が決める |
| **アームの計画・実行は move_group（1つ）に頼む。MoveItPy は使わない**（C++ は `MoveGroupInterface`、Python は `manipulator_bt_py` の `MoveGroupClient`）。元のノードが MoveItPy なら、共有する動作の中身ごと置き換える | MoveItPy はノードの中に MoveIt をもう1つ持ち、周りの状況（障害物・手に持っている物）も設定も他のスキルと共有されない。BT は「いつ・どれを動かすか」、move_group は「どう動くか」を受け持つ |
| 同じアームを動かす MoveIt の持ち主が、同時に2つ以上動作しないようにする | コントローラは後から届いた軌道に従い、前の動作を黙って捨てる。BT の `RunSkill` が arm を1つずつにするが、BT の外から動かすものは止められない |

## 手順

### 1. 手を付ける前に読む

対象のノードを読み、次をはっきりさせてから手を付ける。分からなければ推測で埋めず、ユーザーに聞く。

- **言語と MoveIt の使い方**: C++ の `MoveGroupInterface`（move_group に頼む）か、Python の `MoveItPy`（自分で持つ）か。
  Python の `MoveItPy` なら、動作の中身を `MoveGroupClient` に置き換える（[references/python.md](references/python.md) の 3）。
  元の実行ファイルの動きは変わらないが、起動の前提に move_group が加わるので、そのことをユーザーに伝えて README に書く
- **1回の動作とは何か**: `main` で上から下へ1回動いて終わるなら、その全体が1つのスキルになる。
  タイマーで動き続ける（マーカを追い続ける、など）なら、**どうなったら終わり（成功）か** を決める必要がある。
  例: 「目標が `settle_time` 秒変わらなければ成功」「見失って3秒たったら失敗」
- **いくつのスキルに分けるか**: 木から別々に呼びたい動作（例: 正対、home へ戻る、決まった動き）は別のスキルにする。
  1つのノードから複数のスキルを提供してよい
- **入力**: 目標の位置やフレーム名などの設定は、ノードの **パラメータ** で渡す（`RunSkill` の goal は空なので、木から値を渡す口は無い）。
  動作中に変わる値（センサ、外部の変数）は、スキルが自分で topic を購読する
- **起動時の動作**: 起動しただけでアームを動かす処理（`main` の最初で home へ行く、など）は、スキル版には入れない。
  スキル版が動かすのは BT に頼まれたときだけ。元の実行ファイルの動きはそのまま残す
- **動作の中身がどこにあるか**: すでにクラスや関数にまとまっているか、`main` に直接書かれているか。
  `main` に直接書かれていたら、次の手順でクラスや関数に移す

### 2. 動作の中身を共有する形にする

元の実行ファイルとスキル版が、同じ動作の中身を使うように分ける。

```
変更前                          変更後
pose_groupstate.cpp             pose_groupstate.hpp          動作の中身（クラス）。run / stop もここ
  ├─ class PoseGroupstate        pose_groupstate.cpp          元の実行ファイル。main は今までどおり1回動いて終わる
  └─ main（1回動いて終わる）     pose_groupstate_server.cpp   スキル版の実行ファイル。main は SkillServer を作って待つ
```

- 元の `main` が並べていた動作の順番は、クラスの関数（例: `run`）に移し、元の `main` もそれを呼ぶようにしてよい。
  ただし **元の実行ファイルの動き（起動時の home 移動なども含めて）は変えない**
- 補助関数が結果を捨てていたら（`void` や戻り値を見ない）、成否を返すように変える。元の `main` は戻り値を無視すればよいので、動きは変わらない
- スキル版の実行ファイル名は、元の名前に `_server` を付けるのを基本にする。アクション名（木の `action_name`）は、ユーザーが指定しなければ元の名前と同じにする
- 元の実行ファイルとスキル版は、**同時に起動しない**（同じアームを動かす MoveIt の持ち主が2つになる）。このことを README かコメントに書く

### 3. スキル版で4か所を変える

動作そのもの（どこへ、どう動かすか）は変えない。スキル版の実行ファイルで、次の4か所を元と変える。

| # | 変えるところ | なぜ |
|---|---|---|
| 1 | spin を `MultiThreadedExecutor` にする | 動作中も cancel を受け付けるため。1つのスレッドだと、`move()` が終わるまで cancel が届かない |
| 2 | 動作の本体を関数 `run(context)` にして `SkillServer` に渡す | 起動時に1回ではなく、BT に呼ばれるたびに実行するため |
| 3 | `run` の最後で成否を返す（true / false） | BT は成功・失敗で次を決める |
| 4 | 止める関数 `stop()` を書く | BT に割り込まれたとき、動いている最中のアームを止めるため。`run` とは別のスレッドから、`run` が取り消しに気づくまで繰り返し呼ばれるので、何度呼ばれても困らない処理にする |

手順が複数ある動作では、さらに **手順の区切りごとに `context.canceled()` を確かめ、true なら false を返して抜ける**。
手順を「名前と関数の組」の列にすると、確かめる処理を1か所に書ける。

言語ごとの具体的な書き方と、変更前後のコードは、該当するほうを読む:

- C++（`MoveGroupInterface`）: [references/cpp.md](references/cpp.md)
- Python（`MoveGroupClient`。元が MoveItPy のときの置き換え方も）: [references/python.md](references/python.md)

### 4. 後片付けを必ず通す

`run` は途中の `return false` から抜けることがある（取り消し・失敗）。動作中に設定したもの
（関節の制限 `setPathConstraints` など）は、どこから抜けても外れるようにする。
C++ はデストラクタで外す小さな構造体、Python は `try` / `finally` を使う。

途中で取り消されると、物を掴んだまま止まることがある。後始末（グリッパを開く等）が要るかを
ユーザーに確かめ、要るなら `run` の中で取り消しに気づいたときに行うか、別のスキルにする。

### 5. ビルドと起動の設定

- **C++**: スキル版の実行ファイルを `add_executable` で足し、`find_package(manipulator_bt REQUIRED)` と
  `target_link_libraries(<スキル版> ... manipulator_bt::skill_server ...)`。元の実行ファイルの設定はそのまま残す。
  `package.xml` に `<depend>manipulator_bt</depend>`
- **Python**: `setup.py` の `entry_points` に、元の実行ファイルを残したままスキル版を足す。
  `package.xml` に `<exec_depend>manipulator_bt_py</exec_depend>`
- **launch**: どちらも move_group が動いている前提（実機なら crane_x7_examples の `demo.launch.py`）。
  C++ はスキルのノードに MoveIt の設定（`MoveItConfigsBuilder(...).to_moveit_configs().to_dict()`）をパラメータで渡す。
  Python は MoveIt の設定を渡さない（`MoveGroupClient` は move_group に頼むだけ）。元にあった `config/moveit_py.yaml` は消す
- 元の実行ファイルを起動する launch があれば、それも変えずに残す。スキル版を起動する launch を足すかどうかは、
  そのリポジトリの単体試験に要るかで決める（木と `bt_executor` を起動する launch はチームのリポジトリに置く）

### 6. 木から呼ぶ

```xml
<RunSkill action_name="スキルの名前"/>              <!-- アームを使う（既定 resource="arm"） -->
<RunSkill action_name="speak" resource=""/>       <!-- アームを使わないスキルは並行して動ける -->
```

木と launch（このプロジェクトでどう組み合わせるか）は、チームのリポジトリに置く。スキルのリポジトリには置かない。

### 7. 確かめる

できる範囲で、次の順に確かめる。シミュレーションは PC の負荷が大きいので、同時に1つだけ動かす。

1. ビルドが通る（警告も見る）。元の実行ファイルとスキル版の両方ができている
2. 元の実行ファイル: 今までどおり `ros2 run` で1回動いて終わる
3. スキル単体: `ros2 action send_goal /<スキル名> manipulator_bt_msgs/action/RunSkill "{}" --feedback`
   で成功が返る。送っている途中で Ctrl-C を押すと取り消され、アームが止まる
4. 木から: `bt_executor` に木を渡して起動し、割り込み（`{mode}` の切り替えなど）で
   前の動作が止まりきってから次が動く

確かめられなかったこと（実機、取り消しの挙動など）は、報告でそのまま伝える。

## Jazzy で踏みやすい落とし穴

| 落とし穴 | 対処 |
|---|---|
| move_group は計画そのものを途中で止めない | 計画中に取り消すと、計画が終わった時点で実行に進まずに止まる（アームは動かないが、返るまで最大で計画時間かかる）。`MoveGroupClient.stop()` はそれも含めて扱うので、`run` 側で特別なことはしない |
| move_group の `/execute_trajectory` は goal を取り消しても実行中の軌道を止めない | `/trajectory_execution_event` に `stop` も送る（`MoveGroupClient.stop()`、C++ の `MoveGroupInterface::stop()` と同じ） |
| 往復する関節角の列は TOTG（`apply_totg_time_parameterization`）で時間を割り当てられない（180° の折り返しは未対応） | 各点で速度0にして、時間を自分で割り当てる。動かす前に経路の干渉を確かめる |
| 起動直後に動かすと、コントローラや move_group の準備前で失敗する | launch でスキルの起動を数秒遅らせる。`RunSkill` はサーバが現れるまで待つので、BT 側は順番を気にしなくてよい |

## 報告のしかた

書き換えが終わったら、次の形でまとめる。

```
## 足したもの
- <パッケージ名>: スキル <名前>（<何をするか>）
  - 元の実行ファイル: <名前>（変更なし／中身の共有のために変えた点）
  - スキル版の実行ファイル: <名前>
  - 動作の中身の置き場所: <ファイル>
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
