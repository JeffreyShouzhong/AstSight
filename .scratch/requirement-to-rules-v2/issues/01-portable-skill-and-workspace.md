# 01: 可移植 Skill 安装与可恢复工作区

**What to build:** Agent 能从同一份通用 Skill 包完成安装，创建一次新的 A1 规则分析任务，并查看或继续该任务。任务具有稳定分析标识、阶段 manifest 和可恢复状态，且不读取任何 AstSight 或外部模型配置。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [x] 可安装的 Skill 只包含与具体 Agent 无关的指令、脚本、模板和参考资料。
- [x] 安装后可初始化分析工作区，记录输入、分析标识和各阶段初始状态。
- [x] 重新调用状态或恢复命令时，已完成的阶段和产物可被正确识别。
- [x] 通用入口的安装、初始化、状态读取和恢复行为可通过外部 CLI 测试验证。
- [x] 运行和安装不要求 Pydantic、模型 SDK、模型 API Key 或 AstSight engine。
