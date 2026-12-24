from __future__ import annotations

from copy import deepcopy
import json
import subprocess
import sys
import zipfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
CLI = SKILL_ROOT / "scripts" / "case_skill.py"


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=cwd or SKILL_ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def run_json(*args: str, cwd: Path | None = None) -> dict:
    result = run_cli(*args, cwd=cwd)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def write_sources(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    project = tmp_path / "project"
    project.mkdir()
    requirement = tmp_path / "requirement.md"
    requirement.write_text(
        """# 合伙人注册

## 注册申请

合伙人填写身份信息和联系方式后提交注册申请。

## 审核与签约

只有审核通过的合伙人才能进入签约流程。
""",
        encoding="utf-8",
    )
    rules = tmp_path / "rules.md"
    rules.write_text(
        """# 合伙人审核规则

## 审核通过条件

身份材料完整且风控审核通过时，合伙人状态变为审核通过。

## 未通过限制

合伙人处于待审核或审核未通过状态时，不得进入签约流程。
""",
        encoding="utf-8",
    )
    technical = tmp_path / "technical.md"
    technical.write_text(
        """# 技术说明

## 风控调用

外部风控接口超时后返回待审核状态。
""",
        encoding="utf-8",
    )
    return project, requirement, rules, technical


def start_workspace(
    project: Path,
    requirement: Path,
    rules: Path,
    technical: Path | None = None,
    knowledge_base: Path | None = None,
) -> dict:
    args = [
        "start",
        "--project",
        str(project),
        "--requirements",
        str(requirement),
        "--rules",
        str(rules),
    ]
    if technical is not None:
        args.extend(["--technical", str(technical)])
    if knowledge_base is not None:
        args.extend(["--knowledge-base", str(knowledge_base)])
    return run_json(*args)


def make_business_model(workspace: Path) -> dict:
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    targets = json.loads(
        (workspace / "coverage-targets.json").read_text(encoding="utf-8")
    )["targets"]
    active = [item for item in targets if item["include"]]
    requirement_ids = [
        item["target_id"] for item in active if item["role"] == "requirement"
    ]
    rule_ids = [item["target_id"] for item in active if item["role"] == "rule"]
    scenario_key = "pending_partner_cannot_sign"
    matrix = []
    for target in active:
        for dimension in (
            "positive",
            "negative",
            "boundary",
            "decision",
            "state_transition",
            "permission",
            "idempotency",
            "data_consistency",
            "integration",
            "notification",
            "audit",
            "other",
        ):
            matrix.append(
                {
                    "target_id": target["target_id"],
                    "dimension": dimension,
                    "scenario_keys": [scenario_key]
                    if dimension == "negative"
                    else [],
                    "not_applicable_reason": ""
                    if dimension == "negative"
                    else "该维度不改变本规则的业务判定",
                }
            )
    return {
        "schema_version": 1,
        "context_id": context["context_id"],
        "scope": {
            "in_scope": ["合伙人注册与审核"],
            "out_of_scope": ["支付签约后的合同履约"],
        },
        "roles": ["合伙人", "审核人员"],
        "business_objects": ["注册申请", "合伙人状态"],
        "states": ["待审核", "审核通过", "审核未通过"],
        "rules": [
            {
                "model_key": "pending_partner_sign_rule",
                "title": "待审核合伙人不能签约",
                "statement": "合伙人处于待审核状态时不得进入签约流程",
                "requirement_refs": requirement_ids,
                "rule_refs": rule_ids,
                "conditions": ["合伙人状态为待审核"],
                "outcomes": ["拒绝进入签约流程"],
                "exceptions": [],
                "notes": "",
            }
        ],
        "scenarios": [
            {
                "scenario_key": scenario_key,
                "title": "待审核合伙人尝试签约",
                "dimension": "negative",
                "target_ids": [*requirement_ids, *rule_ids],
                "generation_level": "must",
                "business_value": "high",
                "risk_level": "high",
                "priority": "P0",
                "preconditions": ["合伙人状态为待审核"],
                "business_data": {"partner_status": "pending"},
                "action_summary": "待审核合伙人尝试进入签约流程",
                "expected_outcome": "系统拒绝进入签约流程",
                "risk": "高：错误放行会造成不合规签约",
                "assumptions": [],
            }
        ],
        "scenario_matrix": matrix,
        "uncovered_items": [],
        "questions": [],
    }


def make_compact_business_model(workspace: Path) -> dict:
    model = make_business_model(workspace)
    compact_matrix: list[dict] = []
    target_ids = sorted(
        {row["target_id"] for row in model["scenario_matrix"]}
    )
    for target_id in target_ids:
        rows = [
            row
            for row in model["scenario_matrix"]
            if row["target_id"] == target_id
        ]
        dimension_scenarios: dict[str, list[str]] = {}
        na_dimensions: list[str] = []
        for row in rows:
            if row["scenario_keys"]:
                dimension_scenarios[row["dimension"]] = row["scenario_keys"]
            else:
                na_dimensions.append(row["dimension"])
        compact_matrix.append(
            {
                "target_id": target_id,
                "dimension_scenarios": dimension_scenarios,
                "not_applicable_dimensions": na_dimensions,
                "not_applicable_reason": "该维度不改变本规则的业务判定",
            }
        )
    model["scenario_matrix"] = compact_matrix
    return model


def submit_business_model(workspace: Path) -> dict:
    path = workspace / "business-model-input.json"
    path.write_text(
        json.dumps(make_business_model(workspace), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return run_json(
        "submit-model", "--workspace", str(workspace), "--input", str(path)
    )


def make_valid_draft(workspace: Path, *, include_technical: bool = False) -> dict:
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    targets = json.loads(
        (workspace / "coverage-targets.json").read_text(encoding="utf-8")
    )["targets"]
    active = [item for item in targets if item["include"]]
    requirement_ids = [
        item["target_id"] for item in active if item["role"] == "requirement"
    ]
    rule_ids = [item["target_id"] for item in active if item["role"] == "rule"]
    technical_documents = [
        item for item in context["documents"] if item["role"] == "technical"
    ]
    technical_refs = []
    if include_technical and technical_documents:
        technical_refs = [
            {
                "doc_id": technical_documents[0]["doc_id"],
                "quote": "外部风控接口超时后返回待审核状态",
            }
        ]
    return {
        "schema_version": 1,
        "context_id": context["context_id"],
        "scope": {
            "in_scope": ["合伙人注册与审核"],
            "out_of_scope": ["支付签约后的合同履约"],
        },
        "cases": [
            {
                "case_key": "pending_partner_cannot_sign",
                "title": "待审核合伙人不能进入签约",
                "scenario_keys": ["pending_partner_cannot_sign"],
                "scenario_type": "negative",
                "requirement_refs": requirement_ids,
                "rule_refs": rule_ids,
                "technical_refs": technical_refs,
                "roles": ["合伙人"],
                "channels": ["Web"],
                "preconditions": ["合伙人状态为待审核"],
                "test_data": {"partner_status": "pending"},
                "steps": [
                    {
                        "action": "使用待审核合伙人账号登录",
                        "expected_results": ["成功进入待审核合伙人首页"],
                    },
                    {
                        "action": "尝试进入签约流程",
                        "expected_results": [
                            "系统拒绝进入签约流程",
                            "合伙人保持在待审核状态",
                        ],
                    },
                ],
                "postconditions": [],
                "assumptions": [],
                "notes": "",
            }
        ],
        "uncovered_items": [],
        "uncovered_scenarios": [],
        "questions": [],
    }


def write_draft(workspace: Path, draft: dict) -> Path:
    path = workspace / "submitted.json"
    path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_start_reuses_and_versions_changed_inputs(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    first = start_workspace(project, requirement, rules)
    assert first["created"] is True
    first_workspace = Path(first["workspace"])
    assert first["active_targets"] >= 4
    assert first["truncated_targets"] == 0
    assert (first_workspace / "business-model.prompt.md").is_file()
    assert (first_workspace / "case-design.prompt.md").is_file()
    assert (first_workspace / "business-model.schema.json").is_file()

    reused = start_workspace(project, requirement, rules)
    assert reused["created"] is False
    assert reused["reused"] is True
    assert Path(reused["workspace"]) == first_workspace

    requirement.write_text(
        requirement.read_text(encoding="utf-8")
        + "\n## 审核通知\n\n审核通过后通知合伙人。\n",
        encoding="utf-8",
    )
    changed = start_workspace(project, requirement, rules)
    assert changed["created"] is True
    assert changed["version"] == 2
    manifest = json.loads(
        (Path(changed["workspace"]) / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["parent_workspace"] == str(first_workspace)
    assert manifest["skill_version"] == "1.7.0"
    assert manifest["skill_contract_version"] == 8


def test_modules_follow_top_level_sections_in_multi_h1_document(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    requirement = tmp_path / "requirement.md"
    requirement.write_text(
        """# BCO价格调整

# 列表页

## 列表

去掉状态列。

## 筛选条件

去掉状态筛选。

# 新增线路

## 调整新增页面结构

调整费用明细字段顺序。

## 新增时做校验

保存时进行校验。
""",
        encoding="utf-8",
    )
    rules = tmp_path / "rules.md"
    rules.write_text(
        "# 规则\n\n## 展示规则\n\n列表展示调整后的字段。\n",
        encoding="utf-8",
    )
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    targets = json.loads(
        (workspace / "coverage-targets.json").read_text(encoding="utf-8")
    )["targets"]
    modules = {
        item["section"]: item["module"]
        for item in targets
        if item["role"] == "requirement"
    }
    assert modules["列表页 / 列表"] == "列表页"
    assert modules["列表页 / 筛选条件"] == "列表页"
    assert modules["新增线路 / 调整新增页面结构"] == "新增线路"
    assert modules["新增线路 / 新增时做校验"] == "新增线路"
    assert "BCO价格调整" not in modules


def test_technical_document_is_context_not_coverage_target(tmp_path: Path) -> None:
    project, requirement, rules, technical = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules, technical)
    workspace = Path(started["workspace"])
    targets = json.loads(
        (workspace / "coverage-targets.json").read_text(encoding="utf-8")
    )["targets"]
    assert targets
    assert all(item["role"] in {"requirement", "rule"} for item in targets)


def test_business_model_requires_complete_scenario_matrix(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    model = make_business_model(workspace)
    model["scenario_matrix"] = model["scenario_matrix"][:-1]
    model_path = workspace / "invalid-business-model.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    result = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    assert result.returncode == 2
    validation = json.loads(
        (workspace / "business-model.validation.json").read_text(encoding="utf-8")
    )
    codes = {item["code"] for item in validation["errors"]}
    assert "model.matrix_incomplete" in codes
    assert not (workspace / "business-model.json").exists()


def test_business_model_materializes_scenario_matrix(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submitted = submit_business_model(workspace)
    assert submitted["package_status"] == "model_ready"
    assert submitted["scenarios"] == 1
    assert submitted["matrix_rows"] >= 24
    assert (workspace / "scenario-matrix.md").is_file()
    assert (workspace / "scenario-matrix.csv").is_file()


def test_start_and_model_create_deduplicated_stage_inputs(
    tmp_path: Path,
) -> None:
    project, requirement, rules, technical = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules, technical)
    workspace = Path(started["workspace"])
    model_context = json.loads(
        (workspace / "business-model-context.json").read_text(encoding="utf-8")
    )
    assert model_context["targets"]
    assert all(
        "quote" not in target
        for target in model_context["targets"]
        if target["text"]
    )
    assert all("text" not in document for document in model_context["documents"])
    assert len(model_context["technical_documents"]) == 1
    assert model_context["technical_documents"][0]["text"]
    assert not (workspace / "case-design-context.json").exists()

    model_prompt = (workspace / "business-model.prompt.md").read_text(
        encoding="utf-8"
    )
    assert "business-model-context.json" in model_prompt
    assert "coverage-targets.json" not in model_prompt
    case_prompt = (workspace / "case-design.prompt.md").read_text(
        encoding="utf-8"
    )
    assert "case-design-context.json" in case_prompt
    assert "scenario-matrix.json" not in case_prompt

    submitted = submit_business_model(workspace)
    assert submitted["package_status"] == "model_ready"
    case_context = json.loads(
        (workspace / "case-design-context.json").read_text(encoding="utf-8")
    )
    assert "scenario_matrix" not in case_context
    assert case_context["scenarios"]
    assert case_context["targets"]
    assert len(case_context["technical_documents"]) == 1


def test_compact_scenario_matrix_expands_to_full_matrix(
    tmp_path: Path,
) -> None:
    project, requirement, rules, technical = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules, technical)
    workspace = Path(started["workspace"])
    model = make_compact_business_model(workspace)
    path = tmp_path / "compact-business-model.json"
    path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    submitted = run_json(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(path),
    )
    active_targets = [
        target
        for target in json.loads(
            (workspace / "coverage-targets.json").read_text(encoding="utf-8")
        )["targets"]
        if target["include"]
    ]
    assert submitted["matrix_rows"] == len(active_targets) * 12
    matrix = json.loads(
        (workspace / "scenario-matrix.json").read_text(encoding="utf-8")
    )["matrix"]
    assert len(matrix) == len(active_targets) * 12
    assert all(
        {"target_id", "dimension", "scenario_keys", "not_applicable_reason"}
        <= set(row)
        for row in matrix
    )


def test_compact_scenario_matrix_still_requires_full_dimension_accounting(
    tmp_path: Path,
) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])

    missing_dimension = make_compact_business_model(workspace)
    missing_dimension["scenario_matrix"][0][
        "not_applicable_dimensions"
    ].pop()
    path = tmp_path / "missing-dimension.json"
    path.write_text(
        json.dumps(missing_dimension, ensure_ascii=False),
        encoding="utf-8",
    )
    result = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(path),
    )
    assert result.returncode == 2
    validation = json.loads(
        (workspace / "business-model.validation.json").read_text(encoding="utf-8")
    )
    assert "model.matrix_incomplete" in {
        item["code"] for item in validation["errors"]
    }

    missing_reason = make_compact_business_model(workspace)
    missing_reason["scenario_matrix"][0].pop("not_applicable_reason", None)
    path = tmp_path / "missing-reason.json"
    path.write_text(
        json.dumps(missing_reason, ensure_ascii=False),
        encoding="utf-8",
    )
    result = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(path),
    )
    assert result.returncode == 2
    validation = json.loads(
        (workspace / "business-model.validation.json").read_text(encoding="utf-8")
    )
    assert "model.matrix_unaccounted" in {
        item["code"] for item in validation["errors"]
    }


def test_submit_rejects_missing_coverage_and_bad_quotes(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace)
    draft["cases"][0]["requirement_refs"] = [
        {
            "target_id": draft["cases"][0]["requirement_refs"][0],
            "quote": "这段原文并不存在",
        }
    ]
    path = write_draft(workspace, draft)
    result = run_cli("submit", "--workspace", str(workspace), "--input", str(path))
    assert result.returncode == 2
    validation = json.loads((workspace / "validation.json").read_text(encoding="utf-8"))
    codes = {item["code"] for item in validation["errors"]}
    assert "reference.quote_not_found" in codes
    assert "coverage.target_unaccounted" in codes
    assert not (workspace / "case-draft.json").exists()


def test_submit_and_finish_generate_template_xmind(tmp_path: Path) -> None:
    project, requirement, rules, technical = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules, technical)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace, include_technical=True)
    draft["cases"][0].pop("case_key", None)
    path = write_draft(workspace, draft)

    submitted = run_json("submit", "--workspace", str(workspace), "--input", str(path))
    assert submitted["ok"] is True
    assert submitted["case_count"] == 1
    assert not (workspace / "coverage.md").exists()
    assert (workspace / "version-comparison.json").is_file()

    finished = run_json("finish", "--workspace", str(workspace))
    assert finished["package_status"] == "complete"
    assert finished["document_xmind"] == str(workspace / "test-cases.xmind")
    assert not (workspace / "test-cases.review.xmind").exists()
    assert not (workspace / "test-cases.review.csv").exists()
    assert not (workspace / "test-cases.draft.md").exists()
    assert not (workspace / "test-cases.draft.csv").exists()
    assert not (workspace / "test-cases.md").exists()
    assert not (workspace / "test-cases.csv").exists()
    assert not (workspace / "review-log.json").exists()
    assert not (workspace / "review-metrics.json").exists()
    assert not (workspace / "review-feedback.json").exists()
    final_content = _read_xmind_file(workspace / "test-cases.xmind")
    final_root = final_content[0]["rootTopic"]
    assert final_root["title"] == "合伙人注册测试用例"
    assert final_content[0].get("theme")
    root_children = _xmind_children(final_root)
    assert [item["title"] for item in root_children] == ["审核与签约"]
    final_cases = [
        item
        for item in _xmind_children(root_children[0])
        if str(item.get("title") or "").startswith("tc:")
    ]
    assert [item["title"] for item in final_cases] == [
        "tc:待审核合伙人不能进入签约"
    ]
    assert "labels" not in final_cases[0]
    assert "notes" not in final_cases[0]
    final_children = [item["title"] for item in _xmind_children(final_cases[0])]
    assert final_children == [
        "pc:合伙人状态为待审核",
        "步骤1:使用待审核合伙人账号登录",
        "步骤2:尝试进入签约流程",
    ]
    final_step = next(
        item
        for item in _xmind_children(final_cases[0])
        if item["title"] == "步骤2:尝试进入签约流程"
    )
    assert [item["title"] for item in _xmind_children(final_step)] == [
        "系统拒绝进入签约流程",
        "合伙人保持在待审核状态",
    ]
    serialized = json.dumps(final_content, ensure_ascii=False)
    assert "case_key" not in serialized
    assert "case_fingerprint" not in serialized
    assert "objective" not in serialized
    assert "priority" not in serialized
    assert "risk" not in serialized
    assert "semantic_status" not in serialized
    assert "assertion_evidence" not in serialized
    assert all(item["title"] != "审核" for item in _xmind_children(final_cases[0]))


