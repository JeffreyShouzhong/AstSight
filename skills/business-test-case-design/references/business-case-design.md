# 业务用例设计契约

## 目标

从已校验的 `case-design-context.json`（由业务模型、场景矩阵和去重来源输入生成）把业务场景展开为详细测试用例。输出供人工审核，不输出代码级测试。

只输出一个 JSON object，不输出 Markdown 围栏、解释或额外文本。

只输出下方 schema 定义的字段，不得把输入上下文中的 `feature_id`、`feature_name`、`summary` 等非输出字段复制到结果中。

## 来源优先级

1. 需求文档描述业务目标、角色、流程、范围和可观察结果。
2. 规则文档描述条件、约束、状态变化、异常和审批逻辑。
3. 技术文档只补充系统边界、渠道、数据、时序和风险。

需求或规则没有写出的行为，不得仅凭技术实现或行业经验补成测试预期。无法确认时写入 `questions` 或 `uncovered_items`。

用例只负责把场景变成可执行步骤。不得新增行为模型中没有依据的规则或场景；需要新增时先回到 `submit-model`。

默认优先展开 `must` 场景形成核心覆盖集。`should` 和 `may` 场景可以暂不展开，框架会写入 `deferred_scenarios`；`must` 场景必须展开或写入 `uncovered_scenarios`。

## 业务术语与前置条件保真

- 用例的 `title`、`objective`、`preconditions`、步骤 `action` 和 `expected_results` 必须沿用需求、规则中的字段名、状态名、枚举值和操作名。
- 不得把原文的完整字段清单改写成 `五字段`、`三字段`、`联合键`、`组合键`、`唯一键` 等原文未出现的简称；原文没有这些词时，应直接重复原文字段名或完整字段清单。
- 不得虚构“用户确认”“业务已确认”等来源。无法确认时写入 `questions`，不得把推测写成既定事实。
- 前置条件会写入 XMind 的 `pc:` 节点，必须自包含且可判定。涉及“已存在记录”“已有记录”“命中记录”或“重叠校验”时，`preconditions` 必须写明原文列出的全部查询字段、比较字段和状态值，不能只写“已存在重叠的审核通过记录”等概括描述。
- `test_data` 只补充具体取值，不能替代 `preconditions` 对判定口径的完整说明。

## 输出结构

```json
{
  "schema_version": 1,
  "context_id": "<照抄 case-design-context.json>",
  "scope": {
    "in_scope": ["..."],
    "out_of_scope": ["..."]
  },
  "cases": [
    {
      "case_key": "pending_partner_cannot_sign",
      "title": "审核未通过的合伙人不能进入签约",
      "objective": "验证审核未通过时签约入口被业务规则拦截",
      "scenario_keys": ["pending_partner_negative"],
      "scenario_type": "negative",
      "priority": "P0",
      "requirement_refs": ["REQ-..."],
      "rule_refs": ["BR-..."],
      "technical_refs": [],
      "roles": ["合伙人"],
      "channels": ["Web"],
      "preconditions": ["合伙人状态为审核未通过"],
      "test_data": {
        "partner_status": "rejected"
      },
      "steps": [
        {
          "action": "使用审核未通过的合伙人账号登录",
          "expected_results": ["成功进入待审核合伙人首页"],
          "assertion_evidence": [
            {
              "assertion": "成功进入待审核合伙人首页",
              "evidence_refs": [
                {
                  "target_id": "BR-...",
                  "quote": "<规则原文中的逐字片段>"
                }
              ]
            }
          ]
        },
        {
          "action": "尝试进入签约页面",
          "expected_results": [
            "系统拒绝进入签约页面",
            "合伙人看到业务文档规定的不可签约提示"
          ],
          "assertion_evidence": [
            {
              "assertion": "系统拒绝进入签约页面",
              "evidence_refs": [
                {
                  "target_id": "BR-...",
                  "quote": "<规则原文中的逐字片段>"
                }
              ]
            },
            {
              "assertion": "合伙人看到业务文档规定的不可签约提示",
              "evidence_refs": [
                {
                  "target_id": "REQ-...",
                  "quote": "<需求原文中的逐字片段>"
                }
              ]
            }
          ]
        }
      ],
      "postconditions": [],
      "risk": "高：错误放行会造成不合规签约",
      "assumptions": [],
      "notes": ""
    }
  ],
  "uncovered_items": [
    {
      "target_id": "BR-...",
      "reason": "规则未定义具体提示文案，无法形成可判定预期"
    }
  ],
  "uncovered_scenarios": [
    {
      "scenario_key": "pending_partner_boundary",
      "reason": "业务文档没有定义边界条件"
    }
  ],
  "questions": [
    {
      "question_key": "contract_review_pending_notice",
      "text": "审核未通过时用户看到的提示文案是什么？",
      "reason": "需求和技术文档描述不一致",
      "impact": "影响用例预期结果",
      "target_ids": ["REQ-...", "BR-..."]
    }
  ]
}
```

## 用例字段规则

- `case_key`：稳定业务标识，匹配 `^[a-z][a-z0-9_]{2,63}$`，同一输出内唯一。
- `title`：业务人员能理解的一句话。
- `objective`：说明该用例验证什么业务结论。
- `scenario_keys`：至少一个，必须存在于 `case-design-context.json` 的 `scenarios`。
- `scenario_type`：只能使用：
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
- `priority`：`P0`、`P1`、`P2` 或 `P3`。
- `requirement_refs`：至少一个 `REQ-` 覆盖目标。
- `rule_refs`：至少一个 `BR-` 覆盖目标。
- `technical_refs`：可选，只能引用 `case-design-context.json` 的 `technical_documents` 中的 `doc_id`。
- `steps`：至少两步。每一步必须包含 `action` 和至少一条 `expected_results`，按业务人员实际操作顺序描述。`assertion_evidence` 用于把每条预期结果绑定到具体引用。
- `preconditions`、`postconditions`、`assumptions`：字符串数组。
- `test_data`：对象、数组或字符串；没有具体数据时使用空对象。
- `uncovered_scenarios`：业务模型中的每个场景都必须展开为用例，或在此处写明未展开原因。

