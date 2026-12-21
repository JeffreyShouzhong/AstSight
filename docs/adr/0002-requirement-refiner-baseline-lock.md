# requirement-refiner 内部基线锁定

## Context

ADR-0001 将 `requirement-refiner` 的边界限定为规则草稿分析，不负责 AstSight
规则库的版本化。实际使用中，同一需求会按确认答案或修订后的文档多次分析；
如果每次重新抽取都重排 `BR-*`、重算问题指纹，评审结论和差异记录就会漂移。

## Decision

Skill 在 `.requirement-rules/<需求>/baselines/` 中保存内容寻址的不可变分析基线。
基线只服务于 Skill 内部复核和差异，不写入 AstSight 规则库。

脚本按输入 bundle 哈希选择首次分析、复用、patch-only 复核或带基线全量分析；
已有规则与问题编号由脚本保持稳定，已完成基线不能被低级命令原地覆盖。

## Consequences

- ADR-0001 中“Skill 不负责版本化、diff”的表述在 **Skill 内部评审基线**范围内由本
  ADR 取代；AstSight 规则库仍不由 Skill 写入或版本化。
- `版本对比.json` 成为脚本产物，在存在基线时记录规则与问题的变化。
- 复核/全量模式需要客户端支持新的提交类型和输入字段，但既有首次分析、确认、
  图片评审和最终化流程保持不变。
- 基线模式暂时禁用分块抽取，以避免合并阶段破坏稳定规则编号。
