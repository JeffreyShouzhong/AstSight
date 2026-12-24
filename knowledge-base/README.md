# 服务知识库（两层结构）

本目录是微服务知识库的模板与说明。知识库分两层：

- **事实层**：一服务一文档，存该服务自己的事实，随服务代码仓库发布，机器生成 + 人审 diff。
- **场景层**：一需求一文档，横切多个服务，只编排与引用、不复制事实，AI 组装 + 人审。

## 目录约定

```
{knowledge-repo}/
├── catalog.md                  # 服务目录 + 服务ID→仓库URL@commit 映射
├── MAINTENANCE.md              # 维护 / 过期 / 审核规则
├── requirements/
│   └── {req-id}.view.md        # 跨服务需求视图
└── snapshots/                  # 可选：各服务事实文档的只读聚合快照
    └── {service-id}.knowledge.md
```

服务事实文档正本放在各服务代码仓库内，例如 `{service-repo}/docs/service.knowledge.md`。

## 三个硬标准靠什么保证

| 标准 | 保证机制 |
|---|---|
| 准确 | 事实全部机器抽取（代码 / DDL / 契约 / 测试），人只审 diff；手写的只有"约定 / 判断"且必须标注 |
| 不过期 | 文档顶部有版本锚点（commit / tag + 生成时间 + 审核时间），CI 检测到 diff 未复审即标"待审核" |
| 可追溯 | 每条事实带"依据"指针：`仓库@commit:文件:行号`，评审时可当场核对 |

## 引用指针格式

- 服务内事实依据：`仓库@commit:文件路径:行号`
- 场景引用服务事实：`services/{service-id}.knowledge.md@commit:章节#条目`

跨仓解析由 `catalog.md` 完成：它维护 `服务ID → 仓库 URL + 锚定 commit` 的映射，场景文档只写稳定指针，不写仓库 URL。

## 维护流水线

1. 发布合入后，CI 以新 commit 为基线抽取事实（代码 / DDL / 契约 / 测试 / 配置）。
2. 与文档记录的"事实来源 commit"做 diff，只生成变化章节的增量，不重写全文。
3. 自动提 PR，每处变更标注证据指针。
4. 人只审这个 diff，签核后合入并更新版本锚点。
5. diff 未审 → 相关章节自动标"待审核"，下游评审时一眼可见风险。

## 模板

- [service.knowledge.md](templates/service.knowledge.md) — 事实层模板
- [requirement.view.md](templates/requirement.view.md) — 场景层模板
