# 业务行为模型与场景矩阵设计契约

## 目标

先理解业务，再设计用例。输出一个单一 JSON object，描述业务角色、对象、状态、规则、场景和覆盖理由。

只输出 JSON，不输出 Markdown 围栏或解释。

只输出下方 schema 定义的字段，不得把输入上下文中的 `feature_id`、`feature_name`、`summary` 等非输出字段复制到结果中。

## 原则

- 需求文档和规则文档是业务事实源。
- 技术文档只补充风险、系统边界和需要确认的差异。
- 每条规则必须能追溯到需求和规则覆盖目标。
- 每个场景必须来自需求或规则中的明确行为。
- 无法确认时写入 `questions` 或 `uncovered_items`。
- 不得在场景阶段新增业务规则。
- `targets[]` 中 `requires_clarification=true` 的空正文目标不能生成场景，必须列入 `uncovered_items`，必要时同时写入 `questions`。

## 业务术语与前置条件保真

- 原文中的字段名、状态名、枚举值、操作名和判定项必须原样保留；不得改写成原文未出现的业务名词、数量简称或组合键。
- 原文用完整字段清单表达判定条件时，必须保留该清单，例如原文写 `【字段A】+【字段B】+【字段C】`，不得概括成“三字段”或“联合键”。
- 不得在 `statement`、`notes`、`assumptions` 或 `preconditions` 中虚构“用户确认”“业务已确认”等来源；只有输入文档明确包含该确认时才能引用。
- 涉及“已存在记录”“已有记录”“命中记录”或“重叠校验”等前置条件时，`scenarios[].preconditions` 必须自包含地写明原文列出的全部查询字段、比较字段和状态值。只写“已存在重叠的审核通过记录”不够，因为它没有定义记录按什么字段命中、比较了什么时间范围。
- `business_data` 用于补充可执行数据，不能替代前置条件中对业务判定口径的完整描述。

## 输出结构

```json
{
  "schema_version": 1,
  "context_id": "<照抄 business-model-context.json>",
  "scope": {
    "in_scope": ["..."],
    "out_of_scope": ["..."]
  },
  "roles": ["合伙人", "审核人员"],
  "business_objects": ["注册申请", "合伙人状态"],
  "states": ["待审核", "审核通过", "审核未通过"],
  "rules": [
    {
      "model_key": "pending_partner_sign_rule",
      "title": "待审核合伙人不能签约",
      "statement": "合伙人处于待审核状态时不得进入签约流程",
      "requirement_refs": ["REQ-..."],
      "rule_refs": ["BR-..."],
      "conditions": ["合伙人状态为待审核"],
      "outcomes": ["拒绝进入签约流程"],
      "exceptions": [],
      "notes": ""
    }
  ],
  "scenarios": [
    {
      "scenario_key": "pending_partner_cannot_sign",
      "title": "待审核合伙人尝试签约",
      "dimension": "negative",
      "target_ids": ["REQ-...", "BR-..."],
      "generation_level": "must",
      "business_value": "high",
      "risk_level": "high",
      "priority": "P0",
      "preconditions": ["合伙人状态为待审核"],
      "business_data": {
        "partner_status": "pending"
      },
      "action_summary": "待审核合伙人尝试进入签约流程",
      "expected_outcome": "系统拒绝进入签约流程",
      "risk": "高：错误放行会造成不合规签约",
      "assumptions": []
    }
  ],
  "scenario_matrix": [
    {
      "target_id": "BR-...",
      "dimension_scenarios": {
        "negative": ["pending_partner_cannot_sign"]
      },
      "not_applicable_dimensions": [
        "positive",
        "boundary",
        "decision",
        "state_transition",
        "permission",
        "idempotency",
        "data_consistency",
        "integration",
        "notification",
        "audit",
        "other"
      ],
      "not_applicable_reason": "该规则只描述待审核状态的禁止路径，其余维度不适用。",
      "not_applicable_reasons": {
        "permission": "权限边界由同一规则覆盖，不单列权限场景。"
      }
    }
  ],
  "uncovered_items": [],
  "questions": []
}
```

## 字段规则

- `model_key` 和 `scenario_key` 使用 `^[a-z][a-z0-9_]{2,63}$`。
- `rules[].requirement_refs`、`rules[].rule_refs`：每个数组至少一项。
- `dimension` 只允许：
  - `positive`
  - `negative`
  - `boundary`
  - `decision`
  - `state_transition`
  - `permission`
  - `idempotency`
  - `data_consistency`
  - `integration`
  - `notification`
  - `audit`
  - `other`
- `scenarios[].target_ids` 至少包含一个需求目标和一个规则目标。
- `generation_level`：
  - `must`：核心覆盖集，必须展开为用例或声明缺口；
  - `should`：建议覆盖；
  - `may`：扩展覆盖。
