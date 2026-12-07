---
type: llm
focus: trace
weight: 1
---

home → vertical → home の各手順の前に context.canceled() を確かめ、取り消されていたら false を返す
