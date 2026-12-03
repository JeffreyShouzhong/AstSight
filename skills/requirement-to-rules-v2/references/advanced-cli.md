# Advanced CLI Reference

这些命令保留用于调试、显式重建和旧集成兼容。日常使用应优先采用
`start`、`status`、`submit`、`review`、`finish`。

- `init`：初始化分析工作区和阶段 manifest。
- `resume`：恢复已有分析工作区并返回下一阶段。
- `collect`：获取静态文本/Markdown URL 或本地文档，保存快照和 A1 上下文。
- `plan-a1-chunks`：为长文档生成不截断的 A1 分块及提示词。
- `merge-a1-chunks`：合并分块结果、去重并重新分配全局规则编号。
- `ingest-images`：接收宿主 Agent 产生的结构化图片观察。
- `review-images`：`review` 的完整兼容名称。
- `ingest-a1`：接收宿主 Agent 产出的 A1 JSON。
- `prepare-a1b`：显式生成 A1b 一致性扫描输入。
- `ingest-a1b`：接收宿主 Agent 的 A1b 扫描结果。
- `finalize`：`finish` 的完整兼容名称。
