# 可移植的独立 A1 规则分析 Skill

> 内部评审基线锁定部分由 [ADR-0002](0002-requirement-refiner-baseline-lock.md) 补充；
> 本 ADR 中“Skill 不负责 AstSight 规则库版本化”的边界仍然有效。

我们将把 AstSight A1 的需求规则分析能力提取为独立、可安装到多种 Agent 的通用 Skill。该 Skill 接收需求文档 URL，由调用它的 Agent 大模型执行 A1 主分析和 A1b 全量一致性扫描，并理解文档图片；Skill 自身只负责文档获取与快照、章节切分、图片发现、提示词与 schema 生成、确定性校验、阶段恢复和评审包渲染，不调用或配置额外大模型。

该 Skill 只处理 A1 的业务规则 BR，不生成由 AstSight ContractModel 推导的契约规则 CR，也不负责规则入库、版本化、diff、用例生成或人工批准。输入仅为需求文档时，接口、状态码和错误码等文本仍可抽取为 BR，但必须明确标记为未经接口契约验证。

## Considered Options

- 继续扩展现有 `.claude/skills/requirement-to-rules`：已存在枚举契约漂移、HTML 图片丢失和 A1b 缺失，且 Claude 专属目录不适合作为多 Agent 的单一事实源，因此不采用。
- 直接复用 AstSight engine：可以减少重复校验实现，但违背独立安装和无 AstSight 运行依赖的目标，因此不采用。
- 由 Skill 实现 OCR 或视觉模型：会让 Skill 承担模型能力并提供第二套模型配置，因此不采用；图片理解始终属于宿主 Agent。

## Consequences

- 通用 Skill 的权威源使用与 Agent 无关的 `SKILL.md + scripts + references + templates` 结构，目标目录为 `skills/requirement-refiner/`；Claude 等 Agent 的安装入口只作为适配层。
- Skill 文档只能描述所需能力，例如网页获取、浏览器访问、视觉读取和文件操作，不硬编码某一家 Agent 的工具名称、SDK、模型配置或凭据。
- 宿主 Agent 模型负责语义抽取和图片理解并输出候选；确定性脚本负责 quote grounding、枚举归一化、关系与约束校验、交叉引用和冲突检测；人工可在显式策略下覆盖图片决定。
- 默认输出 `.requirement-rules/a1/<analysis_id>/` 评审包，包含输入快照、哈希、分阶段状态、A1/A1b 产物、图片证据、评审决定、兼容 `RuleDraft` 的主草稿和中文 Markdown 评审文件。
- 中文评审使用双语证据对：机器草稿保留原始 `source.quote`，评审层同时保存并展示 `quote_original` 与 `quote_zh`。
- 图片规则先在旁车中完成自动评审；接受后以“图片 N（视觉转写）”合成来源合并。存在无法自动决定的图片时仍可产出，但评审包状态必须为 `incomplete`。
- 图片采用分级评审：`relevance` 与 `confidence` 由宿主视觉模型给出；高置信、完整、无候选规则的 contextual/decorative 图片自动忽略，完整高置信规则图片自动接受并留痕。
- 默认图片评审改为自动：完整高置信规则图片自动接受并标记 `system:image-auto-review`，高置信非规则图片自动忽略，无法可靠判断的图片自动暂缓并令包为 `incomplete`。人工评审仅在显式选择 manual/rule-bearing-only 策略时启用。
- 宿主 Agent 可以用一份 `CombinedAnalysis` 同时提交 A1 与图片观察；确定性编排层先接收图片，再接收 A1，以保持候选规则、初始 A1b 和审计顺序一致。
