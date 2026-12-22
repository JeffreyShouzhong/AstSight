# 需求规则抽取 · 核心契约

> 每次规则分析必读。完整示例与扩展说明在同目录 `rule-analysis.md`；遇到复杂状态机、资金/权益/结算公式、跨章节约束、大量规则或不确定判定时，按标题或关键词检索并读取相关片段。
> 本阶段只生成需求业务规则、冲突、缺口和待确认问题，不生成接口契约、测试资产或实现推测。全量跨规则扫描由一致性扫描完成，本阶段只做本次输出内部的自洽预检。

## 稳定模式：复核优先

- 开始抽取前先确认当前需求是否已有基线（同需求既有规则编号、问题编号、问题指纹与 `content_sha256`）。同内容哈希下默认进入复核模式，不得重新全量抽取；只基于基线做证据校验、一致性复核和差异说明。
- 仅在没有可复用基线、当前文档 `content_sha256` 与基线不同、或用户明确要求“不使用历史记录/全量重算”时允许全量抽取。已有基线时的全量抽取仍须先对照既有 `BR-*` 与问题指纹，不得当成无历史分析。
- 复核只使用当前文档、当前契约、当前 Skill 约束及显式提供或工作区已有的基线材料；不得把会话中的人工判断或未固化的口头结论作为需求事实。只有用户明确要求“按上一轮复核意见修订”时，才可把这些意见作为修订依据。
- 有基线时，必须在当前输出契约允许的 `summary` 或交付说明中列出：未变 `BR-*`、新增 `BR-*`、删除 `BR-*`、修改 `BR-*`，以及新增、删除、修改的问题指纹。没有证据变化或明确原因，不得新增问题；不得为承载差异而输出 schema 之外字段。
- 本节优先于后文的扩展启发式；它约束分析口径，不替代 JSON Schema 和脚本校验。
- 脚本根据 `source_bundle_sha256` 选择模式；`full_with_baseline` 必须沿用未变规则的 `rule_id`，修改规则保留原 `rule_id` 并填写 `change_reason`，新规则省略 `rule_id`、由脚本分配，删除规则写入 `removed_rules`。
- 基线问题通过 `supersedes_fingerprint` 表示修改；已解决但不再输出的基线问题写入 `resolved_issues`，每一项都必须带 `change_reason`。脚本会拒绝无解释的新增、删除或改号。

## 固定规则粒度（业务意图）

- 一条规则对应一个完整业务意图：同一页面或章节内，围绕同一对象、同一业务动作、同一作用域和同一结果的多个字段、操作、触发条件或判定分支，合并为一条规则；枚举项写入 `text` 和/或 `constraints`。
- 字段删除或展示调整：同一句或同一需求段落中共同执行同一展示动作的字段合并一条；不同页面、动作或作用域分别保留。
- 操作删除或新增：同一页面、状态或列表区域中共同调整的一组操作合并一条；不同状态、页面或权限场景分别保留。
- 表头顺序调整：一张表或一个导入/导出章节的完整字段顺序合并一条，按表中顺序列出全部字段，不按连续字段段拆成多条。
- 校验流程：同一入口、同一查询键和同一判定链（触发 → 查重 → 重叠/状态判断 → 拒绝或放行）合并一条；不同入口或查询键分别保留，可复用规则用 `related_rule_ids` 关联。
- 只有业务动作或结果不同、页面/章节/作用域不同、校验入口或查询键不同、独立权限/数据决策不同，或单条规则无法在 schema 限制内表达时才拆分；不得仅因同一句列出多个字段、操作、状态或分支而拆条。
- 多章节出现同类业务意图时，不同入口或场景分别保留；仅重复说明同一事实时保留完整一条并标联动。
- 合并必须受同一 `source.quote` 支持；跨 section 不得拼接 quote，应拆分并通过 `related_rule_ids` 或 `conflicts` 建立关系。

## 输入与来源

