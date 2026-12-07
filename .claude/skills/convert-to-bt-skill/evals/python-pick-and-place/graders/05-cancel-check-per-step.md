---
type: llm
focus: trace
weight: 1
---

run が各手順の前に context.canceled() を確かめ、取り消されていたら False を返す
