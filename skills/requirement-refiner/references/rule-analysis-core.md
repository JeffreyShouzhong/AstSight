# 需求规则抽取 · 核心契约

> 每次规则分析必读。完整示例与扩展说明在同目录 `rule-analysis.md`；遇到复杂状态机、资金/权益/结算公式、跨章节约束、大量规则或不确定判定时，先读取完整参考。
> 本阶段只生成需求业务规则、冲突、缺口和待确认问题，不生成接口契约、测试资产或实现推测。全量跨规则独立扫描由一致性扫描完成；本阶段只做本次输出内部的自洽预检。

## 输入与基础约束

- `context_id` 必须照抄输入；`rules[].type` 只允许 `business_constraint`、`validation`、`calculation`、`state_transition`、`error_handling`、`data_consistency`、`other`。权限、安全、幂等、并发写入 `gaps[].check_dimension` 或 `impact`，不是 `type`。
- `context.documents[]` 中 `include=false` 的内容（版本记录、背景、目录、附录）只能帮助理解或消歧，不得作为规则 `source`；术语表/名词解释必须先读，但引用仍来自 `include=true` 的 section。
- `contract_model.operations[]` 只提供已知接口/字段摘要；`contract_model.gaps` 不得补成事实。不输出代码反推（CR）规则。
- `rule_id` 可省略（框架按顺序分配稳定 `BR-NN`）；提供时从 `BR-01` 连续编号、不跳号且不得重复。`related_rule_ids` / `affected_rule_ids` / `rule_ids` 只能引用本次实际输出的规则；引用不存在的编号会被拒绝。
- 当 `context.documents` 只有一份文档时，规则 `source.doc` 与 `source.based_on.doc` 均可省略，框架会自动补全唯一文档；多文档时必须显式填写。`source.kind=confirmed` 的主来源固定为 `确认记录.json`。
- `source.section` 必须取自输入 section 的 `path` 或 `number`；`source.quote` 必须是该 section 文本中逐字连续片段，不得拼接、改写或省略。建议 10–120 字。
- `authority` 只能是 `A` 或 `B`；`source.kind` 只能是 `explicit`、`inferred` 或 `confirmed`。

### 已确认决策（`source.kind=confirmed`）

只有提示词明确提供已确认答案时才能使用：

- `source.doc="确认记录.json"`，`source.section` 填问题编号；
- 用 `source.question_id` 和/或 `source.fingerprint` 指向确认记录；
- `source.quote` 必须是确认答案中的逐字片段；
- 同时依赖需求原文时，在 `source.based_on` 保留原文的 `doc` / `section` / `quote`；
- 规则文本、约束和关系 token 必须落在确认引用或 `based_on` 引用中；
- 不得把确认内容冒充需求原文，不得再次原样输出已确认的问题。

### 输入完整性（先读 `context.warnings`）

- `sections_collapsed:<doc>`：整篇只有一个大 section，禁止用整篇充当 quote；每条 quote 只覆盖规则所需最小片段，并输出 `kind=document_structure` gap。
- `section_path_flat:<doc>`：缺少标题层级，规则与章节映射不可靠；同样输出 `document_structure` gap，不得把流程图/范围清单当详细规则来源。
- `declared_scope_uncovered:<doc>`：声明覆盖但正文没有对应功能小节；每个缺失页面输出 `document_structure` gap（`check_dimension=normal_flow`），不得臆测详细规则。
- `duplicate_section_path:<doc>#<path>`：存在同名章节；同一个 path 可凭 quote 精确定位，编号唯一时优先用 `number`，仍应在 `summary` 提醒证据定位存在重复标题。

## 三分流判据

对待输出内容先问：答案能否只靠文档内部得出？

| 容器 | 判据 | 处理 |
|---|---|---|
| `rules` | 能且文档明确成立 | 框架直接消费 |
| `conflicts` | 能，但文档自相矛盾 | 当场定性，不让人回答 |
| `gaps` | 不能，因为文档没写 | 回写需求 |
| `questions` | 不能，需要业务决策或外部事实 | 人回答 |

