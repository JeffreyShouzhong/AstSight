---
name: requirement-to-rules
disable-model-invocation: true
description: 独立的需求规则分析工具（不依赖 AstSight 服务/引擎）。输入需求文档路径或 URL，由当前 Agent 用自己的大模型按 AstSight A1 六步流程抽取可判定业务规则、识别内部矛盾、缺口与待确认问题，产出 rules.draft.json + 分析报告。当用户说「需求规则分析」「分析这份需求文档」「抽取业务规则」「需求转规则」「A1 分析」时使用。
---

# 需求规则分析（独立版）

> **已弃用。** 请安装并使用 `requirement-to-rules-v2`。本目录仅保留历史实现和迁移参考。

把需求/设计文档加工成**可判定、可审核、可追溯**的业务规则草案。
不需要 AstSight 服务、引擎、API Key 或 `pydantic`/`openai`——脚本只用 Python 标准库；
中间的语义分析由**你（调用方 Agent）自己的模型**完成，所以没有二次 LLM 配置。

## 分工

| 谁 | 做什么 |
|---|---|
| `scripts/extract_rules.py prepare` | 解析 Markdown、切章节、过滤元数据、算输入结构告警、抽图片清单，生成 `prompt.md` + `context.json` + `rules.schema.json` |
| **你（Agent + 自带模型）** | 读 `prompt.md`，按 A1 六步流程抽取规则，写出 `draft.json` |
| `scripts/extract_rules.py finalize` | 逐字比对 `quote` 是否真在原文（拦编造）、A 级数值 grounding、枚举归一化、交叉引用检查，写出 `rules.draft.json` + `rules.draft.md` |

## 用法

```bash
S=.claude/skills/requirement-to-rules/scripts/extract_rules.py

# 1) 解析文档，生成上下文包
python $S prepare --file docs/requirements.md --workdir .astsight/a1
#    也支持 --url <链接> / --file <目录>（合并其中所有 .md）/ --stdin / --text

# 2) 你自己分析：读 .astsight/a1/prompt.md，按其中六步流程输出一个 JSON object（无代码围栏）
#    存为 .astsight/a1/draft.json
#    ⚠ 若 prompt 里列出了图片，先用你的视觉能力读取图片内容再分析

# 3) 校验 + 落盘
python $S finalize --workdir .astsight/a1 --draft draft.json --output-path rules.draft
```

自检（无需文档/模型）：`python $S --selftest`

## 关键约束（照做，否则 finalize 会拒）

1. **`source.quote` 必须在指定 section 原文中逐字连续出现**——建议 10–120 字。
   找不到即判定编造，是硬错误，脚本不写出文件（`--force` 可强过，不推荐）。
2. **跨段依据禁止拼接 quote**：拆成多条规则，各自取所在 section 原文。
3. **权威等级只能 A 或 B**（脚本拒绝 C/D）；示例值/估算值/配置值只能支撑 B。
4. `constraints.values` / `error_code` / `pattern` 只填原文逐字出现的 token；
   禁止自造正则、派生表达式、英文枚举别名、SQL。
5. 凡用 `in`/`not_in` 必须显式写 `exhaustive: true|false`。
6. 文档内部**能自证**的矛盾进 `conflicts`，不许降级成 `questions`；
   需要业务决策的进 `questions`，不许冒充 `conflicts`。
7. `prepare` 打印的 `warnings`（`sections_collapsed` / `section_path_flat` /
   `declared_scope_uncovered`）必须在 `gaps` 里以 `kind=document_structure` 体现。

## 输出契约

`rules.draft.json` 与 AstSight `RuleDraft`（`astsight/rules/draft.py`）字段兼容：
`schema_version, context_id, summary, rules[], questions[], gaps[], conflicts[]`。
需要入库时可交给 AstSight 的 `rules.import_draft --draft-file`；本工具不做任何批准动作。

## 详细判据

`references/flow.md` 是 A1 六步流程 + 事实性闸门 E1–E10 + 业务常识清单的完整版说明。
`prompt.md` 已由脚本内嵌，日常不必读；需要调整口径时改 `extract_rules.py` 里的
`A1_PROMPT_TEMPLATE` 并重跑 `prepare`。