def test_finish_includes_all_cases_in_template(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace)
    second = deepcopy(draft["cases"][0])
    second["case_key"] = "pending_partner_sign_second"
    second["title"] = "待审核合伙人查看签约限制"
    second["steps"][-1]["expected_results"] = ["系统展示不可签约提示"]
    draft["cases"].append(second)
    draft_path = write_draft(workspace, draft)
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))
    run_json("finish", "--workspace", str(workspace))
    final_content = _read_xmind_file(workspace / "test-cases.xmind")
    module_topic = _xmind_children(final_content[0]["rootTopic"])[0]
    final_cases = _xmind_children(module_topic)
    assert [item["title"] for item in final_cases] == [
        "tc:待审核合伙人不能进入签约",
        "tc:待审核合伙人查看签约限制",
    ]
    assert not (workspace / "test-cases.review.xmind").exists()
    assert not (workspace / "test-cases.csv").exists()
    assert not (workspace / "test-cases.md").exists()


def test_compliance_score_and_semantic_dedup_are_reported(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace)
    duplicate = deepcopy(draft["cases"][0])
    duplicate["case_key"] = "pending_partner_cannot_sign_copy"
    duplicate["title"] = "待审核合伙人的签约入口受到限制"
    draft["cases"].append(duplicate)
    path = write_draft(workspace, draft)
    submitted = run_json(
        "submit", "--workspace", str(workspace), "--input", str(path)
    )
    assert submitted["ok"] is True
    normalized = json.loads(
        (workspace / "case-draft.json").read_text(encoding="utf-8")
    )
    assert all(
        0 <= case["quality"]["compliance_score"] <= 100
        for case in normalized["cases"]
    )
    assert all(
        case["quality"]["hard_gates"]["traceability"] == "passed"
        and "traceability" not in case["quality"]["components"]
        for case in normalized["cases"]
    )
    summary = normalized["quality_summary"]
    assert summary["average_compliance_score"] >= 0
    assert "semantic_status_counts" not in summary
    groups = normalized["semantic_duplicate_groups"]
    assert len(groups) == 1
    assert groups[0]["group_id"] == "DUP-001"
    assert set(groups[0]["case_keys"]) == {
        "pending_partner_cannot_sign",
        "pending_partner_cannot_sign_copy",
    }
    assert (workspace / "case-quality.md").is_file()
    assert (workspace / "dedup-report.md").is_file()
    assert "DUP-001" in (workspace / "dedup-report.md").read_text(encoding="utf-8")
    finished = run_json("finish", "--workspace", str(workspace))
    assert finished["package_status"] == "complete"
    assert (workspace / "test-cases.xmind").is_file()
    assert not (workspace / "test-cases.review.xmind").exists()
    assert not (workspace / "test-cases.review.csv").exists()
    assert not (workspace / "test-cases.draft.csv").exists()