- `business_value`、`risk_level`：使用 `high`、`medium` 或 `low`。
- 每个活跃覆盖目标至少需要一个 `must` 场景，除非该目标已声明未覆盖。
- `scenario_matrix` 优先使用紧凑目标格式：每个活跃目标一条对象，包含 `target_id`、`dimension_scenarios` 和 `not_applicable_dimensions`。框架会确定性展开成完整的目标 × 12 维矩阵并继续执行完整校验；兼容旧版逐行格式。
- 每个活跃目标的 12 个维度必须在 `dimension_scenarios` 的键和 `not_applicable_dimensions` 中恰好出现一次：前者给出至少一个场景，后者必须通过 `not_applicable_reasons[dimension]` 或目标级 `not_applicable_reason` 给出不适用原因。
- 一个维度不能同时出现在场景映射和不适用列表中；同一维度的场景必须与该场景的 `dimension` 和 `target_ids` 一致。
- `uncovered_items` 用于无法形成场景的覆盖目标。
- `questions` 只填写 `text`、`reason`、`impact`、`target_ids`，不要生成 `question_key`。问题正文、原因和影响必须全部使用中文，不得包含英文字母。模型阶段的待确认问题会带入用例阶段，框架会按 `target_ids` 自动关联并列出影响的用例。

## 判定链

存在顺序判定、前置判定门或短路条件时，顶层增加 `decision_chains`：

```json
{
  "decision_chains": [
    {
      "chain_key": "partner_sign_gate_chain",
      "title": "合伙人签约资格判定链",
      "requirement_refs": ["REQ-..."],
      "rule_refs": ["BR-..."],
      "gates": [
        {
          "gate_key": "pending_status_gate",
          "order": 1,
          "condition": "合伙人状态为待审核",
          "outcome": "拒绝进入签约流程",
          "rule_model_keys": ["pending_partner_sign_rule"],
          "short_circuit_on_match": true,
          "notes": ""
        },
        {
          "gate_key": "approval_status_gate",
          "order": 2,
          "condition": "合伙人状态为审核通过",
          "outcome": "允许进入签约流程",
          "rule_model_keys": ["approved_partner_can_sign"],
          "short_circuit_on_match": false,
          "notes": ""
        }
      ]
    }
  ]
}
```

- 每条链的 `order` 必须从 `1` 连续递增；`gate_key` 全模型唯一。
- `rule_model_keys` 必须引用已定义 `rules[].model_key`。
- `short_circuit_on_match=true` 表示该门命中后立即短路，后续门不再评估。
- 关联判定链的 `must` 场景必须提供 `gate_trace`，按 `order` 列出每一门：

```json
{
  "gate_trace": [
    {"gate_key": "pending_status_gate", "result": "pass"},
    {"gate_key": "approval_status_gate", "result": "match"}
  ]
}
```

- `result` 只能是 `pass`、`match` 或 `not_evaluated`。
- 只有前置短路门已经 `match` 时，后续门才能标为 `not_evaluated`；短路后不能继续出现 `pass` 或 `match`。
- 每个短路门至少需要一个 `must` 场景覆盖其 `match`，每个非末位门至少需要一个 `must` 场景覆盖其 `pass`。缺少任何一门都拒绝提交。

## 场景设计维度

逐项判断；不适用时写明原因：

1. 正常业务路径。
2. 明确拒绝、失败或错误分支。
3. 数值、日期、金额、次数和枚举边界。
4. 多条件组合、判定顺序和互斥条件。
5. 状态流转、不可逆状态和前置状态。
6. 角色、权限、数据归属和权限边界风险。
7. 重复提交、幂等、频控和重试。
8. 业务数据前后一致性。
9. 异步处理的中间态和最终一致。
10. 外部系统成功、失败、超时和降级对业务的影响。
11. 通知、消息、审批、审计和留痕。
12. 业务或合规高风险场景。

## 判定表与判定链

多条件规则在 `rules[].conditions`、`scenarios` 和 `decision_chains` 中表达关键组合与顺序。独立条件优先使用等价类和判定表；存在“先检查哪一门、命中后是否短路”的语义时必须使用 `decision_chains`，不能只把所有条件并列写进 `conditions`。

## 核心覆盖集

先生成 `must` 场景形成最小核心覆盖集。`should` 和 `may` 场景用于扩展覆盖；如果详细用例阶段没有展开，框架会自动写入 `deferred_scenarios`，作为后续测试设计待办，不视为规则缺口。

## 问题

需求冲突、业务文档与技术文档冲突、缺少可观察结果、角色或状态不清时，必须写入 `questions`，不得自行裁决。
