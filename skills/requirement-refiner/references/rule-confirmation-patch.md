# 已确认决策增量更新

## 目标

把业务确认结果增量落到现有规则上，避免重新分析全部规则。未修改规则由框架从
`confirmation-base.json` 复用；你只需输出受影响规则和必要的问题变更。

## 输入

- `confirmation-base.json`：当前有效规则分析（可能已含此前确认和图片派生规则），规则带稳定 `rule_id`；
- `confirmation-context.json`：需求原文和已采纳图片的视觉转写章节；图片已经评审完成，不需要也不应重新查看原图；
- `待确认问题清单.json`：本次待确认问题及其关联规则、来源和指纹；
- `确认记录.json`：经 `confirm` 从 `待确认问题清单.xlsx` 或 JSON 固化的决定；只使用 `confirmation_status="confirmed"` 的条目，其中保留确认方案、确认人、确认时间、问题指纹，以及源文件文件名和 SHA-256；
- 输出 schema：`rule-analysis-patch.schema.json`。

## 输出

只输出一个 `RuleAnalysisPatch` JSON object：

```json
{
  "schema_version": 1,
  "context_id": "<照抄基线>",
  "summary": "可选；说明本次确认对规则的影响",
  "rule_updates": [
    {
      "rule_id": "BR-02",
      "text": "按已确认口径更新后的完整规则文本",
      "source": {
        "kind": "confirmed",
        "doc": "确认记录.json",
        "section": "Q-01",
        "question_id": "Q-01",
        "fingerprint": "IQ-...",
        "quote": "<确认答案中的逐字片段>",
        "based_on": {
          "doc": "requirements.md",
          "section": "3.2 金额",
          "quote": "<原需求逐字片段>"
        }
      },
      "authority": "A"
    }
  ],
  "rule_removals": ["BR-03"],
  "questions": [],
  "gaps": [],
  "conflicts": []
}
```

`rule_updates` 和 `rule_removals` 必须存在，可以是空数组。
提交前先运行 `rules_skill.py validate --workspace <workspace> --input <patch.json> --kind rule_patch`，避免补丁校验失败后整份重提。

## 规则

1. `rule_updates` 只放新增或需要修改的完整规则对象；未修改规则不要重复输出。
2. 修改已有规则时保留原 `rule_id`；删除规则写进 `rule_removals`。
3. 至少检查本次所有已确认问题的 `related_rule_ids`，以及和这些规则共享字段、实体、条件或结论的规则。若确认会导致其他规则失效或矛盾，也要更新或删除。
4. 只有 `确认状态=已确认`（`confirmation_status="confirmed"`）且填写了 `确认方案` 的记录才是确认答案；`未确认`、`暂缓`、`需修改需求` 都不是确认结论。确认答案只能通过 `source.kind=confirmed` 进入规则，规则仍必须满足核心契约的全部来源、token 和字段约束。不要把确认内容伪装成原文。
5. `questions`、`gaps`、`conflicts` 是确认处理后的未决列表；省略字段表示沿用基线，框架会自动移除已确认主题。已解决的问题不要继续输出。
6. 删除规则前先更新仍引用它的 `questions` / `gaps` / `conflicts`，避免悬空 `related_rule_ids`、`affected_rule_ids` 或 `rule_ids`。
7. 基线中带 `image_id` 的图片派生规则由图片评审维护：不要通过补丁修改或删除。若确认结果确实需要改变它们，改用完整分析兜底 Prompt，并提交完整规则分析。
8. 补丁应用后框架仍会做完整规则校验和一次全量一致性扫描；不要因为“只改少量规则”而省略跨规则影响判断。