def test_should_scenario_is_deferred_outside_core_set(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    model = make_business_model(workspace)
    targets = model["rules"][0]
    extra_target_ids = [
        targets["requirement_refs"][0],
        targets["rule_refs"][0],
    ]
    model["scenarios"].append(
        {
            "scenario_key": "pending_partner_boundary",
            "title": "待审核状态边界",
            "dimension": "boundary",
            "target_ids": extra_target_ids,
            "generation_level": "should",
            "business_value": "medium",
            "risk_level": "medium",
            "priority": "P2",
            "preconditions": ["合伙人状态为待审核"],
            "business_data": {"partner_status": "pending"},
            "action_summary": "检查待审核状态边界",
            "expected_outcome": "系统维持禁止签约",
            "risk": "",
            "assumptions": [],
        }
    )
    for row in model["scenario_matrix"]:
        if (
            row["target_id"] == extra_target_ids[0]
            and row["dimension"] == "boundary"
        ):
            row["scenario_keys"] = ["pending_partner_boundary"]
            row["not_applicable_reason"] = ""
            break
    model_path = workspace / "business-model-with-extension.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    submitted_model = run_json(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    assert submitted_model["scenarios"] == 2
    draft = make_valid_draft(workspace)
    draft_path = write_draft(workspace, draft)
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))
    normalized = json.loads(
        (workspace / "case-draft.json").read_text(encoding="utf-8")
    )
    assert normalized["coverage"]["core_scenarios"] == 1
    assert normalized["coverage"]["deferred_scenarios"] == 1
    assert normalized["deferred_scenarios"][0]["scenario_key"] == "pending_partner_boundary"