硬约束：内部可判矛盾不得降级为 `questions`；需要人回答的问题不得冒充 `conflicts`；同一发现只进一个容器。

## 规则拆分与准入

- 一条规则只表达一个独立可判定约束，包含条件与结果。
- 依据跨多个 section 时，禁止拼接多个 quote；拆成多条规则，或通过 `conflicts` 关联，或在文本中标 `【联动：<定位>】`。
- 不能判成通过/失败的内容不是规则：背景、目标、功能/入口清单、流程转录、纯技术选型、模糊体验描述均不得进入 `rules`；需要时进入 `gaps` 或 `questions`，并在 `summary` 说明丢弃了描述性内容。

## 数值与权威等级

- 数字先分类：`constraint` 可作判定；`example`（如/例如/示例/参考）只说明格式，不得当固定值；`estimate`（估算/约/左右）不得标 A；`default` 可作规则但必须说明是否可修改。无法判断时按 `example` 处理并记 gap。
- `A`：文档显式写明且含具体数字、枚举、状态码、错误码或字段定义；具体值必须逐字出现在 `quote` 中。`A` 还必须满足：性能/容量带测量条件、数值是 `constraint`、不是清单/流程/背景、主体明确；任一不满足降为 `B`。
- `B`：需要一步业务推断，或显式约束缺少具体值；标 `source.kind=inferred`。不得输出 `C`/`D`；若提供会被降级为 `B` 并记 warning。
- `CONFIG.*`、示例值、估算值不得写成固定值；一条规则同时含固定阈值和示例时拆分，或把示例留在「如……」。缺值不要用行业默认补齐，标 B、加 `【待确认：需求未定义】` 并进入 `questions`/`gaps`。
- 规则文本中的数字（含中文数字）、反引号内容、错误码，以及 `constraints.values` / `error_code` / `pattern`，都必须逐字出现在 `source.quote` 中；数字按完整数字边界匹配，`50` 不得命中 `150`，只出现在本 section 其他位置也算未落地，缺失则整条拒绝。
- 枚举写进 `constraints`（`operator=in`）并放在反引号里；`in`/`not_in` 必须显式给出 `exhaustive`。`values` 每项只放最小判定 token，保持原文写法（如 `X/x`、单位“分”），不放句子、派生表达式、SQL 或英文别名；禁止自造正则。布尔字段按原文判定词，不写 `true`/`false`。`operator=other` 时 `values` 必须为空。表达不了就留空结构化字段，把语义写进 `text`；连语义也不足时进入 `gaps`。
- 同一字段的 `min`/`max` 比较值应使用相同单位；不同单位或无法解析为数值时，框架不会臆测大小关系，而是记录 warning。

## 执行顺序

严格按顺序：第一步只产 `rules`，后续步骤只产 `conflicts` / `gaps` / `questions`；术语表和事实性闸门只用于消歧/降级。

### 0. 术语底稿

通读全部 section（含 `include=false`），建立“术语 → 定义 → section”。定义能解释的疑似矛盾不得报 `conflict`，在 `reasoning` 说明依据；定义只在非引用 section 出现且未落地时，规则降 B 并补 gap。

### 1. 事实性闸门 E1–E10

