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

## 审核表

`test-cases.review.csv` 固定列：

```text
case_key,display_id,title,quality_score,quality_grade,review_priority,semantic_group,decision,decision_reason,reviewer,comment
```

审核人只填写：

- `decision`：`approve`、`modify`、`reject` 或 `defer`；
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

`case_key`、`display_id`、`title`、质量字段和 `semantic_group` 由 skill 维护。删除或改变 `case_key` 会让历史审核失去关联。

`test-cases.review.csv` 是审核工作台，不是测试用例导入文件。已审核后生成的 `test-cases.csv` 才按上传模板的 13 列格式输出，且只包含审核结论为 `approve` 的用例；列映射见 [csv-export.md](csv-export.md)。

## XMind 审核

`test-cases.review.xmind` 可以直接用 XMind 打开。每个用例节点（`BTC-xxx · 标题`）下有一个 `审核` 子树，审核人只改这四个节点的值：

```text
审核
├── decision: <approve|modify|reject|defer>
├── decision_reason: <结构化原因>
├── reviewer: <审核人>
└── comment: <原因或修改意见>
```

`decision_reason` 允许值与 CSV 审核表一致；`modify`、`reject`、`defer` 必填。不要改动 `case_key`、`display_id` 或步骤节点，否则历史关联会失效。填完保存后，把该 `.xmind` 传给 `finish --review`。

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

审核后生成可直接使用的最终 `test-cases.xmind`（带审核结论）、`test-cases.md` 和 `test-cases.csv`。

## 最终状态

- 所有用例都有决定：`reviewed`。
- 仍有空白或 `defer`：`reviewed_incomplete`。
- `modify` 或 `reject` 不等于文档整体失败，但会在审核摘要中单列。

`review-metrics.json` 记录首次采用率、最终采用率、当前审核采用率、决定分布、结构化原因分布、按决定统计的平均质量分、按场景级别统计的采用率和语义重复组数量。90% 采用率作为观测目标展示，不用于阻断审核。

首次采用率指用例第一次进入审核即得到 `approve`；最终采用率指当前审核结果中被采用的用例比例。

`review-feedback.json/.md` 把高频审核原因、已采用示例和扩展场景待办整理为下一版上下文。下一版 `start` 会自动读取紧邻上一版反馈，并写入新的 `feedback-context.json`。

## 变更后复审

需求、规则或用例内容变化后：

- 新增用例需要审核；
- 内容指纹变化的用例需要重新审核；
- 未变化且已有人工决定的用例保留历史决定；
- 已从当前草案删除的用例进入版本对比的 removed 列表。

Agent 不得猜测复核结论，也不得自动把 `modify` 改成 `approve`。
