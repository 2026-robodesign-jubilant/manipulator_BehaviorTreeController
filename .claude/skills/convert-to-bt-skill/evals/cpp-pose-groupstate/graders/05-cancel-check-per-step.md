---
type: llm
focus: trace
weight: 1
---

スキル版の run が、各手順の前に context.canceled() を確かめ、取り消されていたら false を返す
