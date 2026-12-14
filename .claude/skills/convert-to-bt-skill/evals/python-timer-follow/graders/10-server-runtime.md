---
type: llm
focus: trace
weight: 1
---

スキル版のノードが MultiThreadedExecutor で spin され、stop の関数が MoveGroupClient の stop() を呼ぶ。計画と実行に MoveItPy を使っていない
