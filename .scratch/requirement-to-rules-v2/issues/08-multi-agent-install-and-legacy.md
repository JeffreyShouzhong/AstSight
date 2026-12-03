# 08: 多 Agent 安装适配与旧 Skill 弃用

**What to build:** 同一份权威 Skill 可安装到通用 Agent 目标以及 Claude、Codex 等已知适配目录，安装后功能一致且没有多套实现。旧 `requirement-to-rules` 入口仍保留，但明确标记弃用并指引到新 Skill。

**Blocked by:** 01 - 可移植 Skill 安装与可恢复工作区; 07 - 长文档分块、跨块收口与中断恢复

**Status:** ready-for-agent

- [x] 通用安装目标可以复制或链接完整 Skill，并通过统一命令入口运行。
- [x] 至少一个具体 Agent 适配目标完成安装和发现验证。
- [x] 所有安装目标共享同一权威实现，不在各目录维护功能分叉。
- [x] Skill 指令不硬编码特定 Agent 的工具名、SDK、凭据或模型配置。
- [x] 旧 Skill 保留可追溯内容，但描述和入口明确标记弃用并指向新 Skill。
- [x] 安装测试验证新目标可发现 Skill，旧入口不会继续争抢相同触发词。