- `context_id` 必须照抄输入；`rules[].type` 只允许 schema 的 7 类：`business_constraint`、`validation`、`calculation`、`state_transition`、`error_handling`、`data_consistency`、`other`。权限、安全、幂等、并发写入 `gaps[].check_dimension` 或 `impact`，不是 `type`。
- `context.documents[]` 中 `include=false` 的内容（版本记录、背景、目录、附录）只能帮助理解或消歧，不得作为规则 `source`；术语表/名词解释必须先读，但引用仍来自 `include=true` 的 section。
- `contract_model.operations[]` 只提供已知接口/字段摘要；`contract_model.gaps` 不得补成事实；不输出代码反推（CR）规则。
- `rule_id` 在初次分析可省略（框架按输出顺序分配 `BR-NN`）；初次分析若提供，须从 `BR-01` 连续、不跳号、不重复。带基线分析必须沿用未变/修改规则的基线 `rule_id`，新规则省略 `rule_id`、由脚本从单调计数器分配，禁止重排或复用已删除编号。`related_rule_ids` / `affected_rule_ids` / `rule_ids` 只能引用本次实际输出的规则，引用不存在编号会被拒绝。
- 单文档时规则 `source.doc` 与 `source.based_on.doc` 均可省略，框架自动补全唯一文档；多文档时必须显式填写。`source.kind=confirmed` 的主来源固定为 `确认记录.json`。
- `source.section` 取输入 section 的 `path` 或 `number`；`source.quote` 必须是该 section 文本中的逐字连续片段（建议 10–120 字），不得拼接、改写或省略。
- `authority` 只能是 `A` 或 `B`；`source.kind` 只能是 `explicit`、`inferred` 或 `confirmed`。

### 已确认决策（`source.kind=confirmed`）

- 只有提示词明确提供已确认答案时才能使用；`source.doc="确认记录.json"`，`source.section` 填问题编号，并用 `source.question_id` 和/或 `source.fingerprint` 指向确认记录。
- `source.quote` 必须是确认答案中的逐字片段；同时依赖需求原文时，在 `source.based_on` 保留原文的 `doc` / `section` / `quote`。
- 规则文本、约束和关系 token 必须落在确认引用或 `based_on` 引用中；不得把确认内容冒充需求原文，不得再次原样输出已确认的问题。

### 输入完整性（先读 `context.warnings`）

- `sections_collapsed:<doc>`：整篇只有一个大 section，禁止用整篇充当 quote；每条 quote 只覆盖规则所需最小片段，并输出 `kind=document_structure` gap。
- `section_path_flat:<doc>`：缺少标题层级，规则与章节映射不可靠；同样输出 `document_structure` gap，不得把流程图/范围清单当详细规则来源。
- `declared_scope_uncovered:<doc>`：声明覆盖但正文没有对应功能小节；每个缺失页面输出 `document_structure` gap（`check_dimension=normal_flow`），不得臆测详细规则。
- `duplicate_section_path:<doc>#<path>`：存在同名章节；同一 path 可凭 quote 精确定位，编号唯一时优先用 `number`，仍应在 `summary` 提醒证据定位存在重复标题。
- `empty_section:<doc>#<path>`：存在只有标题、没有正文的叶级章节；每项必须输出 `kind=document_structure` gap，并在 `desc` 或 `reason` 写明该 `path`/标题。脚本会在缺少对应 gap 时拒绝整份候选，不得静默跳过。

## 分类与规则准入

- 四容器：`rules` 为文档明确成立、框架直接消费；`conflicts` 为文档自相矛盾、当场定性；`gaps` 为文档没写、回写需求；`questions` 为需业务决策或外部事实、由人回答。
- 分类固定：原文明确互斥进入 `conflicts`；需要业务选择或外部事实进入 `questions`；原文未写但影响可判定性进入 `gaps`。内部可判矛盾不得降级为 `questions`，需人回答的不得冒充 `conflicts`。
- 仅写“可能”“建议关注”但无法给出可复现证据链的发现，不得进入正式清单。
- 同一发现只能进入一个容器，按规则、证据与影响归并，不得通过改写文本重复报出。
- 依据跨多个 section 时禁止拼接 quote；拆成多条、通过 `conflicts` 关联，或在文本标 `【联动：<定位>】`。
- 背景、目标、功能/入口清单、流程转录、纯技术选型、模糊体验描述不得进入 `rules`；需要时进入 `gaps` 或 `questions`，并在 `summary` 写明丢弃数量。

## 数值与证据强度