def test_truncated_coverage_targets_are_reported(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    requirement = tmp_path / "requirement-large.md"
    requirement.write_text(
        "# 大需求\n\n"
        + "\n\n".join(
            f"## 条款 {index}\n\n需求内容 {index}。" for index in range(1, 301)
        ),
        encoding="utf-8",
    )
    rules = tmp_path / "rules-large.md"
    rules.write_text(
        "# 大规则\n\n"
        + "\n\n".join(
            f"## 规则 {index}\n\n规则内容 {index}。" for index in range(1, 251)
        ),
        encoding="utf-8",
    )
    started = run_json(
        "start",
        "--project",
        str(project),
        "--requirements",
        str(requirement),
        "--rules",
        str(rules),
    )
    assert started["truncated_targets"] > 0
    workspace = Path(started["workspace"])
    targets_payload = json.loads(
        (workspace / "coverage-targets.json").read_text(encoding="utf-8")
    )
    assert len(targets_payload["targets"]) == 500
    assert targets_payload["truncated_targets"] == started["truncated_targets"]
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["truncated_targets"] == started["truncated_targets"]


def test_install_copies_skill_and_rejects_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "skills"
    installed = run_json("install", "--target", str(target))
    assert installed["installed"] is True
    destination = target / "business-test-case-design"
    assert (destination / "SKILL.md").is_file()
    assert (destination / "scripts" / "case_skill.py").is_file()
    assert (
        destination / "templates" / "yunxiaoTestCaseModel.xmind"
    ).is_file()
    assert not (destination / "templates" / "review.csv").exists()
    assert not (destination / "templates" / "test-cases.csv").exists()
    assert not (destination / "templates" / "test-cases.md").exists()
    assert not (destination / "tests").exists()
    manifest = json.loads(
        (destination / ".install-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["name"] == "business-test-case-design"
    second = run_cli("install", "--target", str(target))
    assert second.returncode == 2
    assert "already exists" in second.stderr


def _xmind_children(topic: dict) -> list[dict]:
    return (topic.get("children") or {}).get("attached") or []


def _read_xmind_file(path: Path) -> list[dict]:
    with zipfile.ZipFile(path) as archive:
        return json.loads(archive.read("content.json").decode("utf-8"))


def _write_xmind_file(path: Path, content: list[dict]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", json.dumps(content, ensure_ascii=False))
        archive.writestr("metadata.json", "{}")
        archive.writestr("manifest.json", "{}")


def _prepare_draft_workspace(tmp_path: Path) -> Path:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft_path = write_draft(workspace, make_valid_draft(workspace))
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))
    return workspace


def test_source_terms_and_existing_record_preconditions_are_enforced(
    tmp_path: Path,
) -> None:
    project = tmp_path / "binding-project"
    project.mkdir()
    requirement = tmp_path / "binding-requirement.md"
    requirement.write_text(
        """# 价格展示调整

## 新增线路

新增线路时执行价格重叠校验。
""",
        encoding="utf-8",
    )
    rules = tmp_path / "binding-rules.md"
    rules.write_text(
        """# 价格重叠校验

## 重叠条件

以【起运口岸】+【目的港】+【船司】+【费用名称】+【约号】查询，查到记录后对比【生效时间】+【失效时间】，若有重叠且记录状态为“审核通过”则报错，禁止新增。
""",
        encoding="utf-8",
    )
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])

    model = make_business_model(workspace)
    model["rules"][0]["statement"] = "五字段全同时命中时间重叠的审核通过记录则禁止新增"
    model["scenarios"][0]["preconditions"] = ["已存在重叠的审核通过记录"]
    model["scenarios"][0]["business_data"] = {"五字段": "same", "overlap": True}
    model["scenarios"][0]["action_summary"] = "使用五字段新增线路"
    model["scenarios"][0]["expected_outcome"] = "命中五字段时拒绝新增"
    bad_model_path = workspace / "bad-business-model.json"
    bad_model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    model_result = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(bad_model_path),
    )
    assert model_result.returncode == 2
    model_codes = {
        item["code"]
        for item in json.loads(
            (workspace / "business-model.validation.json").read_text(encoding="utf-8")
        )["errors"]
    }
    assert "model.term_not_in_source" in model_codes
    assert "model.precondition_unbound" in model_codes

    exact_precondition = (
        "系统中已存在一条记录，其状态为“审核通过”，"
        "【起运口岸】【目的港】【船司】【费用名称】【约号】与本次新增数据分别相同，"
        "且【生效时间】【失效时间】与本次新增数据存在重叠。"
    )
    model["rules"][0]["statement"] = (
        "以【起运口岸】+【目的港】+【船司】+【费用名称】+【约号】查询，"
        "查到记录后对比【生效时间】+【失效时间】，"
        "若有重叠且记录状态为“审核通过”则禁止新增。"
    )
    model["scenarios"][0]["preconditions"] = [exact_precondition]
    model["scenarios"][0]["business_data"] = {
        "起运口岸": "上海",
        "目的港": "鹿特丹",
        "船司": "示例船司",
        "费用名称": "海运费",
        "约号": "YH-001",
        "状态": "审核通过",
        "生效时间": "2026-01-01",
        "失效时间": "2026-01-31",
        "本次新增生效时间": "2026-01-15",
        "本次新增失效时间": "2026-02-15",
    }
    model["scenarios"][0]["action_summary"] = (
        "按【起运口岸】+【目的港】+【船司】+【费用名称】+【约号】查询已有记录，"
        "并对比【生效时间】+【失效时间】"
    )
    model["scenarios"][0]["expected_outcome"] = "系统禁止新增该记录"
    model_path = workspace / "good-business-model.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    run_json(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )

    draft = make_valid_draft(workspace)
    draft["cases"][0]["title"] = "五字段重叠时禁止新增"
    draft["cases"][0]["preconditions"] = ["已存在重叠的审核通过记录"]
    draft["cases"][0]["test_data"] = {"五字段": "same", "overlap": True}
    draft["cases"][0]["steps"][0]["action"] = "使用五字段查询已有记录"
    draft["cases"][0]["steps"][1]["action"] = "提交新增记录"
    draft["cases"][0]["steps"][1]["expected_results"] = [
        "命中五字段时系统拒绝新增"
    ]
    bad_draft_path = write_draft(workspace, draft)
    draft_result = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(bad_draft_path),
    )
    assert draft_result.returncode == 2
    draft_codes = {
        item["code"]
        for item in json.loads(
            (workspace / "validation.json").read_text(encoding="utf-8")
        )["errors"]
    }
    assert "case.term_not_in_source" in draft_codes
    assert "case.precondition_unbound" in draft_codes

    draft["cases"][0]["title"] = "存在时间重叠的审核通过记录时禁止新增"
    draft["cases"][0]["preconditions"] = [exact_precondition]
    draft["cases"][0]["test_data"] = {
        "起运口岸": "上海",
        "目的港": "鹿特丹",
        "船司": "示例船司",
        "费用名称": "海运费",
        "约号": "YH-001",
        "审核通过": True,
        "生效时间": "2026-01-01",
        "失效时间": "2026-01-31",
        "本次新增生效时间": "2026-01-15",
        "本次新增失效时间": "2026-02-15",
    }
    draft["cases"][0]["steps"][0]["action"] = (
        "准备【起运口岸】【目的港】【船司】【费用名称】【约号】与已有记录相同的新增数据"
    )
    draft["cases"][0]["steps"][0]["expected_results"] = ["新增数据填写完成"]
    draft["cases"][0]["steps"][1]["action"] = (
        "提交新增，系统按查询字段查找已有记录并对比【生效时间】【失效时间】"
    )
    draft["cases"][0]["steps"][1]["expected_results"] = [
        "系统禁止新增该记录"
    ]
    good_draft_path = write_draft(workspace, draft)
    submitted = run_json(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(good_draft_path),
    )
    assert submitted["ok"] is True


