# Requirement to Rules v2

可移植的 AstSight A1 需求规则分析 Skill。语义分析和图片理解由安装它的 Agent 模型完成；Skill 只提供确定性编排、快照、校验和评审产物。

## 安装

```bash
python skills/requirement-to-rules-v2/scripts/a1_skill.py install \
  --agent generic \
  --target <AGENT_SKILLS_DIR>
```

`--agent` 支持 `generic`、`claude` 和 `codex`。适配器只记录安装目标，所有安装共享同一份实现。

## 使用流程

1. `init` 初始化任务。
2. `collect` 获取 URL 或本地文档并保存快照。
3. 宿主 Agent 阅读 `prompt/a1.md`，写入 A1 JSON，再执行 `ingest-a1`。
4. 有图片时，宿主 Agent 阅读图片并输出 `image-observations.json`，执行 `ingest-images`。
5. `prepare-a1b` 生成初始无原文一致性输入，宿主 Agent 扫描后执行 `ingest-a1b`。
6. 评审人填写图片决定，再执行 `review-images`。
7. `prepare-a1b --final` 生成最终一致性输入，宿主 Agent 扫描后执行 `ingest-a1b --final`。
8. `finalize` 输出规则草稿和中文评审文件。
9. 长文档先执行 `plan-a1-chunks`，宿主 Agent 按 `chunk_id` 分块分析后使用 `merge-a1-chunks`。

所有命令输出 JSON，便于任意 Agent 解析。任务默认可从 manifest 恢复。
`collect` 默认复用已完成快照；源文件变化或需要重新下载时使用 `--force`。