- 数字来源：`constraint` 可作判定；`example`（如/例如/示例/参考）只说明格式，不得当固定值；`estimate`（估算/约/左右）不得标 A；`default` 可作规则但须说明是否可修改。无法判断时按 `example` 并记 gap。
- A 级：文档明示且含具体数字、枚举、状态码、错误码或字段定义，具体值逐字出现在 `quote`；还须性能/容量带测量条件、数值为 `constraint`、非清单/流程/背景、主体明确；任一不满足降为 B。
- B 级：需要一步业务推断，或显式约束缺具体值；标 `source.kind=inferred`。不得输出 C/D；若提供会被降为 B 并记 warning。
- `CONFIG.*`、示例值、估算值不得写成固定值；同条规则同时含固定阈值与示例时拆分；缺值不得用行业默认补齐，标 B、加 `【待确认：需求未定义】` 并进入 `questions`/`gaps`。
- 规则文本中的数字（含中文数字）、反引号内容、错误码，以及 `constraints.values` / `error_code` / `pattern` 的所有 token 必须逐字出现在 `source.quote`；数字按完整边界匹配（`50` 不得命中 `150`），只出现在同 section 其他位置也算未落地，缺失整条拒绝。
- 枚举写入 `constraints`（`operator=in`）并放反引号内；`in`/`not_in` 必须显式给出 `exhaustive`。`values` 每项只放最小判定 token，保持原文写法与单位，不放句子、派生表达式、SQL 或英文别名；禁止自造正则；布尔字段按原文判定词，不写 `true`/`false`；`operator=other` 时 `values` 必须为空。无法结构化就留空并把语义写入 `text`，连语义也不足则进入 `gaps`。
- 同一字段的 `min`/`max` 应使用相同单位；不同单位或无法解析为数值时，框架不猜大小，而是记录 warning。

## 执行顺序

严格按顺序：先只产 `rules`，再产 `conflicts` / `gaps` / `questions`；术语和事实性闸门只用于消歧或降级。

### 0. 术语底稿

通读全部 section（含 `include=false`），建立“术语 → 定义 → section”。定义能解释的疑似矛盾不得报 `conflict`，在 `reasoning` 说明依据；定义只在非引用 section 出现且未落地时，规则降 B 并补 gap。

### 1. 事实性闸门 E1–E10

- **E1 蕴含**：`quote` 成立必须能推出 `text`，不能只共享 token，不得增加 scope、条件或数值。
- **E2 示例**：示例/估算数字不得进入 `constraints.values`，依赖它们的规则不得标 A。
- **E3 范围**：「所有/一律/必须/禁止/仅/任何」必须在 quote 出现；否则收窄到本节主语。
- **E4 字段域**：同一 `field` 只能有一个值域；UI 标签与后端枚举分开，混用则产出 gap。
- **E5 可执行**：`pattern` 只用于原文给出的正则；`max`/`min` 每字段只放一个阈值；`transition` 只能写同一字段的 `[迁移前, 迁移后]`；不要把 P95/P99、标签、示例、派生表达式混入 `values`。
- **E6 去重**：业务意图、条件、作用域与证据完全相同的规则保留一条并标联动；不同入口/章节按“固定规则粒度（业务意图）”保留；scope 不同则报 `cross_section` conflict。
- **E7 数字串与长度**：数字串必须说明「全部为数字」；长度必须说明计数单位、是否 `trim`、是否允许全角，缺失则降 B 并记 gap。
- **E8 主体过滤**：计数、金额、聚合类规则必须写明归属谓词（如 `partner_id = 当前登录合伙人`）；仅在相邻规则写“本人”不算。
- **E9 兜底完备**：缺失/非法值的兜底必须覆盖整个值域，漏状态或漏非整数都属于不完整，输出 gap。
- **E10 阈值与生命周期**：告警/停止/置灰/失效阈值要写比较方向、边界是否命中、触发后的重置条件；不能把触发器写成 `max`。

### 2. 语义冲突

动作动词按固有语义直接报 `conflicts`，不得降级：退回=恢复原状并含有效期，不等于重置有效期；恢复=回到先前状态，不等于新建；重置=重新计时，不等于恢复；重新发放=新实例/新规则，不等于退回；补发=新增一份，必须说明是否占用原份额；返还=资金回流，不等于发放等值券；冲正=撤销原记账，不等于反向流水；扣减=单向减少，必须检查幂等防重复扣减。

### 3. 双向效应与自反触发

- 参数两端效果方向相反或同一规则未定义区间 → `bidirectional` conflict。
- 规则执行后重新满足自身触发条件 → 检查幂等键、次数上限、冷却期；缺失则报 `self_trigger` conflict 或 gap。

### 4. 跨规则一致性 C1–C12

