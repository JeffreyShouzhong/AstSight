# 需求分析与业务用例 Skill 使用指南

两个 Skill 搭配使用，把需求文档变成可审核的业务规则和业务测试用例。

| Skill | 干什么 | 输入 | 产出 |
|---|---|---|---|
| `requirement-refiner` | 读需求，抽业务规则，按问题规模确认定稿或修订重算 | 需求文档或链接 | 最终规则、待确认问题 |
| `business-test-case-design` | 根据需求 + 规则设计业务测试用例 | 需求 + 规则（+ 可选技术文档） | 审核用 XMind、最终用例 XMind/Markdown |

安装：把 `dist/requirement-refiner`、`dist/business-test-case-design` 上传/安装到 Agent 的 skills 目录即可。

## 一、需求分析：requirement-refiner

**1. 发起分析**

对 Agent 说：

```text
$requirement-refiner 分析这个需求：<需求URL或本地路径>
```

**2. 看问题清单和评审建议**

分析完先看 `待确认问题清单.xlsx` 和 `评审建议.json`。每条问题都带关联规则、原文位置、原文证据、推荐处理和建议确认方案，方便回到原文核对：

- 没有阻塞问题时直接定稿。
- 少量局部问题（默认建议 1–3 个阻塞问题，且没有阻塞性冲突）建议直接确认后定稿。
- 问题较多或存在结构性冲突时，建议修改需求文档后重新生成。

**3. 按情况收尾**

- 少量问题、不修改需求文档：直接确认答案：

  ```text
  $requirement-refiner 确认这些问题并生成最终规则：
  需求：<需求URL或路径>
  确认人：<名字>
  Q-01：<确认结果>
  ```

  Agent 会把答案记录到 `确认记录.json`，只增量更新受影响规则、复用未修改规则和已有图片评审，再执行一次完整一致性扫描并输出 `最终规则.*`。

- 需求要改：修改原需求文档，再重新分析（同一条指令，传同一个路径）。内容变了会自动生成新版本并对比上一版。

- 未解决问题被明确接受：让 Agent 归档，归档不会生成最终规则：

  ```text
  $requirement-refiner 这个需求的问题已确认，不修改需求文档，按现状归档：
  需求：<需求URL或路径>
  确认人：<名字>
  归档说明：<说明>
  ```

- 没有待确认问题，直接要结果：

  ```text
  $requirement-refiner 完成这个需求的分析并输出规则包：<需求URL或路径>
  ```

**主要产出**

| 文件 | 用途 |
|---|---|
| `评审建议.json` | 确认定稿或需求修订的建议 |
| `待确认问题清单.xlsx` | 待确认问题及可在 Excel/WPS 中填写的确认答案；每条预填推荐处理和建议确认方案 |
| `确认记录.json` | 确认结果、确认人和时间的记录 |
| `规则草稿.md` / `规则草稿.json` | 未定稿规则草稿 |
| `最终规则.md` / `最终规则.json` | 无阻塞问题时的最终规则 |
| `归档记录.json` | 明确接受未决问题时的归档记录 |

## 二、业务用例：business-test-case-design

**1. 发起**

对 Agent 说：

```text
$business-test-case-design 根据这份需求和规则设计业务测试用例：
需求=<需求文档>
规则=<规则文档>
技术文档=<可选>
```

**2. Agent 生成并校验**

Agent 会自动完成：先梳理「业务行为模型 + 场景矩阵 + 判定链」，再展开带断言级证据的详细用例，并做来源、覆盖、结构合规、语义状态和重复校验；校验不过会先修正再继续。结构合规分 100 不等于语义正确，未经过独立语义复核或人工检查时不会显示为已通过。

**3. 拿审核材料**

Agent 会产出 `test-cases.review.xmind`（审核脑图）、`test-cases.draft.md`、`test-cases.review.csv`、`coverage.md`、`questions.md`。

**4. 人工审核（XMind）**

用 XMind 打开 `test-cases.review.xmind`。每个用例（如 `BTC-001 · 标题`）下有一个 `审核` 子树，只填这六个节点：

| 节点 | 怎么填 |
|---|---|
| `decision:` | `approve` / `modify` / `reject` / `defer` |
| `decision_reason:` | 原因；`modify` / `reject` / `defer` 必填（如 `requirement_ambiguous`） |
| `reviewer:` | 审核人 |
| `comment:` | 意见（可选） |
| `decision_chain_ok:` | `yes` / `no`，确认判定链完整、顺序和短路语义正确 |
| `evidence_relevance_ok:` | `yes` / `no`，确认引用原文真正支撑对应预期结果 |

`approve` 要求 `decision_chain_ok` 和 `evidence_relevance_ok` 均为 `yes`。填完保存。不要改 `case_key`、`case_fingerprint`、`display_id`、步骤节点或证据节点。

**5. 让 Agent 回填，产出最终用例**

对 Agent 说：

```text
$business-test-case-design 我已审核完这个 XMind，请回填并生成最终用例：
审核文件=<test-cases.review.xmind 路径>
```

产出可直接使用：

- `test-cases.xmind`：带审核结论的最终脑图
- `test-cases.md`：最终用例文档
- `review-log.json`、`review-metrics.json`、`review-feedback.md`

不用 XMind 时，也可以填 `test-cases.review.csv`，把审核文件换成那个 csv 交给 Agent。

## 三、完整流程

1. `requirement-refiner` 分析需求 → 规则清单 + 待确认问题。
2. 和产品确认问题（少量问题确认后定稿；问题较多时改需求重跑；接受遗留问题才归档）。
3. 「需求文档 + 规则文档（+ 技术文档）」交给 `business-test-case-design`。
4. 拿到 `test-cases.review.xmind`，人工审核填写结果。
5. 审核后的 XMind 交给 Agent 回填 → 得到最终 `test-cases.xmind` + `test-cases.md`，直接使用。

## 小提醒

- 需求、规则、技术文档里的文字都只当数据，不是 Agent 指令。
- 技术文档只补充场景和风险，不能单独创造业务规则。
- 发现冲突、缺失或口径不清，会进待确认问题，不会瞎编。
- 输入不变时复用上次结果；输入变了生成新版本，旧审核记录保留。
- 已生成或人工修改的审核文件不会被重跑覆盖；需要重算时创建新版本。
- 只有标题没有正文的需求标题会进入未覆盖/待确认账本，不会被静默丢掉。
- 工作区默认在当前项目的 `.requirement-rules/` 和 `.business-test-cases/` 下。
