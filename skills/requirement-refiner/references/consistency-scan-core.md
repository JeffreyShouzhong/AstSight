# 规则一致性扫描 · 核心契约

> 每轮一致性扫描必读。完整示例与扩展说明见同目录 `consistency-scan.md`；遇到复杂连锁冲突、不可达分支或难判断的关系时，先读取完整参考。
> 输入只有规则列表和已有问题，不含需求原文。不要寻找原文为规则辩护；你的职责是判断规则之间能否同时成立。全量规则都要纳入分组，不能只扫“看起来相关”的一部分。

## 稳定复核约束

- 输入携带既有 `conflicts/questions/gaps` 时，默认做增量复核。先按主题、相关规则、证据与原因判断已有条目；没有新的规则证据时，保持原归属和原结论，不得改写措辞后重复输出。
- 只有能从当前输入规则复现、且已有清单未覆盖的确定冲突，或缺失的外部事实/业务决策会阻塞某组判定时，才新增对应问题。写不出复现路径、只能写“可能/建议关注”的条目不得进入正式清单。
- 不扩大范围：只比较当前输入规则及其六组分维度，不新增规则、不寻找规则之外的原文、不用业务惯例补事实，也不评价业务合理性。
- 若本轮没有实质新增或变化，保持既有 `clean` 结论或原有条目，不为体现扫描强度而制造问题。
- 本节与 `consistency-scan.md` 中的启发式表述冲突时，以本节为准；它约束分析口径，不替代 JSON Schema 和脚本校验。

## 输入

- `context_id` 照抄输出；
- `rules[]`：每条含 `rule_id`、`text`、`type`、`entities`、`fields`、`constraints`、`relations`、`source_section`；
- 可带 `conflicts[]` / `questions[]` / `gaps[]`：已有主题不要重复输出，只在 `summary` 说明：
- 基线增量输入可带 `mode=incremental`、`changed_rule_ids`、`removed_rule_ids`、`baseline_issues` 和 `resolved_issue_fingerprints`；这些字段是脚本生成的复核边界，不得自行扩大。
- 即使看到原文也必须忽略；不要新增规则，只做规则之间的比对。

## 第一步：分组

必须按六个维度分别分组；同一组至少 2 条规则，孤立规则不参与扫描但要计数：

1. **同一字段/表**：字段名或表名相同；
2. **同一实体**：订单、提现、审核记录等业务对象相同；
3. **同一动作**：提交、驳回、取消、告警、展示等操作相同；
4. **同一指标**：签单数、成交额、收益、可提现、待办数量等；
5. **前提-结论链**：一条规则的结论构成另一条规则的前提（如 approved → 准入 → 403）；
6. **口径链**：同一业务量在“计算 → 结算 → 展示”全链路中的规则。

前提链和口径链必须按业务流转手工串联，不能只靠字段词面匹配；它们能发现字段名不同但结论互相矛盾的问题。

`groups[].dimension` 分别使用 `field`、`entity`、`action`、`metric`、`premise_chain`、`caliber_chain`。

数量要求：规则数达到 8 条时，至少 `max(8, ceil(规则数 ÷ 10))` 组；每组至少 2 条不同规则。六个维度应各有组；某维度为空必须在 `summary` 明确说明。规则数不足 8 条时，可不凑组，但六个维度都要在 `summary` 说明；不进入任何组的规则必须在 `summary` 逐条列出 `BR-xx` 编号。

## 第二步：逐组检查四类关系

每组都要检查四类，不能只查第一类：

- **A. 互斥（`semantic`/`value`）**：同一具体场景下两条规则同时触发，却要求不同系统行为。
- **B. 冗余/算法冲突（`value`）**：同一输入按两条规则得到不同结果；或一条规则已被另一条蕴含却重复定义。
- **C. 空档（`enumeration_closed`）**：规则组合后仍有取值未被前置条件覆盖；状态兜底漏项、白名单漏状态、分支互斥导致场景不可达。
- **D. 失配（`value`/`bidirectional`）**：数值梯度不合理、同一事实有两个来源、阈值方向与量级相反、作用范围比主语更宽（如“所有接口”却包含免登录接口）。