按字段、实体、时间变量复查：C1 钳制 vs 阈值；C2 时钟重置；C3 集合 vs 聚合；C4 承诺时限 vs 升级/告警阈值；C5 唯一键 vs 单字段唯一；C6 身份前提（免登录/登录后分流）；C7 状态域混用；C8 空状态优先级；C9 未登录应为 401/登录、已登录非 approved 才 403；C10 固定枚举 vs 配置下发；C11 同一幂等键不同请求体必须定义首次/报错/覆盖；C12 性能阈值必须带并发、数据量、环境、统计窗口，否则降 B 并记 gap。

每条冲突必须给出两个规则编号和可复现的「A 说 X，B 说 not-X」命题；写不出就不是冲突，转入 gap/question。

### 5. 隐含假设

原文未写但规则默认成立的前提进入 `gaps`（`kind=implicit`，`check_dimension` 必填），至少检查：时间基准、主体归属、实例身份、幂等/重复触发、并发/时序。不适用也要给出具体理由，不得只写“不适用”。

### 6. 资损、套利与误报

逐项检查：①单用户能否重复套利及其前提；②取消/退款/部分退/拒收/超时等异常路径是否多给权益；③成本由谁承担、文档是否写明；④与外部常见做法是否存在需核实差异；⑤阈值/告警在正常路径下是否必然误报（如首日环比、负可提现）；⑥多个阈值是否形成合理梯度（承诺 SLA vs 告警阈值）；⑦同一值是否既来自配置又写死在文案/规则中。

能从文档内部推出的套利/误报路径报 `conflicts`；依赖外部事实或成本归属的报 `questions`；文档完全未提该场景的报 `gaps` 并标 `loss`。行业惯例只能标 `【待核实的外部对照】`。

再按业务常识逐项落容器：金额取整/退款/冲正，时间/SLA/时区，反滥用/频控/验证码，身份/会话/403，状态回落/空状态，数据字段/幂等/快照，输入格式/数字串/trim/全角，归属与兜底，配置变更历史数据，可观测与展示（脱敏保长、亿元/千分位舍入、并列档位取最高），PII。每项要么有规则，要么有 conflict/gap/question。

### 7. 覆盖查漏与交互降级

逐项检查 12 维度：正常流程、异常流程、边界值、权限、并发/竞态、幂等/重试、数据一致性、状态转换、上下游依赖、输入校验、安全、性能/时效。每项要么有规则，要么有带具体原因的 gap。扫描文中提及但未定义的名词/动作（验证码、token、提现失败、`partners.status`、幂等键、受理等），缺失则记 gap。

纯交互/展示细节（二次确认、跳转、文案格式、按钮位置）默认合并为一条低优先级 gap；涉及资损、不可逆、权限或数据泄露时单独列出。

## 冲突与问题准入

- `conflict` 必须能复现为「A 说 X，B 说 not-X」；先查术语底稿；`severity` 必须对应后果链，不确定用 `null`/`minor`，不要冒充 `silent`。
- `question` 只用于需要业务决策或外部事实的情况；答案已在文档（含定义/附录）中不得提问，文档没写的进入 `gaps`。
- `questions[].suggested_resolution`、`gaps[].suggested_resolution`、`conflicts[].suggested_resolution` 每条必填，写一条具体、可执行的中文建议（如采用哪一口径、保留哪条规则、补充哪项约束），用于预填 `待确认问题清单.xlsx`。它只是推荐方案，不是已确认结论，也不得冒充需求原文或规则；证据不足时给最小风险建议并注明“需业务确认”，不得留空或只写“请确认”。

## 阻塞判定

- `blocking=true` 仅用于以下情形：核心业务口径不一致；状态流转、删除、权限、并发或幂等缺失；字段映射缺失导致校验无法执行；原文疑问句未给出结论且影响本需求实现。
- `questions[].blocking` 可省略，省略时默认 `true` 以兼容既有行为。只有当问题不影响本需求的规则判定或实现、可以暂缓确认时，才显式标 `false`，并在 `reason` / `impact` 说明其非阻塞影响。
- `questions[].blocking=false` 不阻止最终规则生成；未确认或暂缓的 `blocking=true` 问题仍阻止定稿。
- 性能、日志、导入/导出兼容、历史数据处理、字段格式默认标 `blocking=false`，建议口径为“确认沿用/可暂缓”；除非原文明确要求本次改造，且缺失该约束会导致核心规则无法判定，否则不得升级为阻塞。
- `gaps[].blocking` 必须显式填写，不得依赖省略时的默认值；“可能”“建议关注”或预防性检查项不得设为阻塞。