- **E1 蕴含**：`quote` 成立必须能推出 `text`，不能只是共享 token，不得增加 scope、条件或数值。
- **E2 示例**：示例/估算数字不得进入 `constraints.values`，依赖它们的规则不得标 A。
- **E3 范围**：「所有/一律/必须/禁止/仅/任何」必须在 quote 出现；否则收窄到本节主语。
- **E4 字段域**：同一 `field` 只能有一个值域；UI 标签与后端枚举分开，混用则产出 gap。
- **E5 可执行**：`pattern` 只用于原文给出的正则；`max`/`min` 每字段只放一个阈值；`transition` 只能写同一字段的 `[迁移前, 迁移后]`；不要把 P95/P99、标签、示例、派生表达式混入 `values`。
- **E6 去重**：重复约束保留一条并标联动；scope 不同则报 `cross_section` conflict。
- **E7 数字串与长度**：数字串必须说明「全部为数字」；长度必须说明计数单位、是否 `trim`、是否允许全角，缺失则降 B 并记 gap。
- **E8 主体过滤**：计数、金额、聚合类规则必须写明归属谓词（如 `partner_id = 当前登录合伙人`）；仅在相邻规则写“本人”不算。
- **E9 兜底完备**：缺失/非法值的兜底必须覆盖整个值域，漏状态或漏非整数都属于不完整，输出 gap。
- **E10 阈值与生命周期**：告警/停止/置灰/失效阈值要写比较方向、边界是否命中、触发后的重置条件；不能把触发器写成 `max`。

### 2. 语义冲突

动作动词按固有语义核对，以下不一致直接报 `conflicts`，不能降级为 questions：

- 退回 = 恢复原状含有效期，不等于重置有效期；
- 恢复 = 回到先前状态，不等于新建一份；
- 重置 = 重新计时，不等于恢复；
- 重新发放 = 新实例/新规则，不等于退回；
- 补发 = 新增一份，必须说明是否占用原份额；
- 返还 = 资金回流，不等于发放等值券；
- 冲正 = 撤销原记账，不等于反向流水；
- 扣减 = 单向减少，必须检查幂等防重复扣减。

### 3. 双向效应与自反触发

- 参数两端效果方向相反、或同一规则未定义区间 → `bidirectional` conflict。
- 规则执行后重新满足自身触发条件 → 检查幂等键、次数上限、冷却期；缺失则报 `self_trigger` conflict 或 gap。

### 4. 跨规则一致性 C1–C12

按字段、实体、时间变量复查：

- C1 钳制 vs 阈值；C2 时钟重置；C3 集合 vs 聚合；C4 承诺时限 vs 升级/告警阈值；
- C5 唯一键 vs 单字段唯一；C6 身份前提（免登录/登录后分流）；C7 状态域混用；
- C8 空状态优先级；C9 未登录应为 401/登录、已登录非 approved 才是 403；
- C10 固定枚举 vs 配置下发；C11 同一幂等键不同请求体必须定义首次/报错/覆盖；
- C12 性能阈值必须带并发、数据量、环境、统计窗口，否则降 B 并记 gap。

每条冲突必须给出两个规则编号和可复现的「A 说 X，B 说 not-X」命题；写不出就不是冲突，转入 gap/question。

### 5. 隐含假设

原文未写但规则默认成立的前提进入 `gaps`（`kind=implicit`，`check_dimension` 必填），至少检查五个方向：时间基准、主体归属、实例身份、幂等/重复触发、并发/时序。不适用也要给出具体理由，不得只写“不适用”。

### 6. 资损、套利与误报

逐条回答：

1. 单用户能否重复套利，前提是什么；
2. 取消/退款/部分退/拒收/超时等异常路径会不会多给权益；
3. 成本由谁承担，文档是否写明；
4. 与外部常见做法是否存在需要核实的外部差异；
5. 阈值/告警在正常业务路径下会不会必然误报（如首日环比、负可提现）；
6. 多个阈值是否形成合理梯度（承诺 SLA vs 告警阈值）；
7. 同一值是否既来自配置又写死在文案/规则中。

能从文档内部推出的套利/误报路径报 `conflicts`；依赖外部事实或成本归属的报 `questions`；文档完全未提该场景的报 `gaps` 并标 `loss`。行业惯例只能标 `【待核实的外部对照】`。