不得输出审核决定、审核人、审核时间或框架生成字段。

## 断言级证据

- `assertion_evidence` 一旦提供，必须覆盖该步骤的全部 `expected_results`：每条预期结果恰好对应一项，重复或遗漏都会拒绝。
- 每项使用 `{assertion, evidence_refs}`；`assertion` 必须逐字等于对应预期结果，`evidence_refs` 至少一项。
- 每个证据引用都必须已经在用例级 `requirement_refs` 或 `rule_refs` 中声明，并包含有效 `target_id` 和原文逐字 `quote`。
- 框架会拒绝与断言没有任何有意义词汇关联的引用。例如“删除用例”只引用“审核通过”枚举原文，即使 ID 存在且 quote 逐字命中，也会被判为不支持断言。
- 词汇关联只是结构证据，不能证明语义蕴含。缺少 `assertion_evidence` 时用例保持 `needs_review`；证据完整但未经独立复核时保持 `unverified`；只有独立语义复核或人工语义检查通过后才是 `passed`。

## XMind 模板映射

最终用例只按 `templates/测试用例格式模版.xmind` 的可见结构输出：

- `case.title` → `tc:用例标题`；
- `case.preconditions` → 一个 `pc:` 节点，多条前置条件用 `；` 连接；无前置条件时写 `pc:无`；
- `steps[].action` → `步骤N:操作步骤`；
- `steps[].expected_results[]` → 对应步骤下的普通子节点，不再添加“预期：”前缀。

`objective`、`priority`、`risk`、`notes`、语义状态和断言证据保存在 XMind topic notes，不改变模板可见层级。`case_key` 与 `case_fingerprint` 只写入 `test-cases.review.xmind` 的 topic labels 用于审核绑定；最终 `test-cases.xmind` 不包含它们和 `审核` 子树。

## 覆盖目标

`case-design-context.json` 的 `targets` 中每个 `include=true` 目标必须满足以下之一：

- 被至少一条用例的 `requirement_refs` 或 `rule_refs` 引用；
- 出现在 `uncovered_items` 并写明原因。

不得为了消除未覆盖而硬凑用例。技术文档不进入覆盖分母。
`requires_clarification=true` 的空正文目标不得被任何用例引用，只能保留在 `uncovered_items`。

## 场景设计

场景设计已在行为模型阶段完成。本阶段只需选择要展开为详细用例的场景，并保证步骤级预期清晰可观察：

1. 每个操作步骤说明用户或业务人员做什么。
2. 每个步骤给出该步骤完成后立即可观察的结果。
3. 最终业务状态放到最后一步预期或 `postconditions`。
4. 一个步骤只验证与该动作直接相关的结果，不把后续状态提前写入。
5. 不得在用例阶段新增行为模型中不存在的场景。
6. 场景包含 `gate_trace` 时，用例步骤必须保留每道判定门及其 `pass` / `match` / `not_evaluated` 顺序；短路门命中后，不得继续验证后续判定门。
7. 前置判定门必须有可观察结果，不能只写进标题、目标或背景描述。

### 可判定预期

只使用需求、规则或人工已确认问题中的具体预期。文档只写“系统应校验”而没有说明拒绝后的业务表现时，应提出问题或声明未覆盖，不能猜测提示文案、状态或处理结果。

## 用例质量

- 一个用例只承担一个清晰测试目标。
- 每一步都有明确动作和预期，避免多个模糊结果混在一个步骤中。
- 同一规则、同一前置状态、同一关键数据和同一预期不应重复生成。
- 异常用例应说明被改变的唯一关键条件。
- 前置数据由用例自己声明，不依赖环境里碰巧存在的真实记录。
- 技术细节只写在 `technical_refs`、`risk`、`assumptions`、`notes` 或 XMind topic notes 中，不进入业务步骤和预期。

提交后框架分别输出两类结论：

- `compliance_score` / `compliance_grade`：只衡量 schema、场景关联、可执行性、预期可观察性、前置数据、业务语言和唯一性等机械约束；追溯性作为硬门禁，不再贡献固定送分。
- `semantic_status`：独立记录语义验证状态，取值为 `unverified`、`needs_review` 或 `passed`。结构合规分 100 仍可能处于 `needs_review` 或 `unverified`，不能作为内容正确性的背书。

独立语义复核使用 `semantic-review` 提交；人工审核中的 `decision_chain_ok` 和 `evidence_relevance_ok` 也是强制检查项。规则见 [validation-rules.md](validation-rules.md) 和 [review-workflow.md](review-workflow.md)。

语义相似度较高的用例会进入 `DUP-*` 分组。不得为了提高覆盖率保留明显重复用例；重复分组由审核人决定保留、合并或修改。

## 问题分类

以下内容进入 `questions`：

- 需求与规则冲突；
- 业务文档与技术文档冲突；
- 缺少拒绝后的用户可见结果；
- 角色、权限或状态归属不清；
- 组合规则判定顺序不清；
- 技术文档提到、但业务文档未定义的异常或降级行为。

问题必须写明原因、影响和受影响覆盖目标。

业务行为模型阶段写入的 `questions` 会由框架自动保留；本阶段可以补充或细化问题，但不得通过输出空问题清单静默丢弃已有问题。
