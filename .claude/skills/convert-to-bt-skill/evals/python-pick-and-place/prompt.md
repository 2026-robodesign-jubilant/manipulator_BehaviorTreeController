---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

crane_x7_examples_py の pick_and_place をコピーして作った my_crane_x7_py パッケージがある。これを manipulator_BehaviorTreeController の BT から pick_and_place って名前で呼べるようにしたい。途中で BT に止められたらちゃんと止まるようにしてね。ビルドとシミュレーションは不要、書き換えだけでいい。

Input files: my_crane_x7_py/