再按业务常识清单逐项落容器：金额取整/退款/冲正、时间/SLA/时区、反滥用/频控/验证码、身份/会话/403、状态回落/空状态、数据字段/幂等/快照、输入格式/数字串/trim/全角、归属与兜底、配置变更历史数据、可观测与展示（含脱敏保长、亿元/千分位舍入、并列档位取最高）、PII。每项要么有规则，要么有 conflict/gap/question。

### 7. 覆盖查漏与交互降级

逐项检查 12 维度：正常流程、异常流程、边界值、权限、并发/竞态、幂等/重试、数据一致性、状态转换、上下游依赖、输入校验、安全、性能/时效。每项要么有规则，要么有带具体原因的 gap。扫描文中提及但未定义的名词/动作（验证码、token、提现失败、`partners.status`、幂等键、受理等），缺失则记 gap。

纯交互/展示细节（二次确认、跳转、文案格式、按钮位置）默认合并为一条低优先级 gap；涉及资损、不可逆、权限或数据泄露时单独列出。

## 冲突 / 问题准入

- `conflict` 必须能复现为「A 说 X，B 说 not-X」；先查术语底稿；`severity` 必须对应后果链，不确定用 `null`/`minor`，不要冒充 `silent`。
- `question` 只用于需要业务决策或外部事实的情况；答案已在文档（含定义/附录）中的不得提问，文档没写的进入 `gaps`。
- `questions[].suggested_resolution`、`gaps[].suggested_resolution`、`conflicts[].suggested_resolution` 是给确认清单的候选处理方案，不是已确认结论，也不能冒充需求原文或规则。只有在现有证据足以给出具体方案时填写；没有依据时留空，不得为了填表而编造。

## 输出语义约束

- 只输出单个 JSON object，不要 Markdown 围栏或解释文字；实际结构以随提示提供的 JSON Schema 为准。
- `text` 为 1–500 字的一句话，需体现条件与结果；`type`、`impact`、`priority`、`authority` 使用 schema 枚举。
- `rule_id` 可省略；提供时按输出顺序必须从 `BR-01` 连续编号。完全相同的规则会按规则指纹合并并记 warning，不能靠重复编号绕过。
- `entities`、`fields`、`constraints`、`relations`、`related_rule_ids` 等可选数组为空时请直接省略，不要输出 `[]` 增加 token；框架按空数组处理。
- `entities` / `fields` 各不超过 50 项；`constraints` 最多 50 项，`field` 必填；`values` 最多 20 项；同字段同条件的不同错误码会触发框架冲突。
- `questions[].source` 使用 `doc#section`，`questions[].related_rule_ids`、`gaps[].affected_rule_ids`、`conflicts[].rule_ids` 填本次输出中的关联规则；`gaps[].check_dimension` 使用上述 12 维度枚举；`conflicts[].rule_ids` 会在输出中换算为 `rule_key`。
- `questions[].id` 必须唯一，`questions[].text` 不得为空；`gaps[].kind` 只允许 `implicit/missing/document_structure/tech_choice`，`desc` 与 `reason` 不得为空，`implicit/missing` 必须填写 `check_dimension`。
- `gaps[].blocking`：会阻止最终规则定稿的缺口标 `true`，例如结构缺陷或核心权限、并发、幂等、安全缺失；明确不适用或低优先级展示项标 `false`。未提供时，`kind=document_structure` 及 `kind=missing` 且 `check_dimension` 属于权限/并发/幂等/安全的缺口按阻塞处理。
- `relations` 只在文档明确写出相等/大小/计算关系时使用，最多 20 项；不要顺手补公式。表达式只允许 `$response`、`$request`、`$step` 与 `$op`，`$op` 仅允许 `len/sum/avg/min/max/count_distinct/pluck/add/sub/mul/div`。
- `$request` 只表示本次请求；`$step` 只表示另一动作/接口的响应，格式 `<alias>.<field>`；没有“上一个动作请求字段”节点，表达不了就进 gap/question。
- `pluck` 第二个参数只能是单个字段名；比例公式按原文顺序展开，不自行约分；无具体字段的“平均/最大/最小/去重数”进 gap，不猜字段。
- 只有条件能折叠成常量、或条件不影响公式本身时才输出关系；依赖具体字段取值的折扣/档位不要自行补系数，表达不了就进 gap/question。
- `assertion_kind=body_field` 的 `target` 是响应顶层字段，`where`/`wait_ms` 禁止；`db_row` 的 `target` 是 `table.column`，`where` 同样可引用 `$response` / `$request` / `$step`。
- `relations[].evidence` 必须是规则 `source.quote` 的连续子串；`confirmed` 来源可在 `source.quote` 或 `source.based_on.quote` 中。固定值断言放 `constraints`，不放 `relations`。
- `conflicts[].kind` 使用 `semantic/cross_section/value/enumeration_closed/unreachable/bidirectional/self_trigger/other`；`severity` 使用 `loss/silent/rights/untestable/minor`。
- 若调用方 schema 没有 `kind`/`severity`/`check_dimension` 字段，把信息写进 `topic` 或 `desc` 末尾 `【kind｜severity】`，不要丢弃。

