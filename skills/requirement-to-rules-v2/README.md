# Requirement to Rules v2

可移植的需求规则分析 Skill。语义分析和图片理解由安装它的 Agent 模型完成；Skill 只提供确定性编排、快照、校验和评审产物。

## 安装

```bash
python skills/requirement-to-rules-v2/scripts/a1_skill.py install \
  --agent generic \
  --target <AGENT_SKILLS_DIR>
```

`--agent` 支持 `generic`、`claude` 和 `codex`。适配器只记录安装目标，所有安装共享同一份实现。

## 使用流程

推荐使用高层命令：

1. `start` 一次完成初始化和文档采集。
2. `status` 查看下一阶段和 Prompt。
3. `submit` 提交 A1、图片观察、A1b 或分块结果，默认自动识别类型。
4. `review` 完成图片批量或逐图评审。
5. `finish` 生成最终评审包。

```bash
python scripts/a1_skill.py start --project <project> --input <url-or-path>
python scripts/a1_skill.py submit --workspace <workspace> --input combined.json
python scripts/a1_skill.py review \
  --workspace <workspace> --reviewer <name> --decision accept \
  --policy rule-bearing-only
python scripts/a1_skill.py finish --workspace <workspace>
```

推荐让宿主 Agent 同时读取正文与图片，一次输出：

```json
{
  "schema_version": 1,
  "context_id": "<context_id>",
  "a1": { "rules": [] },
  "image_observations": { "images": [] }
}
```

`submit` 会先处理 `image_observations`，再处理 `a1`。

标准阶段如下，高层命令会自动组合对应低层操作：

1. `start` 初始化任务并获取 URL 或本地文档快照。
2. 宿主 Agent 阅读 `prompt/a1.md`，写入 A1 JSON，再执行 `submit`。
3. 有图片时，宿主 Agent 阅读图片并输出 `image-observations.json`，执行 `submit`。
4. 图片阶段完成后会自动生成初始 `a1b.input.json`；宿主 Agent 扫描后执行 `submit`。
5. 评审人可一次批量评审全部图片，不再需要手写 JSON：

   ```bash
   python scripts/a1_skill.py review \
     --workspace <workspace> --reviewer <name> --decision accept
   ```

   `--decision` 支持 `accept`、`reject`、`defer`；仍可用 `--input` 提交逐图决定。
   对大量无关图片，可增加 `--policy rule-bearing-only`：仅审核可能包含业务规则的图片，
   高置信、完整、无候选规则的 `contextual`/`decorative` 图片由系统记录为自动忽略。
6. `review` 成功后会自动生成 `a1b.final.input.json`；宿主 Agent 扫描后执行
   `submit --kind a1b --final`。
7. `finish` 输出规则草稿和中文评审文件。

超长文档的分块规划属于高级入口，详见
`references/advanced-cli.md`；多个块结果通过
`submit --kind chunks --input <chunk-1> --input <chunk-2>` 合并。

所有命令输出 JSON，便于任意 Agent 解析。任务默认可从 manifest 恢复。
`collect` 默认复用已完成快照；源文件变化或需要重新下载时使用 `--force`。
自动准备失败或需要显式重建时，可使用高级入口中的 `prepare-a1b`。

图片观察必须给出 `relevance`（`rule_bearing`、`contextual`、`decorative`）和
`confidence`（0–1）。自动忽略不会自动接受规则；任何包含候选规则的图片仍需人工决定。