def test_skill_frontmatter_has_platform_metadata() -> None:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    frontmatter = text.split("---", 2)[1]
    for field in (
        "version",
        "display_name",
        "display_name_en",
        "description_zh",
        "description_en",
    ):
        assert f"{field}:" in frontmatter
    assert "version: 1.7.0" in frontmatter
    assert "display_name: 业务测试用例设计" in frontmatter
    assert "display_name: 需求分析" not in frontmatter


def test_business_headings_are_not_misclassified_as_metadata(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    requirement = tmp_path / "requirement.md"
    requirement.write_text(
        """# 版本管理

## 版本状态规则

版本处于待审核时不得发布。

## 背景介绍

本文说明版本管理背景。

## 版本变更记录

无。

## 变更记录

无。
""",
        encoding="utf-8",
    )
    rules = tmp_path / "rules.md"
    rules.write_text(
        """# 版本校验

## 版本发布条件

只有审核通过的版本才能发布。

## 附录

无。

## 修订历史记录

无。
""",
        encoding="utf-8",
    )
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    targets = json.loads(
        (workspace / "coverage-targets.json").read_text(encoding="utf-8")
    )["targets"]
    by_title = {item["title"]: item["include"] for item in targets}
    assert by_title["版本状态规则"] is True
    assert by_title["版本发布条件"] is True
    assert by_title["背景介绍"] is False
    assert by_title["版本变更记录"] is False
    assert by_title["变更记录"] is False
    assert by_title["附录"] is False
    assert by_title["修订历史记录"] is False

    metadata_only = tmp_path / "metadata-only"
    metadata_only.mkdir()
    requirement_only_meta = tmp_path / "meta-requirement.md"
    requirement_only_meta.write_text(
        "# 需求\n\n## 变更记录\n\n无。\n",
        encoding="utf-8",
    )
    rules_only_meta = tmp_path / "meta-rules.md"
    rules_only_meta.write_text(
        "# 规则\n\n## 附录\n\n无。\n",
        encoding="utf-8",
    )
    result = run_cli(
        "start",
        "--project",
        str(metadata_only),
        "--requirements",
        str(requirement_only_meta),
        "--rules",
        str(rules_only_meta),
    )
    assert result.returncode == 2
    assert "no active requirement or rule coverage targets were found" in result.stderr


def test_business_model_enforces_required_schema_fields(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    model = make_business_model(workspace)
    model["scenarios"][0]["title"] = 123
    for key in ("conditions", "outcomes", "exceptions"):
        model["rules"][0].pop(key, None)
    for key in ("preconditions", "business_data"):
        model["scenarios"][0].pop(key, None)
    model_path = workspace / "invalid-schema-model.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    result = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    assert result.returncode == 2
    codes = {
        item["code"]
        for item in json.loads(
            (workspace / "business-model.validation.json").read_text(encoding="utf-8")
        )["errors"]
    }
    assert "field.required" in codes
    assert "field.type" in codes
    assert "model.scenario_data_missing" in codes
    assert not (workspace / "business-model.json").exists()


def test_optional_schema_fields_reject_explicit_null(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    model = make_business_model(workspace)
    model["scope"]["in_scope"] = None
    model["rules"][0]["notes"] = None
    model["scenarios"][0]["assumptions"] = None
    model_path = workspace / "invalid-null-model.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    result = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    assert result.returncode == 2
    codes = {
        item["code"]
        for item in json.loads(
            (workspace / "business-model.validation.json").read_text(encoding="utf-8")
        )["errors"]
    }
    assert codes == {"field.type"}
    assert not (workspace / "business-model.json").exists()


def test_model_questions_are_carried_into_case_draft(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    model = make_business_model(workspace)
    model["questions"] = [
        {
            "text": "审核未通过后应展示什么提示？",
            "reason": "规则未定义具体提示文案",
            "impact": "影响预期结果",
            "target_ids": [
                model["rules"][0]["requirement_refs"][0],
                model["rules"][0]["rule_refs"][0],
            ],
        }
    ]
    model_path = workspace / "model-with-question.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    run_json(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    draft = make_valid_draft(workspace)
    draft["questions"] = []
    draft_path = write_draft(workspace, draft)
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))
    normalized = json.loads(
        (workspace / "case-draft.json").read_text(encoding="utf-8")
    )
    assert [item["text"] for item in normalized["questions"]] == [
        "审核未通过后应展示什么提示？"
    ]
    assert normalized["questions"][0]["question_key"].startswith("问题")
    assert normalized["questions"][0]["affected_case_titles"] == [
        "待审核合伙人不能进入签约"
    ]
    questions_md = (workspace / "questions.md").read_text(encoding="utf-8")
    assert "## 1. 审核未通过后应展示什么提示？" in questions_md
    assert "- 影响的用例：待审核合伙人不能进入签约" in questions_md
    assert "question_key" not in questions_md
    assert "REQ-" not in questions_md
    assert "BR-" not in questions_md


def test_questions_reject_english(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    model = make_business_model(workspace)
    model["questions"] = [
        {
            "text": "接口返回什么提示？",
            "reason": "规则未定义具体返回内容",
            "impact": "影响预期结果",
            "target_ids": [
                model["rules"][0]["requirement_refs"][0],
                model["rules"][0]["rule_refs"][0],
            ],
        }
    ]
    model_path = workspace / "model-with-english-question.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    run_json(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    model["questions"][0]["text"] = "API 返回什么提示？"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    rejected = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    assert rejected.returncode == 2
    errors = json.loads(
        (workspace / "business-model.validation.json").read_text(
            encoding="utf-8"
        )
    )["errors"]
    assert any(
        item["code"] == "question.english_not_allowed"
        for item in errors
    )


def test_invalid_submit_preserves_case_draft_and_xmind(
    tmp_path: Path,
) -> None:
    workspace = _prepare_draft_workspace(tmp_path)
    run_json("finish", "--workspace", str(workspace))
    prior_xmind = workspace / "test-cases.xmind"
    prior_xmind_bytes = prior_xmind.read_bytes()
    bad = make_valid_draft(workspace)
    bad["cases"][0]["title"] = ""
    bad_path = write_draft(workspace, bad)
    result = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(bad_path),
    )
    assert result.returncode == 2
    assert (workspace / "case-draft.json").is_file()
    assert prior_xmind.read_bytes() == prior_xmind_bytes
    finish = run_cli("finish", "--workspace", str(workspace))
    assert finish.returncode == 2
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["package_status"] == "invalid"


def test_full_field_list_can_use_count_grammar_and_paragraphs_stay_scoped(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project-a"
    project.mkdir()
    requirement = tmp_path / "requirement-a.md"
    requirement.write_text(
        "# 保存校验\n\n## 保存条件\n\n当字段A和字段B均填写时，记录可保存。\n",
        encoding="utf-8",
    )
    rules = tmp_path / "rules-a.md"
    rules.write_text(
        "# 保存规则\n\n## 必填条件\n\n当字段A和字段B均填写时，记录可保存。\n",
        encoding="utf-8",
    )
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    model = make_business_model(workspace)
    model["rules"][0]["statement"] = (
        "当字段A和字段B两个字段均填写时，记录可保存"
    )
    model_path = workspace / "model-full-fields.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    submitted = run_json(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    assert submitted["package_status"] == "model_ready"

    project_b = tmp_path / "project-b"
    project_b.mkdir()
    requirement_b = tmp_path / "requirement-b.md"
    requirement_b.write_text(
        "# 查重规则\n\n## 重叠校验\n\n以字段A和字段B查询，查到记录后有重叠则报错。\n\n"
        "另一条说明使用字段C和字段D，状态为“审核通过”。\n",
        encoding="utf-8",
    )
    rules_b = tmp_path / "rules-b.md"
    rules_b.write_text(
        "# 查重规则\n\n## 重叠校验\n\n以字段A和字段B查询，查到记录后有重叠则报错。\n\n"
        "另一条说明使用字段C和字段D，状态为“审核通过”。\n",
        encoding="utf-8",
    )
    started_b = start_workspace(project_b, requirement_b, rules_b)
    workspace_b = Path(started_b["workspace"])
    model_b = make_business_model(workspace_b)
    model_b["scenarios"][0]["preconditions"] = ["已存在重叠记录"]
    model_b_path = workspace_b / "model-paragraphs.json"
    model_b_path.write_text(
        json.dumps(model_b, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    failed_b = run_cli(
        "submit-model",
        "--workspace",
        str(workspace_b),
        "--input",
        str(model_b_path),
    )
    assert failed_b.returncode == 2
    validation_b = json.loads(
        (workspace_b / "business-model.validation.json").read_text(
            encoding="utf-8"
        )
    )
    assert any(
        item["code"] == "model.precondition_unbound"
        for item in validation_b["errors"]
    )
    model_b["scenarios"][0]["preconditions"] = [
        "已存在一条字段A和字段B相同且时间重叠的记录"
    ]
    model_b_path.write_text(
        json.dumps(model_b, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    submitted_b = run_json(
        "submit-model",
        "--workspace",
        str(workspace_b),
        "--input",
        str(model_b_path),
    )
    assert submitted_b["package_status"] == "model_ready"


def test_empty_leaf_heading_is_preserved_as_clarification_target(
    tmp_path: Path,
) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    requirement.write_text(
        """# 合伙人注册

## 注册申请

合伙人填写身份信息和联系方式后提交注册申请。

## 空需求标题

## 审核与签约

只有审核通过的合伙人才能进入签约流程。
""",
        encoding="utf-8",
    )
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    assert started["clarification_targets"] == 1
    targets = json.loads(
        (workspace / "coverage-targets.json").read_text(encoding="utf-8")
    )["targets"]
    empty = [item for item in targets if item["title"] == "空需求标题"]
    assert len(empty) == 1
    assert empty[0]["include"] is True
    assert empty[0]["requires_clarification"] is True
    assert empty[0]["text"] == ""
    assert not any(
        item["title"] == "合伙人注册" and item["text"] == ""
        for item in targets
    )

    model = make_business_model(workspace)
    model_path = workspace / "model-covers-empty.json"
    model_path.write_text(
        json.dumps(model, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    rejected = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    assert rejected.returncode == 2
    validation = json.loads(
        (workspace / "business-model.validation.json").read_text(
            encoding="utf-8"
        )
    )
    assert any(
        item["code"] == "model.clarification_target_covered"
        for item in validation["errors"]
    )


def test_final_xmind_is_not_overwritten_after_manual_edit(tmp_path: Path) -> None:
    workspace = _prepare_draft_workspace(tmp_path)
    run_json("finish", "--workspace", str(workspace))
    repeated = run_json("finish", "--workspace", str(workspace))
    assert repeated["package_status"] == "complete"
    xmind = workspace / "test-cases.xmind"
    content = _read_xmind_file(xmind)
    root = content[0]["rootTopic"]
    module_topic = _xmind_children(root)[0]
    case_topic = next(
        item
        for item in _xmind_children(module_topic)
        if str(item.get("title") or "").startswith("tc:")
    )
    case_topic["title"] = "tc:人工修改后的标题"
    _write_xmind_file(xmind, content)
    xmind_before = xmind.read_bytes()

    finish = run_cli("finish", "--workspace", str(workspace))
    assert finish.returncode == 2
    assert xmind.read_bytes() == xmind_before

    draft_path = write_draft(workspace, make_valid_draft(workspace))
    submit = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(draft_path),
    )
    assert submit.returncode == 2
    assert xmind.read_bytes() == xmind_before

    model_path = workspace / "model-resubmit.json"
    model_path.write_text(
        json.dumps(make_business_model(workspace), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    submit_model = run_cli(
        "submit-model",
        "--workspace",
        str(workspace),
        "--input",
        str(model_path),
    )
    assert submit_model.returncode == 2
    assert xmind.read_bytes() == xmind_before


def test_removed_case_fields_are_not_generated(
    tmp_path: Path,
) -> None:
    workspace = _prepare_draft_workspace(tmp_path)
    draft = json.loads(
        (workspace / "case-draft.json").read_text(encoding="utf-8")
    )
    quality = draft["cases"][0]["quality"]
    assert quality["compliance_score"] == 100.0
    assert quality["compliance_grade"] == "A"
    assert quality["hard_gates"]["traceability"] == "passed"
    assert "traceability" not in quality["components"]
    assert "semantic_status" not in quality
    assert "semantic_checks" not in quality
    case = draft["cases"][0]
    assert "objective" not in case
    assert "priority" not in case
    assert "risk" not in case
    assert all(
        "assertion_evidence" not in step
        for step in case["steps"]
    )
    summary = draft["quality_summary"]
    assert summary["average_compliance_score"] == 100.0
    assert "semantic_status_counts" not in summary


def test_decision_chain_requires_ordered_gate_trace_and_coverage(
    tmp_path: Path,
) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    model = make_business_model(workspace)
    active_ids = [
        item["target_id"]
        for item in json.loads(
            (workspace / "coverage-targets.json").read_text(encoding="utf-8")
        )["targets"]
        if item["include"]
    ]
    requirement_ids = [
        item["target_id"]
        for item in json.loads(
            (workspace / "coverage-targets.json").read_text(encoding="utf-8")
        )["targets"]
        if item["include"] and item["role"] == "requirement"
    ]
    rule_ids = [
        item["target_id"]
        for item in json.loads(
            (workspace / "coverage-targets.json").read_text(encoding="utf-8")
        )["targets"]
        if item["include"] and item["role"] == "rule"
    ]
    model["rules"].append(
        {
            "model_key": "approved_partner_can_sign",
            "title": "审核通过合伙人可以签约",
            "statement": "合伙人状态为审核通过时允许进入签约流程",
            "requirement_refs": requirement_ids,
            "rule_refs": rule_ids,
            "conditions": ["合伙人状态为审核通过"],
            "outcomes": ["允许进入签约流程"],
            "exceptions": [],
            "notes": "",
        }
    )
    pending_scenario = model["scenarios"][0]
    pending_scenario["target_ids"] = active_ids
    pending_scenario["gate_trace"] = [
        {"gate_key": "pending_status_gate", "result": "match"},
        {"gate_key": "approval_status_gate", "result": "not_evaluated"},
    ]
    approved_scenario = deepcopy(pending_scenario)
    approved_scenario.update(
        {
            "scenario_key": "approved_partner_can_sign",
            "title": "审核通过合伙人进入签约",
            "dimension": "positive",
            "preconditions": ["合伙人状态为审核通过"],
            "business_data": {"partner_status": "approved"},
            "action_summary": "审核通过合伙人进入签约流程",
            "expected_outcome": "允许进入签约流程",
            "gate_trace": [
                {"gate_key": "pending_status_gate", "result": "pass"},
                {"gate_key": "approval_status_gate", "result": "match"},
            ],
        }
    )
    model["scenarios"] = [pending_scenario, approved_scenario]
    for row in model["scenario_matrix"]:
        row["scenario_keys"] = []
        row["not_applicable_reason"] = "该维度不改变本规则的业务判定"
        if row["dimension"] == "negative":
            row["scenario_keys"] = ["pending_partner_cannot_sign"]
            row["not_applicable_reason"] = ""
        elif row["dimension"] == "positive":
            row["scenario_keys"] = ["approved_partner_can_sign"]
            row["not_applicable_reason"] = ""
    model["decision_chains"] = [
        {
            "chain_key": "partner_sign_gate_chain",
            "title": "合伙人签约资格判定链",
            "requirement_refs": requirement_ids,
            "rule_refs": rule_ids,
            "gates": [
                {
                    "gate_key": "pending_status_gate",
                    "order": 1,
                    "condition": "合伙人状态为待审核",
                    "outcome": "拒绝进入签约流程",
                    "rule_model_keys": ["pending_partner_sign_rule"],
                    "short_circuit_on_match": True,
                },
                {
                    "gate_key": "approval_status_gate",
                    "order": 2,
                    "condition": "合伙人状态为审核通过",
                    "outcome": "允许进入签约流程",
                    "rule_model_keys": ["approved_partner_can_sign"],
                    "short_circuit_on_match": False,
                },
            ],
        }
    ]
    model_path = workspace / "model-decision-chain.json"

    def submit(candidate: dict) -> subprocess.CompletedProcess[str]:
        model_path.write_text(
            json.dumps(candidate, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return run_cli(
            "submit-model",
            "--workspace",
            str(workspace),
            "--input",
            str(model_path),
        )

    accepted = submit(model)
    assert accepted.returncode == 0, accepted.stderr
    stored = json.loads(
        (workspace / "business-model.json").read_text(encoding="utf-8")
    )
    assert len(stored["decision_chains"]) == 1
    assert len(stored["decision_chains"][0]["gates"]) == 2
    assert stored["scenarios"][0]["gate_trace"][0]["result"] == "match"

    swallowed = deepcopy(model)
    swallowed["scenarios"][0]["gate_trace"][0]["result"] = "not_evaluated"
    swallowed_result = submit(swallowed)
    assert swallowed_result.returncode == 2
    errors = json.loads(
        (workspace / "business-model.validation.json").read_text(
            encoding="utf-8"
        )
    )["errors"]
    assert any(
        item["code"] == "model.decision_trace_short_circuit_invalid"
        for item in errors
    )

    missing_gate = deepcopy(model)
    missing_gate["scenarios"][1]["gate_trace"] = [
        {"gate_key": "pending_status_gate", "result": "match"},
        {"gate_key": "approval_status_gate", "result": "not_evaluated"},
    ]
    missing_result = submit(missing_gate)
    assert missing_result.returncode == 2
    errors = json.loads(
        (workspace / "business-model.validation.json").read_text(
            encoding="utf-8"
        )
    )["errors"]
    assert any(
        item["code"] == "model.decision_gate_uncovered" for item in errors
    )


def test_knowledge_base_is_versioned_context_not_coverage_target(
    tmp_path: Path,
) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    knowledge_base = tmp_path / "knowledge-base"
    nested = knowledge_base / "services"
    nested.mkdir(parents=True)
    service_doc = nested / "partner-service.md"
    service_doc.write_text(
        "# 合伙人服务\n\n合伙人状态由注册域维护。\n",
        encoding="utf-8",
    )
    (knowledge_base / "catalog.md").write_text(
        "# 服务目录\n\n合作伙伴服务负责审核与签约。\n",
        encoding="utf-8",
    )

    started = start_workspace(
        project,
        requirement,
        rules,
        knowledge_base=knowledge_base,
    )
    workspace = Path(started["workspace"])
    context = json.loads(
        (workspace / "context.json").read_text(encoding="utf-8")
    )
    knowledge_documents = [
        item
        for item in context["documents"]
        if item["role"] == "knowledge_base"
    ]
    assert len(knowledge_documents) == 2
    assert any(
        "合伙人状态由注册域维护" in item["text"]
        for item in knowledge_documents
    )
    targets = json.loads(
        (workspace / "coverage-targets.json").read_text(encoding="utf-8")
    )["targets"]
    assert all(
        item["role"] in {"requirement", "rule"} for item in targets
    )
    model_context = json.loads(
        (workspace / "business-model-context.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(model_context["knowledge_base_documents"]) == 2
    prompt = (workspace / "business-model.prompt.md").read_text(
        encoding="utf-8"
    )
    assert "知识库仅用于理解业务" in prompt
    submitted = submit_business_model(workspace)
    assert submitted["package_status"] == "model_ready"
    case_context = json.loads(
        (workspace / "case-design-context.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(case_context["knowledge_base_documents"]) == 2

    reused = start_workspace(
        project,
        requirement,
        rules,
        knowledge_base=knowledge_base,
    )
    assert reused["reused"] is True
    service_doc.write_text(
        "# 合伙人服务\n\n合伙人状态由注册域维护，审核结果由风控域回写。\n",
        encoding="utf-8",
    )
    changed = start_workspace(
        project,
        requirement,
        rules,
        knowledge_base=knowledge_base,
    )
    assert changed["created"] is True
    assert changed["version"] == 2
    assert changed["context_id"] != started["context_id"]
