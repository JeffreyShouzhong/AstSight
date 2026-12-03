# AICoding 交接本

> 本文件是 AstSight 的长期维护和 AI Coding 交接入口。
> 适用范围：自动化测试脚本、测试工程、需求规则分析 Skill、AI 生成代码交接。
> 最后更新：2026-12-03

## 一、基础信息

| 项目 | 内容 |
|---|---|
| 项目名称 | AstSight |
| 模块/仓库地址 | `engine/`、`skills/requirement-to-rules-v2/`；https://github.com/JeffreyShouzhong/AstSight |
| 交接人 / 接手人 | 待填写 / 待填写 |
| 交接日期 | 2026-12-03 |
| 交接时提交 | `4338cac` |
| 当前状态 | ☑ 开发中　□ 待联调　☑ 稳定可用　☑ 待优化　□ 已知缺陷 |
| 依赖环境 | Python 3.11+；CI 使用 Python 3.12；本地已在 3.13 验证。目标运行环境是 Linux，Windows 仅用于本地调试。CodeGraph 由平台 wheel 提供，不要求单独安装 Node。 |
| 可选依赖 | PostgreSQL/MySQL 驱动、Java Agent、Dubbo sidecar、Maven/JDK；仅在对应测试或下游 Mock 场景需要。 |
| 外部权限 | 访问被测服务所需的网络和认证；规则抽取、用例设计及 `agent run` 主路径需要配置受支持的大模型。 |

当前版本以仓库代码、[PROGRESS.md](../PROGRESS.md) 和 [ROADMAP.md](../ROADMAP.md) 为准；不要把历史交接记录当作当前能力承诺。

## 二、本工程目标

AstSight 的目标是把需求文档、代码变更和接口契约加工成**可执行、可审核、可追溯的 API 用例**。

可验证目标：

- 输入需求/设计文档和契约源，产出带证据的业务规则 BR 与契约规则 CR。
- 规则、接口画像、Mock 语义和数据目录可以生成经过校验的用例草案。
- 初始用例必须经过人工审核后才能进入版本化用例库。
- 已批准用例可以生成并执行 pytest，产出带门禁结论的执行报告。
- 代码变更可以触发 `full`、`delta` 或 `cases` 范围内的回归验证。
- 未覆盖范围、未执行用例、待审提案、规则漂移和契约变更必须在报告中显式列出。

## 三、边界与不做什么

- 不做用户管理、用例管理 UI 或任务调度；AstSight 是引擎，不是上层平台。
- 不允许模型直接批准规则或用例；初始用例入库必须由真实审核人执行。
- 不从任意自然语言可靠推导复杂业务公式；无法证明的关系必须进入缺口或待确认项。
- 不测试 SUT 自身的多线程、并发请求、竞态或并发发送行为。
- 不支持 gRPC/Dubbo streaming、server reflection、时间窗口测试和 replay。
- 不做数据冲突图、并行调度、变异测试和多 SUT 并发隔离。
- 不支持 MQ 消息投递顺序断言；只验证生产者侧是否发出以及消息内容。
- 不把 Windows 调试结果作为正式验收结论。
- 不在大范围重构、架构重写、增加 UI 或改变审核门禁时自行扩大范围；先走 issue 和文档对齐。

完整非目标列表见 [ROADMAP.md](../ROADMAP.md)。

## 四、前置对齐：grill-with-docs

触发场景：

- 新增模块或独立 Skill。
- 复杂自动化方案或多链路测试方案。
- 重大改造、公共接口调整或难以回滚的取舍。
- 多个术语、验收标准或数据来源存在歧义。

普通小修改、模板填充和局部 bug 修复不启动完整对齐流程。

对齐规则：

1. 一次只问一个问题，逐条确认，不跳过分支。
2. 先读取仓库现有文档、术语表和 ADR，避免重复定义或术语漂移。
3. 明确目标、非目标、输入、输出、失败方式和验收标准。
4. 对齐完成后再选择推理档位并开始编码。

输出物：

- [GLOSSARY.md](../GLOSSARY.md)：本仓库使用单上下文布局，用领域术语表代替模板中的 `CONTEXT.md`。
- `docs/adr/NNNN-*.md`：记录关键取舍。
- `.scratch/<feature-slug>/spec.md`：复杂功能的规格。
- `.scratch/<feature-slug>/issues/NN-*.md`：实现任务和状态。

