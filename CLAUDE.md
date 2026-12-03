# AICoding 交接说明

完整交接本见 [docs/ai-coding-handoff.md](docs/ai-coding-handoff.md)，仓库 Agent 约定见 [AGENTS.md](AGENTS.md)。

## 目标

把需求文档和代码变更加工成可执行、可审核、可追溯的 API 用例。
验收标准：规则证据可追溯、初始用例经人工审核、pytest 可执行、报告门禁不静默放行。

## 范围

只做：需求/设计文档与契约驱动的规则分析、用例生成审核、Mock/造数、pytest 执行、变更回归和证据化报告。
不做：用户管理、用例管理 UI、任务调度、自动批准初始用例、SUT 并发行为测试，以及 ROADMAP 中列出的非目标。

## 前置对齐规则

新增模块、复杂自动化方案、重大改造或公共接口调整前，执行 `/grill-with-docs`。

输出：

- [GLOSSARY.md](GLOSSARY.md)：统一领域术语。
- `docs/adr/NNNN-*.md`：记录难回滚、脱离上下文易疑惑且属于真实权衡的决策。
- `.scratch/<feature-slug>/`：复杂功能的 spec 和 issue。

普通小修改跳过完整对齐，但不能跳过必要的问题澄清。

## 启动方式

```bash
cd engine
python -m pip install -e ".[dev]"
astsight init
astsight --help
```

主路径：

```bash
astsight agent run \
  --project /path/to/git-project \
  --requirements /path/to/project/docs/requirements.md \
  --mode delta --base main --target HEAD \
  --base-url http://127.0.0.1:8010 \
  --sut-command "python -m uvicorn app:app --port 8010"
```

## 推理档位规则

- 默认 Medium。
- 格式化、JSON 生成、模板填充：Minimal。
- 简单修改、单函数调整、小 bug：Low。
- 疑难 bug、多链路、并发/时序、高风险方案：High。
- 复杂根因分析、架构改造、混沌测试：Max/Ultra，谨慎使用。
- 需求模糊时先提问，禁止靠提高档位脑补。

## 修改原则（Karpathy）

1. 先澄清，不脑补。
2. 方案从简，拒绝过度设计。
3. 最小改动，不随便重构无关代码。
4. 改动后必须通过测试和报告门禁验证。

## 验证

```bash
cd engine
python -m pytest
```

Skill 变更：

```bash
cd skills/requirement-to-rules-v2
python -m pytest -q
```

通过标准：改动范围内测试通过，环境跳过项有明确原因，未覆盖和待审内容不得被静默计为通过。