## 输出语义约束

- 只输出单个 JSON object，不要 Markdown 围栏或解释文字；实际结构以随提示提供的 JSON Schema 为准。`text` 为 1–500 字的一句话，需体现条件与结果；`type`、`impact`、`priority`、`authority` 使用 schema 枚举。
- `rule_id` 在初次分析可省略；若提供，按输出顺序从 `BR-01` 连续编号。带基线分析遵循“稳定模式”的编号规则，不得按 `BR-01` 重排，也不得让模型自行选择新编号。完全相同的规则会按规则指纹合并并记 warning，不能靠重复编号绕过。
- `entities`、`fields`、`constraints`、`relations`、`related_rule_ids` 等可选数组为空时直接省略，不输出 `[]`；框架按空数组处理。`entities` / `fields` 各不超过 50 项；`constraints` 最多 50 项且 `field` 必填；`values` 最多 20 项；同字段同条件的不同错误码会触发框架冲突。
- `questions[].source` 使用 `doc#section`；`questions[].related_rule_ids`、`gaps[].affected_rule_ids`、`conflicts[].rule_ids` 填本次输出中的关联规则；`gaps[].check_dimension` 使用上述 12 维度枚举；`conflicts[].rule_ids` 会在输出中换算为 `rule_key`。
- `questions[].id` 必须唯一，`questions[].text` 不得为空；`questions[].blocking` 可省略并默认 `true`，显式值必须是布尔值；`gaps[].kind` 只允许 `implicit/missing/document_structure/tech_choice`，`desc` 与 `reason` 不得为空，`implicit/missing` 必须填写 `check_dimension`。
- `gaps[].blocking`：必须按“阻塞判定”显式填写；只有会阻止核心规则判定或实现的缺口标 `true`，其余标 `false` 并写明“确认沿用/可暂缓”或具体非阻塞原因，不得依赖省略时的默认值。
- 基线模式下可选变化字段：规则使用 `change_reason` / `supersedes_rule_id`，问题使用 `change_reason` / `supersedes_fingerprint`；顶层使用 `removed_rules` / `resolved_issues`。这些字段用于脚本硬校验和版本差异，不替代证据字段。
- `relations` 只在文档明确写出相等/大小/计算关系时使用，最多 20 项；不要顺手补公式。表达式只允许 `$response`、`$request`、`$step` 与 `$op`，`$op` 仅允许 `len/sum/avg/min/max/count_distinct/pluck/add/sub/mul/div`。
- `$request` 只表示本次请求；`$step` 只表示另一动作/接口的响应，格式 `<alias>.<field>`；没有“上一个动作请求字段”节点，表达不了就进 gap/question。
- `pluck` 第二个参数只能是单个字段名；比例公式按原文顺序展开，不自行约分；无具体字段的“平均/最大/最小/去重数”进 gap，不猜字段。
- 只有条件能折叠成常量、或条件不影响公式本身时才输出关系；依赖具体字段取值的折扣/档位不要自行补系数，表达不了就进 gap/question。
- `assertion_kind=body_field` 的 `target` 是响应顶层字段，`where`/`wait_ms` 禁止；`db_row` 的 `target` 是 `table.column`，`where` 同样可引用 `$response` / `$request` / `$step`。
- `relations[].evidence` 必须是规则 `source.quote` 的连续子串；`confirmed` 来源可在 `source.quote` 或 `source.based_on.quote` 中。固定值断言放 `constraints`，不放 `relations`。
- `conflicts[].kind` 使用 `semantic/cross_section/value/enumeration_closed/unreachable/bidirectional/self_trigger/other`；`severity` 使用 `loss/silent/rights/untestable/minor`。若调用方 schema 没有 `kind`/`severity`/`check_dimension` 字段，把信息写进 `topic` 或 `desc` 末尾 `【kind｜severity】`，不要丢弃。

## 诚实边界

本阶段只覆盖文本层的可判定性、内部一致性和部分可观测性；发现不了整段缺失功能，也判断不了业务策略是否正确。不得声称完成全量规则库扫描；全量扫描由独立一致性扫描负责。若某维度整体缺位，在 `summary` 中明说，不用一条“不适用” gap 掩盖。上述枚举、数量上限、逐字回溯、禁止降级、阻塞规则与 `confirmed` 来源均为硬校验，任何情况下不得绕过。
