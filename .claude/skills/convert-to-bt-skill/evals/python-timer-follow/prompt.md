---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

my_follower_py の follow_marker はタイマーで1秒ごとにマーカの真上へ動き続けるノードなんだけど、これを manipulator_BehaviorTreeController の BT から follow_marker って名前で呼べるスキルにしたい。BT の木で次の動作に進めるように、ちゃんと終わるようにしてほしい。書き換えだけでいいよ（ビルド・シミュレーションなし）。

Input files: my_follower_py/