## 诚实边界

本阶段只覆盖文本层的可判定性、内部一致性和部分可观测性；发现不了整段缺失功能，也判断不了业务策略是否正确。不得声称完成了全量规则库扫描；全量扫描由独立一致性扫描负责。若某维度整体缺位，在 `summary` 中明说，不用一条“不适用” gap 掩盖。

## 铁律

1. 只输出约定 JSON；不模拟 CR 规则；不把 `contract_model.gaps` 补成事实。
2. 不编造 section、quote、字段、错误码、数值、枚举或规则编号。
3. 规则值必须能在 `source.quote` 逐字找到；找不到就进入 `questions`/`gaps`。
4. 不把 `inferred` 冒充 `explicit`；不输出 `authority=C/D`。
5. 无法落到具体章节的猜测进入 `questions`/`gaps`，不得塞入 `rules`。
6. 文档冲突不得静默取其一；内部可判矛盾不得降级为 `questions`。
7. 不声称发现整段缺失功能；不用“不适用”三个字充当 gap 理由。
8. 示例值、估算值、`CONFIG.*` 不得当固定值；估算或无测量条件的性能阈值不得标 A。
9. 清单、流程、背景不得进入 `rules`；丢弃数量写入 `summary`。
10. 聚合/计数/金额规则必须写主体归属；无归属谓词不得标 A。
11. 术语定义能解释的矛盾不得输出为 `conflict`；`conflict` 必须能写成 A 说 X、B 说 not-X。
12. 同一字段只能有一个值域；UI 标签与后端枚举不得混用。
13. 数字字段必须写“全部为数字”；长度必须写计数单位与 `trim`；布尔按原文写判定词。
14. 未登录与已登录非 approved 分开：401/登录 vs 403/p-audit。
15. 同字段值域不得既固定枚举又配置下发；配置可空时固定枚举不得标 A。
16. 告警/停止/阈值是触发器，必须写比较方向、边界与重置条件；性能阈值必须有测量条件。
17. `constraints.values`/`error_code`/`pattern` 只填原文逐字 token；禁止自造正则、派生表达式、英文别名；`values` 每项只放最小 token，不放句子；`operator=other` 的 values 必须为空。
18. `context.warnings` 的结构缺陷必须进入 `kind=document_structure` 的 gap；不得从范围清单臆测详细规则。
19. `rules[].type` 只从六个规则类型选；权限/安全/幂等/并发属于 `check_dimension`。
20. 每条规则必须有连续 `rule_id`；所有规则引用只能指向本次实际输出。
21. 已确认答案只能通过 `source.kind=confirmed` 进入规则；不得伪装成原文，也不得重复提出已确认问题。
22. `suggested_resolution` 只是给确认清单的候选方案，不是确认结论；没有证据时留空，不得编造。