判据：两个数字各自有出处但放在一起说不通，或同一输入得到不同结果；不能用“可能”代替可复现的矛盾。

两个重要例外：

- 不同字段名不等于同一口径。只有规则自己表明在讲同一个量（同字段名、明确等价或同一数值的不同定义）时，才可报失配；否则记入组备注，不生成 question/conflict。
- 规则如果已经自己完整枚举/给出取值，“沿用/参照原有列表”只是背景说明，不得因参照对象可能变更而报失配或提问；只有规则本身缺少取值、必须依赖参照对象时才可提问。

## 第三步：判断归属

| 类型 | 条件 | 落到 |
|---|---|---|
| 确定冲突 | 两条规则的文本足以证明不能同时成立 | `conflicts` |
| 需业务裁决 | 冲突成立，但选哪条取决于业务 | `conflicts` + `questions` |
| 确定外部事实缺口 | 规则已依赖外部事实，但缺少该事实会阻塞判定，且能定位受影响规则 | `questions`，不得写入 `conflicts` |
| 证据不足 | 仅能写“可能/建议关注”，无法从输入规则复现或定位受影响规则 | 不进入正式清单，只在组 `note` 或 `summary` 说明 |

`conflicts` 每条必须能用输入规则复现；写不出复现路径时，只有当缺失的业务决策或外部事实明确且会影响相关规则判定，才进入 `questions`；否则不得进入正式清单，不要写“可能有问题”。

## 输出契约

只输出单个 JSON object，不要 Markdown 围栏或解释文字：

- `schema_version=1`
- `context_id` 照抄输入
- `summary`：扫描规则数、组数、冲突数、问题数，并说明未覆盖的维度或孤立规则
- `groups[]`：`key`、`dimension`（`field/entity/action/metric/premise_chain/caliber_chain`）、`rule_ids`、`relations_checked`、`conclusion`（`conflict/question/clean`）、`note`，`key` 与 `note` 为字符串
- `conflicts[]`：`topic`、`kind`、`severity`、`rule_ids`、`reason`、`suggested_resolution`（必填）
- `questions[]`：`id`、`text`、`reason`、`impact`、`related_rule_ids`、`suggested_resolution`（必填）；可选 `blocking` 布尔值，省略默认 `true`，仅不影响本组判定且可暂缓时才显式填 `false`

字段约束：

- `groups[].relations_checked` 必须是字符串数组，且同时包含 `["mutual_exclusion","redundancy","gap","mismatch"]` 四个值；
- `conflicts[].kind`：`semantic` / `cross_section` / `value` / `enumeration_closed` / `unreachable` / `bidirectional` / `self_trigger` / `other`；
- `conflicts[].severity`：`loss` / `silent` / `rights` / `untestable` / `minor`；
- `conflicts[].rule_ids` 必须对应输入规则，至少两条（`unreachable` 可一条）；
- `questions[].related_rule_ids` 填被阻塞的规则；
- 每条 `conflicts/questions` 都必须给出具体、可执行的中文 `suggested_resolution`，供 `待确认问题清单.xlsx` 预填；它是推荐方案而非确认结论，不得冒充原文；证据不足时给最小风险建议并注明“需业务确认”，不得留空或只写“请确认”；
- `groups` 必须覆盖所有规则；每条规则至少出现在一组，或在 `summary` 解释为什么孤立；
- 已有 `conflicts/questions/gaps` 的主题不得重复输出。

## 铁律

1. 每组必须检查四类关系，不能因为“看起来不相关”跳过。
2. `conflicts` 必须能用输入规则原文复现，不能靠猜测；不写“可能/疑似”进冲突。
3. 不引用原文，不新增规则，不评价业务合理性，只判断规则之间是否自洽。
4. 稳定与证据优先：只报能从输入规则复现的确定互斥/空档；“可能/建议关注”或因担心漏报而推测的条目不得进入正式清单，也不得扩大到输入规则之外。
5. 不把不同字段名默认为同一口径；没有文字证据就不构成失配。
6. 自身已完整定义的规则不因“沿用/参照”措辞被质疑。
7. 必须覆盖所有规则；某维度无组或规则孤立，必须在 `summary` 说明。
8. 不重复已有条目；独立规则要计数，不能直接忽略。
