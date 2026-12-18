# 导入 CSV 输出

业务用例的可导入 CSV 按测试用例导入模板生成，固定列及顺序见
[`templates/test-cases.csv`](../templates/test-cases.csv)：

```text
标题,目录,负责人,前置条件,步骤描述,预期结果,关联工作项,优先级,类型,标签,调用入口,自动化类名,自动化方法名
```

## 输出文件

- `test-cases.draft.csv`：审核前导出，包含当前草案中的全部用例。
- `test-cases.csv`：人工审核回填后导出，只包含审核结论为 `approve` 的用例；`modify`、`reject`、`defer` 和 `pending` 仍保留在 Markdown、XMind 和审核记录中，但不进入导入文件。没有已批准用例时仍输出表头。
- `test-cases.review.csv`：人工审核工作台，不是导入文件，列结构保持独立。

导入 CSV 使用 UTF-8 BOM 和标准 CSV 引号规则，包含换行的单元格由 CSV 解析器作为同一字段读取。

## 字段映射

| 模板列 | 来源 |
|---|---|
| 标题 | `title` |
| 目录 | 用例的 `directory`；未提供时使用功能名 `feature_name` |
| 负责人 | `owner`；未明确提供时留空 |
| 前置条件 | `preconditions`，按 `1.`、`2.` 编号，每项一行 |
| 步骤描述 | `steps[].action`，按步骤序号编号，每步一行 |
| 预期结果 | `steps[].expected_results`，与步骤序号对应；同一步多个结果用 `；` 连接；如有 `postconditions`，追加 `后置条件：...` |
| 关联工作项 | `work_item_refs`；未提供时使用 `requirement_refs` 和 `rule_refs` 的目标 ID，去重后用 `; ` 连接 |
| 优先级 | `priority` |
| 类型 | `scenario_type` |
| 标签 | `tags`；未提供时使用 `case_key`、`scenario_keys`、`roles`、`channels`，去重后用 `; ` 连接 |
| 调用入口 | `call_entry`；没有明确来源时留空 |
| 自动化类名 | `automation_class`；没有明确来源时留空 |
| 自动化方法名 | `automation_method`；没有明确来源时留空 |

模板没有备注、风险、假设、测试数据或审核状态列；这些信息仍保留在完整 Markdown、XMind 和审核记录中。不得为了填满模板列而猜测负责人、调用入口或自动化信息。
