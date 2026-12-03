# 02: 文本/Markdown URL 到最小 A1 评审包

**What to build:** 用户提供一个静态 Markdown 或纯文本需求 URL 后，Agent 能完成从输入快照到 A1 候选接收、基础校验和评审包输出的完整链路，并得到机器可读草稿与中文评审文件。

**Blocked by:** 01 - 可移植 Skill 安装与可恢复工作区

**Status:** ready-for-agent

- [x] URL 内容被保存为原始快照和规范化文本，并记录最终 URL、获取时间与内容哈希。
- [x] 文档被切分为稳定章节，生成 A1 上下文、提示词和输出 schema。
- [x] 宿主 Agent 提交的 A1 JSON 可通过固定夹具注入并合并到任务。
- [x] 基础校验至少拒绝非法 JSON、未知章节、缺失 quote 和不匹配的 quote。
- [x] 有效文本任务可生成兼容规则草稿、中文 Markdown 评审文件和诊断信息。
- [x] 包整体状态为 complete，或在不满足完整性条件时明确为 incomplete。
