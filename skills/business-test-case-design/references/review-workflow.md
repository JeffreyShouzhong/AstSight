# 人工审核流程

## 审核材料

`finish` 首次执行后生成：

- `test-cases.draft.md`：供业务、产品和 QA 阅读；
- `test-cases.draft.csv`：按测试用例导入模板生成的全部草案用例；
- `test-cases.review.xmind`：供人工审核的脑图，每个用例下带 `审核` 子树；
- `test-cases.review.csv`：逐条审核表（与 XMind 二选一）；
- `coverage.md`：需求/规则到用例的覆盖矩阵；
- `scenario-matrix.md`：每个规则维度及场景覆盖理由；
- `questions.md`：待确认问题。

生成审核材料前可先执行 `semantic-review --workspace <workspace> --input <semantic-review.json>`；未执行时用例保持 `unverified` 或 `needs_review`，不得显示为已通过。

## 审核表

`test-cases.review.csv` 固定列：

```text
case_key,display_id,title,case_fingerprint,compliance_score,compliance_grade,semantic_status,review_priority,semantic_group,decision_chain_ok,evidence_relevance_ok,decision,decision_reason,reviewer,comment
```

审核人只填写：

- `decision`：`approve`、`modify`、`reject` 或 `defer`；
- `decision_chain_ok`：`yes` 或 `no`，审核人是否确认判定门完整、顺序正确且短路语义无误；
- `evidence_relevance_ok`：`yes` 或 `no`，审核人是否确认引用原文真正支撑对应断言；
- `decision_reason`：结构化原因；
- `reviewer`：审核人；
- `comment`：原因或修改意见。

`modify`、`reject` 和 `defer` 必须填写 `decision_reason`。允许值：

- `requirement_ambiguous`
- `wrong_business_rule`
- `duplicate_case`
- `not_business_relevant`
- `expected_result_unclear`
- `precondition_incomplete`
- `not_executable`
- `wrong_priority`
- `scope_error`
- `technical_leakage`
- `quality_score_disagreement`
- `other`

只要填写了审核决定，`decision_chain_ok` 和 `evidence_relevance_ok` 就必须同时填写；`approve` 要求两项均为 `yes`，任一为 `no` 时必须改为 `modify`、`reject` 或 `defer` 并说明原因。

`case_key`、`display_id`、`title`、`case_fingerprint`、`compliance_score`、`compliance_grade`、`semantic_status` 和 `semantic_group` 由 skill 维护。删除或改变 `case_key` 会让历史审核失去关联；修改 `case_fingerprint` 或复用内容已变化版本的旧审核文件会被拒绝。

`test-cases.review.csv` 是审核工作台，不是测试用例导入文件。已审核后生成的 `test-cases.csv` 才按上传模板的 13 列格式输出，且只包含审核结论为 `approve` 的用例；列映射见 [csv-export.md](csv-export.md)。

## XMind 审核

`test-cases.review.xmind` 可以直接用 XMind 打开。每个用例节点（`BTC-xxx · 标题`）下带有只读的 `case_key`、`case_fingerprint` 和断言证据，以及一个 `审核` 子树。审核人只改 `审核` 子树中这六个节点的值：

```text
审核
├── decision: <approve|modify|reject|defer>
├── decision_reason: <结构化原因>
├── reviewer: <审核人>
├── comment: <原因或修改意见>
├── decision_chain_ok: <yes|no>
└── evidence_relevance_ok: <yes|no>
```

`decision_reason` 允许值与 CSV 审核表一致；`modify`、`reject`、`defer` 必填。`decision_chain_ok` 和 `evidence_relevance_ok` 对所有已决定用例必填，`approve` 要求两项均为 `yes`。不要改动 `case_key`、`case_fingerprint`、`display_id`、步骤节点或证据节点，否则历史关联会失效。填完保存后，把该 `.xmind` 传给 `finish --review`。

## 回填

```bash
python scripts/case_skill.py finish \
  --workspace <workspace> \
  --review <workspace>/test-cases.review.xmind \
  --reviewer <default-reviewer>
```

`--review` 也支持 `test-cases.review.csv`。

规则：

- `approve`：接受当前业务用例；
- `modify`：需要按意见修改，不能视为已批准；
- `reject`：该用例不进入最终有效用例集，但保留审核记录；
- `defer`：暂缓，最终文档标记为待处理；
- 空白决定：仍为待审核。
- 重复回填审核文件时，未出现在本次文件中的用例保留上一次审核状态；只有显式填写空白决定才会重置为待审核。

审核后生成可直接使用的最终 `test-cases.xmind`（带审核结论）、`test-cases.md` 和 `test-cases.csv`。

## 审核资产保护

- `test-cases.review.csv` 和 `test-cases.review.xmind` 一经人工修改，`finish` 会拒绝覆盖并保留原文件。
- 工作区已有审核资产、review log 或 `semantic-review.json` 时，`submit` 和 `submit-model` 会拒绝原地重算，避免删除已填内容。
- 需要根据新模型或新用例重算时，先运行 `start` 创建新版本；旧审核文件继续留在旧版本。

## 最终状态

- 所有用例都有 `approve`、`modify` 或 `reject` 决定，且没有空白或 `defer`：`reviewed`。
- 仍有空白或 `defer`：`reviewed_incomplete`。
- `modify` 或 `reject` 不等于文档整体失败，但会在审核摘要中单列。

`review-metrics.json` 记录首次采用率、最终采用率、当前审核采用率、决定分布、结构化原因分布、按决定统计的平均结构合规分、语义状态分布、按场景级别统计的采用率和语义重复组数量。90% 采用率作为观测目标展示，不用于阻断审核。

首次采用率指用例第一次进入审核即得到 `approve`；最终采用率指当前审核结果中被采用的用例比例。

`review-feedback.json/.md` 把高频审核原因、已采用示例和扩展场景待办整理为下一版上下文。下一版 `start` 会自动读取紧邻上一版反馈，并写入新的 `feedback-context.json`。

## 变更后复审

需求、规则或用例内容变化后：

- 新增用例需要审核；
- 内容指纹变化的用例需要重新审核；
- 未变化且已有人工决定的用例保留历史决定；
- 模型改写 `case_key` 但业务内容未变时，框架按内容身份匹配并保留审核决定，映射写入 `version-comparison.json` 的 `renamed`；
- 已从当前草案删除的用例进入版本对比的 removed 列表。

Agent 不得猜测复核结论，也不得自动把 `modify` 改成 `approve`。
