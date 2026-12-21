# Advanced CLI Reference

这些命令保留用于调试、显式重建和旧集成兼容。日常使用应优先采用
`start`、`status`、`submit`、`validate`、`review`、`confirm`、`finish`。

- `init`：初始化分析工作区和阶段 manifest。
- `resume`：恢复已有分析工作区并返回下一阶段。
- `collect`：获取静态文本/Markdown URL 或本地文档，保存快照和规则抽取 上下文。
- `plan-rule-chunks`：为长文档生成不截断的规则抽取 分块及提示词。
- `merge-rule-chunks`：合并分块结果、去重并重新分配全局规则编号。
- `ingest-images`：接收宿主 Agent 产生的结构化图片观察。
- `review-images`：`review` 的完整兼容名称。
- `validate`：只校验候选的 rule-analysis、rule_patch、combined、images 或 consistency JSON，不写工作区、不改 manifest；通过后再用 `submit`。基线问题的完整新增/删除/修改差异在一致性 `submit` 阶段校验，无状态 `validate` 不替代该门禁。
- `confirm`：读取 JSON、CSV 或逐条填写后的 `待确认问题清单.xlsx`，校验 XLSX 固定模板表头以及 `确认状态`、`确认方案`、确认人和修订说明，固化 `确认记录.json`（含源文件 SHA-256）。只有 `已确认` 且没有 `需修改需求` 时才生成增量规则补丁 Prompt；`暂缓`/`未确认` 保持未决。
- `ingest-rules`：接收宿主 Agent 产出的规则抽取 JSON。
- `submit`（自动识别 `rule_patch`）：接收 `RuleAnalysisPatch`，复用未修改规则和已有图片评审，只合并受影响规则。
- `prepare-consistency`：为当前有效规则集合（含已采纳图片规则和确认结果）显式生成唯一一次一致性扫描输入。
- `ingest-consistency`：接收该次一致性扫描结果。
- `finalize`：`finish` 的完整兼容名称。
