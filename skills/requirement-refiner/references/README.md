# References

本目录保存规则抽取、一致性扫描 和输出契约的版本化参考资料。

实现规则抽取/一致性扫描 阶段时，应以当前 Skill 的规则契约快照为准，不继承旧实现的过期枚举。

## 稳定约束的读取优先级

1. JSON Schema、脚本硬校验和当前输入的上下文边界优先；任何说明都不得通过新增未声明字段或伪造证据绕过。
2. `SKILL.md` 的“默认稳定模式（复核优先）”与每轮必读的 `rule-analysis-core.md` / `consistency-scan-core.md` 定义稳定分析口径：默认复核、固定粒度、固定分类与阻塞标准、证据优先且不扩大范围。
3. 当前需求文档、显式提供的材料和工作区既有基线是唯一证据来源；仅在用户明确要求“按上一轮复核意见修订”时才纳入人工复核意见。
4. `rule-confirmation-patch.md` 只用于已确认问题的增量补丁，不触发全量重抽。
5. `rule-analysis.md` / `consistency-scan.md` 是展开示例与复杂场景参考，不默认通读；与上述稳定约束冲突时以稳定约束为准。

脚本生成的基线快照位于 `.requirement-rules/<需求>/baselines/`，是不可覆写的证据基线；`manifest.json` 中的 `baseline_snapshot` / `baseline_sha256` 指向本轮对照基线，`current_baseline_snapshot` / `current_baseline_sha256` 指向当前已提交版本。
