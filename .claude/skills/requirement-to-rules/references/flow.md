# A1 需求规则分析流程（参考版）

本文件是 `extract_rules.py` 中 `A1_PROMPT_TEMPLATE` 的说明版，供调整口径时参考。
日常使用时脚本已把完整判据内嵌进 `prompt.md`，不需要读这里。

## 三分流（决定内容进哪个容器）

先问：**答案能否只靠文档内部得出？**

| 容器 | 判据 |
|---|---|
| `rules` | 能，且文档明确成立 |
| `conflicts` | 能，但文档自相矛盾 |
| `gaps` | 不能，因为文档没写 |
| `questions` | 不能，因为需要业务决策或外部事实 |

两条硬约束：内部可判的矛盾不得降级为 questions；需人回答的问题不得冒充 conflicts。

## 六步流程

0. **术语底稿**：通读所有 section（含 `include=false` 的术语表/附录），
   产出「术语 → 定义 → section」。定义只用于消歧，不能作为 `source.quote`。
1. **抽取规则 → rules**：一条规则一个可判定约束；`rule_id` 从 BR-01 连续编号。
2. **第一步半 事实性闸门 E1–E10**：逐条过，任一不过就改规则或降级为 B。
3. **术语与动作一致性 + 双向效应 + 自反触发 → conflicts**。
4. **隐含假设 → gaps**（必填 `check_dimension`）：时间基准、主体归属、实例身份、
   幂等与重复触发、并发与时序。
5. **资损、套利与误报 → conflicts / questions / gaps**。
6. **覆盖查漏 → gaps**：12 维度（正常流程、异常流程、边界值、权限、并发/竞态、
   幂等/重试、数据一致性、状态转换、上下游依赖、输入校验、安全、性能/时效）。

## E1–E10 事实性闸门

| 闸门 | 检查 |
|---|---|
| E1 蕴含 | text 必须被 quote 蕴含，不能只共享 token；不得增加 scope/条件/数值 |
| E2 示例 | 「如/例如/比如/示例/估算/档位如/（45%）」里的数值是示例，不是常量 |
| E3 范围 | 所有/一律/必须/禁止/仅/任何 必须在 quote 中出现，否则按本节主语收窄 |
| E4 字段域 | 一个 field 只能有一个值域；UI 标签与后端枚举分开 |
| E5 可执行 | pattern 仅当原文逐字给出正则；transition 必须同一字段 `[前, 后]` |
| E6 去重 | 同一约束多 section 重复 → 保留一条标 `【联动】`；scope 不同 → cross_section |
| E7 数字串与长度 | 「11 位」只说明长度不说明字符集；须写全数字、码点/字节、trim、全半角 |
| E8 主体过滤 | 计数/金额/聚合类必须写明归属谓词；相邻规则写过「本人」不算 |
| E9 兜底完备 | 字段缺失/非法的兜底必须覆盖该字段值域全部取值 |
| E10 阈值语义 | 告警/停止/置灰阈值是触发器不是上界；须写比较方向、边界是否命中、重置条件 |

## 脚本做的确定性校验（LLM 不擅长的部分）

`finalize` 会检查：

- `rules[]` / `source.quote` 是否**逐字**出现在指定 section 原文（去空白后子串匹配）
  → 不在则记为硬错误，非 `--force` 时拒绝写出。
- `section` 定位失败但 quote 在全文命中 → 警告。
- 标为 `authority=A` 但 text 里的数字不在 quote 中 → 警告（应降 B）。
- `in`/`not_in` 未声明 `exhaustive` → 警告。
- `pattern` 未在 quote 中出现（疑似自造正则）→ 警告。
- `values` 项像整句、或含 `true`/`false` 布尔字面量 → 警告。
- `rule_id` 不连续 / 重复 → 警告。
- `questions.related_rule_ids`、`gaps.affected_rule_ids`、`conflicts.rule_ids`
  引用了未输出的编号 → 警告。
- 有规则但没有任何带 `check_dimension` 的 gap → 警告（第六步查漏可能没做）。

## 与 AstSight 的关系

输出与 `astsight/rules/draft.py` 的 `RuleDraft` 字段兼容，可直接
`python -m astsight rules.import_draft --draft-file rules.draft.json`。
本工具只产出草案，审核与入库仍是 AstSight 的职责。