ADR 只在以下条件同时满足时生成：

- 决策难以回滚。
- 脱离当前上下文后容易让人疑惑。
- 属于真实权衡，而不是显而易见的唯一方案。

`grill-me` 只做拷问，不沉淀文档；`grill-with-docs` 用于需要长期维护和交接的场景。

## 五、快速上手步骤

### 1. 拉取代码

```bash
git clone git@github.com:JeffreyShouzhong/AstSight.git
cd AstSight
```

### 2. 安装源码开发环境

```bash
cd engine
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
astsight --help
```

Windows PowerShell 激活命令：

```powershell
cd engine
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
astsight --help
```

### 3. 配置大模型

```bash
astsight init
export ASTSIGHT_LLM_API_KEY="<your-key>"
```

配置文件只保存密钥的环境变量名，不写入明文密钥。查找顺序：

1. `--llm-config PATH`
2. `ASTSIGHT_LLM_CONFIG`
3. `./llm.json`
4. `~/.astsight/llm.json`

具体配置见 [使用文档](../doc/AstSight-使用文档.md) 和 [engine/llm.example.json](../engine/llm.example.json)。

### 4. 启动和执行

```bash
astsight agent run \
  --project /path/to/project \
  --requirements /path/to/project/docs/requirements.md \
  --mode delta --base main --target HEAD \
  --base-url http://127.0.0.1:8010 \
  --sut-command "python -m uvicorn app:app --port 8010"
```

不需要模型的本地演示：

```bash
cd engine
python examples/demo_delta.py
python examples/demo_case_review.py
```

### 5. 产物位置

| 产物 | 默认位置 |
|---|---|
| 规则库 | `<project>/ruleset.json`、`<project>/ruleset.md` |
| 规则/用例上下文 | `<project>/.astsight/rules/`、`<project>/.astsight/casegen/` |
| 待审提案 | `<project>/.astsight/cases/proposals/` |
| 用例库 | `<project>/caseset.json` |
| 数据目录和造数计划 | `<project>/.astsight/data/` |
| 运行报告和证据 | `<project>/.astsight/runs/<run_id>/` |

先查看运行目录下的 `report.md` 和门禁结论。

## 六、关键设计说明

- **规则是唯一事实源**：用例从规则派生，规则变化必须映射到受影响用例。
- **模型只出候选**：模型输出必须经过 endpoint、quote、rule key、外键拓扑和断言校验。
- **人工审核是硬门禁**：`cases approve` 必须显式提供 `--reviewer`。
- **测试数据只有两个来源**：本服务通过用例声明插表造数，下游服务通过 Mock 返回数据。
- **证据优先**：保留 Mock、造数、执行和失败归因证据，不用假绿掩盖未执行范围。
- **简单优先**：只解决当前问题，不提前抽象插件、分布式调度或未承诺的扩展点。
- **外科式改动**：不顺便重命名、重构或美化无关代码；必要时先记录边界。
- **临时方案必须标注**：硬编码、临时兼容和后续改造点要写进代码注释、issue 或本交接本。

## 七、已知问题与坑点

### 模型未配置

- 现象：规则抽取、用例设计或 `agent run` 在开始阶段报模型配置错误。
- 触发条件：未执行 `astsight init`，或所需 API Key 环境变量不存在。
- 临时规避：先运行不需要模型的两个 demo；完成模型配置后验证 `rules extract`。
- 是否计划修复：属于运行前置条件，不是框架缺陷。

### `delta` 模式要求 Git 根目录

- 现象：`--project` 指向普通目录时无法执行代码差异分析。
- 触发条件：非 Git 项目或传入子目录。
- 临时规避：首次全量分析使用 `--mode full`；`delta` 项目必须指向 Git 根。
- 是否计划修复：设计约束，不计划绕过。

### Windows 长路径

- 现象：pytest 临时目录出现 `WinError 206`。
- 触发条件：Windows 上嵌套路径过长。
- 临时规避：使用短目录，例如 `--basetemp=C:/tmp/pt`。
- 是否计划修复：属于平台限制；正式验收仍以 Linux 为准。

### 环境相关测试被跳过

