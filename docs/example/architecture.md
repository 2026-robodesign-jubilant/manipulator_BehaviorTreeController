# 例: 紙を読み上げるロボット（robodesign2026_jubilant）

manipulator_BehaviorTreeController をこのプロジェクトでどう使っているかをまとめる。
BT の実行の仕組みそのもの（実行ループ、アクションノードの動き、Blackboard の決まり）は
[../architecture.md](../architecture.md) を参照。

## 前提: このプロジェクトでやること

チームプロジェクト [robodesign2026_jubilant](https://github.com/2026-robodesign-jubilant/robodesign2026_jubilant)
では、アームが机に置かれた紙を見つけて読み上げる。

- ロボット: CRANE-X7（7軸アーム）。手先に RealSense D435 を付けている
- 環境: ROS 2 Jazzy、MoveIt（MoveItPy）、Docker
- 紙: 四隅に ArUco マーカを付けた紙（A4 を横に半分にした大きさ）

1回分の流れ:

1. **探す**: 待機姿勢から見回し、紙のマーカを見つける
2. **正対する**: カメラを紙面の正面へ向け、静止する
3. **読む**: 紙面の文字を OCR で読む。信頼度が低ければ読み直す
4. **読み上げる**: 読んだ文字列を TTS で話す
5. **次の紙を待つ**: いまの紙が取り除かれ、次の紙が置かれるまで待つ

これを繰り返す。そのうえで、**アームの動作量から疲労度を計算し、疲れたら
疲れたモーションをして休む**。疲れるにつれて動きも遅くなる。

### 誰が何を担当するか

BT はこの流れの指揮だけをする。実際の動作や認識は、各リポジトリのスキルサーバが受け持つ。

| スキル（アクション名） | やること | 担当リポジトリ | 状態 |
|---|---|---|---|
| `align_to_target` | 紙面の正面へ正対し、静止したら成功 | [aruco_follower](https://github.com/2026-robodesign-jubilant/aruco_follower) | `follow_marker` をアクション化する予定 |
| `read_text` | 紙面の文字を読む | 未定（OCR） | 未実装 |
| `speak` | 文字列を読み上げる | 未定（TTS） | 未実装 |
| `play_motion` / `move_to_named_pose` | 疲れたモーション、見回し、待機姿勢への移動 | 未定（アーム） | 未実装 |
| `/fatigue` の配信 | 関節の動作量から疲労度を計算する | 未定 | 未実装 |

未実装のものは、いまは `manipulator_bt_mocks` の偽物で置き換えて木を動かしている。

`target_frame` は、いまは単一マーカで追従するときのフレーム `marker_0` にしている。
四隅マーカから紙面重心を求めるようになったら、そのフレーム名に差し替える。

## 1. ノード間のデータの流れ

```mermaid
graph LR
  subgraph BTX["bt_executor（manipulator_bt）"]
    TREE["木<br/>read_document.xml"]
  end

  subgraph SKILL["スキルサーバ（今は mock_skills。本番は各リポジトリ）"]
    ALIGN["align_to_target<br/>（aruco_follower）"]
    READ["read_text<br/>（OCR）"]
    SPEAK["speak<br/>（TTS）"]
    MOTION["play_motion /<br/>move_to_named_pose<br/>（アーム）"]
  end

  FAT["疲労度の計算<br/>（mock_skills / 本番は fatigue_monitor）"]
  TF[("TF<br/>base_link → marker_0")]
  GROOT["Groot2"]

  TREE -- "goal: target_frame, settle_time, velocity_scale" --> ALIGN
  ALIGN -. "result: theta_deg, distance" .-> TREE
  TREE -- "goal: min_confidence" --> READ
  READ -. "result: text, confidence" .-> TREE
  TREE -- "goal: text" --> SPEAK
  TREE -- "goal: motion / pose, intensity" --> MOTION

  FAT -- "topic /fatigue<br/>(std_msgs/Float32)" --> TREE
  TF -- "/tf" --> TREE
  TF -- "/tf" --> ALIGN
  TREE -- "ZeroMQ :1667<br/>実行状態" --> GROOT
```

| 経路 | 何を | 向き |
|---|---|---|
| アクション（実線 goal / 点線 result） | スキルの実行と、その結果 | BT が呼び、スキルサーバが応える |
| topic `/fatigue` | 疲労度 0〜1 | BT は購読するだけ |
| TF | 紙（マーカ）の位置 | BT は見えているかの判定にだけ使う |
| ZeroMQ（ポート 1667） | 実行中の木の状態 | Groot2 で見るときだけ |

OCR で読んだ文字列を TTS に渡すときも、スキルサーバ同士は直接やり取りせず、
BT（の Blackboard）を経由する。

カメラ画像やマーカの四隅の画素座標のように流れ続けるデータは BT を通さず、
使うスキルサーバ（`align_to_target` や `read_text`）が topic を直接購読する。

## 2. Blackboard での受け渡し

```mermaid
graph TB
  subgraph ROOT["Blackboard のルート（bt_executor が起動時に置く）"]
    NODE["node<br/>rclcpp::Node"]
    TFB["tf_buffer<br/>tf2_ros::Buffer"]
  end

  subgraph BB["Blackboard の値（木の中で読み書き）"]
    TF_FRAME["target_frame<br/>'marker_0'"]
    THR["rest_threshold 0.7<br/>exhausted_threshold 1.0"]
    FATIGUE["fatigue"]
    VEL["vel_scale"]
    TEXT["text / confidence"]
  end

  SCRIPT0["Script（木の先頭）"] -- 書く --> TF_FRAME
  SCRIPT0 -- 書く --> THR

  IST["IsTired"] -- 書く --> FATIGUE
  THR -- 読む --> IST
  FATIGUE -- 読む --> SCRIPT1["Script<br/>vel_scale := 0.3 - 0.15 * fatigue"]
  SCRIPT1 -- 書く --> VEL
  FATIGUE -- 読む --> PM["PlayMotion tired<br/>intensity={fatigue}"]

  TF_FRAME -- 読む --> ITV["IsTargetVisible"]
  TF_FRAME -- 読む --> ATT["AlignToTarget"]
  VEL -- 読む --> ATT

  RT["ReadText"] -- 書く --> TEXT
  TEXT -- 読む --> SP["Speak text={text}"]

  NODE -. "@node で取得" .-> IST
  NODE -. "@node で取得" .-> ATT
  TFB -. "@tf_buffer で取得" .-> ITV
```

| 値 | 書く | 読む | 用途 |
|---|---|---|---|
| `target_frame` | 木の先頭の `Script` | `IsTargetVisible`、`AlignToTarget` | 追う紙のフレーム |
| `rest_threshold` / `exhausted_threshold` | 木の先頭の `Script` | `IsTired` | 疲れの2段階の閾値 |
| `fatigue` | `IsTired` | `Script`、`PlayMotion` | 疲労度。速度と疲れたモーションの大きさに使う |
| `vel_scale` | `Script` | `AlignToTarget` | 疲れているほど遅くする |
| `text` / `confidence` | `ReadText` | `Speak` | 読んだ文字列を読み上げに渡す |

## 3. 木の構成（read_document.xml）

```mermaid
graph TB
  MAIN["ReadDocument"] --> REP["Repeat（無限）"]
  REP --> FB["Fallback"]
  FB --> RS["ReactiveSequence<br/>毎 tick 疲労を確かめる"]
  RS --> NT["Inverter: IsTired ≥ 1.0"]
  RS --> ROP["ReadOnePaper"]
  FB --> RESTX["IsTired ≥ 1.0 なら Rest"]

  ROP --> R1["区切りで休む<br/>IsTired ≥ 0.7 なら Rest"]
  ROP --> SRCH["SearchTarget<br/>見えるまで見回す"]
  ROP --> AL["AlignToTarget"]
  ROP --> RD["ReadText（2回まで）"]
  ROP --> SPK["Speak {text}"]
  ROP --> WAIT["WaitForNewTarget<br/>紙が替わるまで待つ"]
```

| サブツリー | やること |
|---|---|
| `ReadOnePaper` | 紙を1枚読む。失敗したら待機姿勢に戻ってやり直す（3回まで） |
| `SearchTarget` | 紙が見えるまで見回す |
| `WaitForNewTarget` | いまの紙が見えなくなり、次の紙が見えるまで待つ |
| `Rest` | 疲れたモーションをして、疲労度が 0.3 を下回るまで休む |

疲れの出し方は2段階。

| 閾値 | いつ休むか | 仕組み |
|---|---|---|
| 0.7 | 読み上げが終わった区切りで | `ReadOnePaper` の先頭で確かめる。動作の途中では止めない |
| 1.0 | 作業の途中でも | `ReactiveSequence` が毎 tick 確かめ、超えたら作業を halt する（動作中のアクションは取り消される） |

疲れて打ち切ったとき以外の失敗は、木全体の失敗にする。

## ロボット無しで試す

```bash
ros2 launch manipulator_bt_mocks mock_demo.launch.py
```

`mock_skills` は、スキル実行中に疲労度が増え、何もしていない間に回復する。
紙の TF は「`visible_sec` 秒見えて `hidden_sec` 秒消える」を繰り返し、紙の差し替えを
真似る。疲れの分岐を試すときは `fatigue_rate` を上げ、`recovery_rate` を下げる。
