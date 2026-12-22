# 人工审核流程

## 审核材料

`finish` 首次执行后生成：

- `test-cases.review.xmind`：按上传模板组织、带 `审核` 子树的审核工作文件；
- `coverage.md`：需求/规则到用例的覆盖矩阵；
- `scenario-matrix.md`：每个规则维度及场景覆盖理由；
- `questions.md`：待确认问题。

不再生成 review CSV、测试用例导入 CSV 或测试用例 Markdown。

生成审核材料前可先执行 `semantic-review --workspace <workspace> --input <semantic-review.json>`；未执行时用例保持 `unverified` 或 `needs_review`，不得显示为已通过。

## XMind 模板与审核节点

`test-cases.review.xmind` 的可见用例正文严格沿用 [测试用例格式模版.xmind](../templates/测试用例格式模版.xmind)：

```text
tc:用例标题
├── pc:前置条件
├── 步骤1:操作步骤
│   └── 预期结果
├── 步骤2:操作步骤
│   └── 预期结果
└── 审核
```

- 所有前置条件合并到一个 `pc:` 节点，多条之间用 `；` 分隔；无前置条件时为 `pc:无`。
- 每条步骤使用 `步骤N:操作步骤`，子节点直接写预期结果。
- `case_key` 和 `case_fingerprint` 保存在用例节点 labels 中用于绑定当前版本，不改变可见模板层级。
- `objective`、`priority`、`risk`、`notes`、语义状态和断言证据保存在 XMind topic notes。
- 审核人只填写每个用例末尾的 `审核` 子树。

```text
审核
├── decision: <approve|modify|reject|defer>
├── decision_reason: <结构化原因>
├── reviewer: <审核人>
├── comment: <原因或修改意见>
├── decision_chain_ok: <yes|no>
└── evidence_relevance_ok: <yes|no>
```

只要填写了审核决定，`decision_chain_ok` 和 `evidence_relevance_ok` 就必须同时填写；`approve` 要求两项均为 `yes`。`modify`、`reject` 和 `defer` 必须填写 `decision_reason`，允许值：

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

不要修改 `tc:` 标题、`pc:`、步骤、预期结果、`case_key` 或 `case_fingerprint`。填完保存后，把该 `.xmind` 传给 `finish --review`。

## 回填

```bash
python scripts/case_skill.py finish \
  --workspace <workspace> \
  --review <workspace>/test-cases.review.xmind \
  --reviewer <default-reviewer>
```

`--review` 只接受 `.xmind`。

规则：

- `approve`：接受当前业务用例；
- `modify`：需要按意见修改，不能视为已批准；
- `reject`：该用例不进入最终有效用例集，但保留审核记录；
- `defer`：暂缓，最终结果仍标记为待处理；
- 空白决定：仍为待审核。

审核后生成最终 `test-cases.xmind`。最终文件保持上传模板的可见结构，不包含 `审核` 子树和内部 labels，并且只包含审核结论为 `approve` 的用例；拒绝、暂缓和待审核记录保留在 `review-log.json` 与 `case-draft.reviewed.json`。

## 审核资产保护

- `test-cases.review.xmind` 一经人工修改，`finish` 会拒绝覆盖并保留原文件。
- 工作区已有审核 XMind、review log 或 `semantic-review.json` 时，`submit` 和 `submit-model` 会拒绝原地重算，避免删除已填内容。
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