- 现象：缺少数据库、JDK、Maven、MQ 客户端或外部服务时，部分测试显示 skipped。
- 触发条件：未安装对应可选依赖或未提供 gated 环境。
- 临时规避：先确认默认套件通过，再按改动范围开启相关 e2e。
- 是否计划修复：这是显式的环境门禁，不应改成静默通过。

## 八、推理档位规范

推理档位控制模型思考深度。档位越高，token、时延和成本越高。

| 档位 | 使用场景 |
|---|---|
| Minimal | 格式化、JSON 生成、文本替换、模板填充；不用于逻辑推导 |
| Low | 简单修改、单函数调整、小 bug 修复、简单用例生成 |
| Medium | 默认档位；常规自动化脚本、单模块用例、普通代码评审 |
| High | 疑难 bug、多链路流程、并发/时序逻辑、高风险测试方案 |
| Max/Ultra | 复杂根因分析、架构改造、混沌测试；谨慎使用 |

约束：

1. 需求模糊时不要靠提高档位脑补，先澄清。
2. 优先 Low/Medium，避免过度思考和过度设计。
3. 只有局部复杂逻辑需要升档，其余部分保持默认档位。
4. 高推理档位输出仍必须人工验证和自动化验证。

## 九、修改规范：Karpathy 四大原则

1. **Think Before Coding，先思考再动手**：需求不清先提问，不自行假设或脑补业务逻辑。
2. **Simplicity First，简单优先**：只解决当前问题，不增加未要求的功能或提前抽象。
3. **Surgical Changes，外科式改动**：只修改必要代码，不顺带重构、美化无关代码。
4. **Goal-Driven Execution，目标驱动闭环**：先定义验收标准，改动后新增或更新测试并验证。

## 十、回归与验证标准

### 引擎默认回归

```bash
cd engine
python -m pytest
```

Windows 长路径规避：

```powershell
cd engine
$env:PYTHONPATH = "."
python -m pytest --basetemp=C:/tmp/pt
```

### Requirement-to-Rules Skill 回归

```bash
cd skills/requirement-to-rules-v2
python -m pytest -q
```

### 通过标准

- 改动范围内测试全部通过；环境门禁导致的 skipped 有明确原因。
- 新增行为有对应测试；修改既有行为时更新受影响测试。
- 示例或 CLI 行为变化时同步更新 README、使用文档和帮助文本。
- 报告中的门禁结论不能把未覆盖、未执行或待审内容静默计为通过。
- 变更只覆盖目标范围，没有无关重构或格式噪声。

### 回归范围

- 只改 AST/解析：运行相关解析单测和受影响示例。
- 改规则/用例 schema：运行校验、导入、审核、codegen 和报告测试。
- 改执行器/Mock：增加对应协议正向和失败路径测试。
- 改 Skill：运行 Skill 自身测试，并验证安装后的 CLI 入口。
- 跨模块改动：至少运行默认引擎套件和受影响 e2e。

## 十一、待办清单

| 序号 | 内容 | 优先级 | 截止 | 备注 |
|---|---|---|---|---|
| 1 | 接手人确认当前版本、模型配置和默认回归结果 | P1 | 待定 | 完成后再承接功能开发 |
| 2 | 确认本次交接范围内的本地环境限制和跳过项 | P1 | 待定 | 记录数据库、JDK、Maven、MQ 等 gated 依赖 |
| 3 | 新增实质功能前读取相关 ADR 和 `.scratch/` 规格 | P2 | 待定 | 复杂方案先执行 `grill-with-docs` |

## 十二、附录

- 项目说明：[README.md](../README.md)
- 当前进度：[PROGRESS.md](../PROGRESS.md)
- 路线图和边界：[ROADMAP.md](../ROADMAP.md)
- 领域术语：[GLOSSARY.md](../GLOSSARY.md)
- 贡献规范：[CONTRIBUTING.md](../CONTRIBUTING.md)
- 关键决策：[docs/adr/](adr/)
- 本地 issue/spec 约定：[docs/agents/issue-tracker.md](agents/issue-tracker.md)
- 接口、需求文档和历史 PR 在具体任务交接时补充链接。

## 流水线

```text
/grill-with-docs 对齐澄清
        ↓
确定目标与边界（更新本交接本）
        ↓
选择推理档位
        ↓
按 Karpathy 四原则开发
        ↓
运行回归、检查报告门禁
        ↓
更新 PROGRESS / ADR / 交接本
```
