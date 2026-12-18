from __future__ import annotations

import csv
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


def read_csv_table(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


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
                "objective": "验证未通过审核时签约入口被业务规则拦截",
                "scenario_keys": ["pending_partner_cannot_sign"],
                "scenario_type": "negative",
                "priority": "P0",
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
                "risk": "高：错误放行会造成不合规签约",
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


def test_submit_finish_and_apply_human_review(tmp_path: Path) -> None:
    project, requirement, rules, technical = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules, technical)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace, include_technical=True)
    path = write_draft(workspace, draft)

    submitted = run_json("submit", "--workspace", str(workspace), "--input", str(path))
    assert submitted["ok"] is True
    assert submitted["case_count"] == 1
    assert (workspace / "coverage.md").is_file()
    assert (workspace / "version-comparison.json").is_file()

    review_ready = run_json("finish", "--workspace", str(workspace))
    assert review_ready["package_status"] == "awaiting_review"
    draft_document = (workspace / "test-cases.draft.md").read_text(encoding="utf-8")
    assert "{{" not in draft_document
    review_path = workspace / "test-cases.review.csv"
    rows = list(csv.DictReader(review_path.read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 1
    rows[0]["decision"] = "approve"
    rows[0]["reviewer"] = "alice"
    rows[0]["comment"] = "业务预期明确"
    with review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    final = run_json(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(review_path),
        "--reviewer",
        "alice",
    )
    assert final["package_status"] == "reviewed"
    document = (workspace / "test-cases.md").read_text(encoding="utf-8")
    assert "{{" not in document
    assert "BTC-001" in document
    assert "approved" in document
    assert "来源场景" in document
    assert "操作步骤与预期" in document
    assert "业务预期明确" in document
    log = json.loads((workspace / "review-log.json").read_text(encoding="utf-8"))
    assert log["cases"][0]["review"]["reviewer"] == "alice"
    metrics = json.loads(
        (workspace / "review-metrics.json").read_text(encoding="utf-8")
    )
    assert metrics["adoption_rate"] == 1.0
    assert metrics["adoption_target"] == 0.9
    assert metrics["target_met"] is True


def test_import_csv_matches_uploaded_template_and_maps_fields(
    tmp_path: Path,
) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace)
    draft["cases"][0].update(
        {
            "directory": "合伙人/审核",
            "owner": "alice",
            "work_item_refs": ["CRM-123"],
            "tags": ["签约", "权限"],
            "call_entry": "POST /partner/sign",
            "automation_class": "PartnerSignTest",
            "automation_method": "pendingCannotSign",
            "postconditions": ["合伙人状态保持待审核"],
        }
    )
    fallback = deepcopy(draft["cases"][0])
    fallback["case_key"] = "pending_partner_can_retry"
    fallback["title"] = "待审核合伙人可以查看审核状态"
    for key in (
        "directory",
        "owner",
        "work_item_refs",
        "tags",
        "call_entry",
        "automation_class",
        "automation_method",
        "postconditions",
    ):
        fallback.pop(key, None)
    fallback["steps"][-1]["expected_results"] = ["页面展示当前审核状态"]
    draft["cases"].append(fallback)
    draft_path = write_draft(workspace, draft)
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))

    review_ready = run_json("finish", "--workspace", str(workspace))
    csv_path = workspace / "test-cases.draft.csv"
    assert review_ready["draft_csv"] == str(csv_path)
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")
    fieldnames, rows = read_csv_table(csv_path)
    expected_header = [
        "标题",
        "目录",
        "负责人",
        "前置条件",
        "步骤描述",
        "预期结果",
        "关联工作项",
        "优先级",
        "类型",
        "标签",
        "调用入口",
        "自动化类名",
        "自动化方法名",
    ]
    assert fieldnames == expected_header
    template_header = (
        SKILL_ROOT / "templates" / "test-cases.csv"
    ).read_text(encoding="utf-8-sig").strip()
    assert template_header == ",".join(expected_header)
    assert len(rows) == 2

    explicit = next(row for row in rows if row["标题"] == "待审核合伙人不能进入签约")
    assert explicit["目录"] == "合伙人/审核"
    assert explicit["负责人"] == "alice"
    assert explicit["前置条件"] == "1. 合伙人状态为待审核"
    assert explicit["步骤描述"] == (
        "1. 使用待审核合伙人账号登录\n"
        "2. 尝试进入签约流程"
    )
    assert explicit["预期结果"] == (
        "1. 成功进入待审核合伙人首页\n"
        "2. 系统拒绝进入签约流程；合伙人保持在待审核状态\n"
        "后置条件：合伙人状态保持待审核"
    )
    assert explicit["关联工作项"] == "CRM-123"
    assert explicit["优先级"] == "P0"
    assert explicit["类型"] == "negative"
    assert explicit["标签"] == "签约; 权限"
    assert explicit["调用入口"] == "POST /partner/sign"
    assert explicit["自动化类名"] == "PartnerSignTest"
    assert explicit["自动化方法名"] == "pendingCannotSign"

    fallback_row = next(
        row for row in rows if row["标题"] == "待审核合伙人可以查看审核状态"
    )
    assert fallback_row["目录"] == "合伙人注册"
    assert fallback_row["负责人"] == ""
    assert "REQ-" in fallback_row["关联工作项"]
    assert "BR-" in fallback_row["关联工作项"]
    assert fallback_row["标签"] == (
        "pending_partner_can_retry; pending_partner_cannot_sign; 合伙人; Web"
    )
    assert fallback_row["调用入口"] == ""
    assert fallback_row["自动化类名"] == ""
    assert fallback_row["自动化方法名"] == ""


def test_final_import_csv_contains_only_approved_cases(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace)
    rejected = deepcopy(draft["cases"][0])
    rejected["case_key"] = "pending_partner_sign_rejected"
    rejected["title"] = "待审核合伙人签约路径重复用例"
    rejected["steps"][-1]["expected_results"] = ["系统展示不可签约提示"]
    draft["cases"].append(rejected)
    draft_path = write_draft(workspace, draft)
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))
    run_json("finish", "--workspace", str(workspace))

    review_path = workspace / "test-cases.review.csv"
    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        review_rows = list(reader)
        review_fields = list(reader.fieldnames or [])
    for row in review_rows:
        row["reviewer"] = "alice"
        if row["case_key"] == "pending_partner_cannot_sign":
            row["decision"] = "approve"
        else:
            row["decision"] = "reject"
            row["decision_reason"] = "duplicate_case"
    with review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=review_fields)
        writer.writeheader()
        writer.writerows(review_rows)

    final = run_json(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(review_path),
        "--reviewer",
        "alice",
    )
    final_csv = workspace / "test-cases.csv"
    assert final["package_status"] == "reviewed"
    assert final["document_csv"] == str(final_csv)
    _, final_rows = read_csv_table(final_csv)
    assert [row["标题"] for row in final_rows] == ["待审核合伙人不能进入签约"]
    _, draft_rows = read_csv_table(workspace / "test-cases.draft.csv")
    assert len(draft_rows) == 2
    assert "待审核合伙人签约路径重复用例" in (
        workspace / "test-cases.md"
    ).read_text(encoding="utf-8")


def test_quality_score_and_semantic_dedup_are_reported(tmp_path: Path) -> None:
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
    assert all(0 <= case["quality"]["score"] <= 100 for case in normalized["cases"])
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
    review_ready = run_json("finish", "--workspace", str(workspace))
    assert review_ready["package_status"] == "awaiting_review"
    header = (workspace / "test-cases.review.csv").read_text(
        encoding="utf-8"
    ).splitlines()[0]
    assert "quality_score" in header
    assert "decision_reason" in header
    assert "semantic_group" in header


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


def test_defer_keeps_review_incomplete(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace)
    path = write_draft(workspace, draft)
    run_json("submit", "--workspace", str(workspace), "--input", str(path))
    run_json("finish", "--workspace", str(workspace))
    review_path = workspace / "test-cases.review.csv"
    rows = list(csv.DictReader(review_path.read_text(encoding="utf-8").splitlines()))
    rows[0]["decision"] = "defer"
    rows[0]["decision_reason"] = "requirement_ambiguous"
    rows[0]["reviewer"] = "bob"
    rows[0]["comment"] = "待产品确认"
    with review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    final = run_json(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(review_path),
    )
    assert final["package_status"] == "reviewed_incomplete"
    assert final["pending_or_deferred"] == ["pending_partner_cannot_sign"]
    metrics = json.loads(
        (workspace / "review-metrics.json").read_text(encoding="utf-8")
    )
    assert metrics["decision_reason_counts"] == {"requirement_ambiguous": 1}


def test_modify_decision_requires_structured_reason(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace)
    path = write_draft(workspace, draft)
    run_json("submit", "--workspace", str(workspace), "--input", str(path))
    run_json("finish", "--workspace", str(workspace))
    review_path = workspace / "test-cases.review.csv"
    rows = list(csv.DictReader(review_path.read_text(encoding="utf-8").splitlines()))
    rows[0]["decision"] = "modify"
    rows[0]["decision_reason"] = ""
    rows[0]["reviewer"] = "alice"
    with review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(review_path),
    )
    assert result.returncode == 2
    errors = json.loads(
        (workspace / "review-validation.json").read_text(encoding="utf-8")
    )["errors"]
    assert any(item["code"] == "review.reason_missing" for item in errors)


def test_review_feedback_and_adoption_rates_flow_to_next_iteration(
    tmp_path: Path,
) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft = make_valid_draft(workspace)
    path = write_draft(workspace, draft)
    run_json("submit", "--workspace", str(workspace), "--input", str(path))
    run_json("finish", "--workspace", str(workspace))
    review_path = workspace / "test-cases.review.csv"
    rows = list(csv.DictReader(review_path.read_text(encoding="utf-8").splitlines()))
    rows[0]["decision"] = "modify"
    rows[0]["decision_reason"] = "expected_result_unclear"
    rows[0]["reviewer"] = "alice"
    rows[0]["comment"] = "第二步预期不够可观察"
    with review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    first = run_json(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(review_path),
    )
    assert first["package_status"] == "reviewed"
    first_metrics = json.loads(
        (workspace / "review-metrics.json").read_text(encoding="utf-8")
    )
    assert first_metrics["first_pass_adoption_rate"] == 0.0
    assert first_metrics["final_adoption_rate"] == 0.0

    rows[0]["decision"] = "approve"
    rows[0]["decision_reason"] = ""
    rows[0]["comment"] = "修改后采用"
    with review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    second = run_json(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(review_path),
    )
    assert second["package_status"] == "reviewed"
    second_metrics = json.loads(
        (workspace / "review-metrics.json").read_text(encoding="utf-8")
    )
    assert second_metrics["first_pass_adoption_rate"] == 0.0
    assert second_metrics["final_adoption_rate"] == 1.0
    assert second_metrics["decision_reason_counts"]["expected_result_unclear"] == 1
    feedback = json.loads(
        (workspace / "review-feedback.json").read_text(encoding="utf-8")
    )
    assert feedback["approved_examples"][0]["case_key"] == "pending_partner_cannot_sign"
    assert feedback["reason_feedback"][0]["reason"] == "expected_result_unclear"


def test_changed_version_requires_re_review(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    first_started = start_workspace(project, requirement, rules)
    first_workspace = Path(first_started["workspace"])
    submit_business_model(first_workspace)
    first_draft_path = write_draft(first_workspace, make_valid_draft(first_workspace))
    run_json(
        "submit",
        "--workspace",
        str(first_workspace),
        "--input",
        str(first_draft_path),
    )
    run_json("finish", "--workspace", str(first_workspace))
    review_path = first_workspace / "test-cases.review.csv"
    rows = list(csv.DictReader(review_path.read_text(encoding="utf-8").splitlines()))
    rows[0]["decision"] = "approve"
    rows[0]["reviewer"] = "alice"
    with review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    run_json(
        "finish",
        "--workspace",
        str(first_workspace),
        "--review",
        str(review_path),
    )

    requirement.write_text(
        requirement.read_text(encoding="utf-8")
        + "\n## 审核结果通知\n\n审核通过后向合伙人发送通知。\n",
        encoding="utf-8",
    )
    second_started = start_workspace(project, requirement, rules)
    second_workspace = Path(second_started["workspace"])
    feedback = json.loads(
        (second_workspace / "feedback-context.json").read_text(encoding="utf-8")
    )
    assert feedback["source_context_id"] == first_started["context_id"]
    assert feedback["approved_examples"]
    submit_business_model(second_workspace)
    second_draft_path = write_draft(
        second_workspace, make_valid_draft(second_workspace)
    )
    run_json(
        "submit",
        "--workspace",
        str(second_workspace),
        "--input",
        str(second_draft_path),
    )
    comparison = json.loads(
        (second_workspace / "version-comparison.json").read_text(encoding="utf-8")
    )
    assert comparison["parent_context_id"] == first_started["context_id"]
    assert comparison["review_required_case_keys"] == ["pending_partner_cannot_sign"]
    changed = comparison["changed"]
    assert changed[0]["previous_review"]["status"] == "approved"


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


def test_review_csv_template_matches_generated_header(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft_path = write_draft(workspace, make_valid_draft(workspace))
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))
    run_json("finish", "--workspace", str(workspace))
    template_header = (
        SKILL_ROOT / "templates" / "review.csv"
    ).read_text(encoding="utf-8").strip()
    generated_header = (workspace / "test-cases.review.csv").read_text(
        encoding="utf-8"
    ).splitlines()[0]
    assert template_header == generated_header


def test_accepted_is_rejected_as_decision_reason(tmp_path: Path) -> None:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft_path = write_draft(workspace, make_valid_draft(workspace))
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))
    run_json("finish", "--workspace", str(workspace))
    review_path = workspace / "test-cases.review.csv"
    rows = list(csv.DictReader(review_path.read_text(encoding="utf-8").splitlines()))
    rows[0]["decision"] = "approve"
    rows[0]["decision_reason"] = "accepted"
    rows[0]["reviewer"] = "alice"
    with review_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(review_path),
    )
    assert result.returncode == 2
    errors = json.loads(
        (workspace / "review-validation.json").read_text(encoding="utf-8")
    )["errors"]
    assert any(item["code"] == "review.reason_invalid" for item in errors)


def test_install_copies_skill_and_rejects_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "skills"
    installed = run_json("install", "--target", str(target))
    assert installed["installed"] is True
    destination = target / "business-test-case-design"
    assert (destination / "SKILL.md").is_file()
    assert (destination / "scripts" / "case_skill.py").is_file()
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


def _find_case_topic(root: dict, display_id: str) -> dict:
    for topic in _xmind_children(root):
        if str(topic.get("title") or "").startswith(display_id):
            return topic
    raise AssertionError(f"case topic not found: {display_id}")


def _find_review_topic(case_topic: dict) -> dict:
    for topic in _xmind_children(case_topic):
        if topic.get("title") == "审核":
            return topic
    raise AssertionError("review topic not found")


def _set_review_value(review_topic: dict, key: str, value: str) -> None:
    for topic in _xmind_children(review_topic):
        if str(topic.get("title") or "").startswith(f"{key}:"):
            topic["title"] = f"{key}: {value}"
            return
    raise AssertionError(f"review key not found: {key}")


def _read_xmind_file(path: Path) -> list[dict]:
    with zipfile.ZipFile(path) as archive:
        return json.loads(archive.read("content.json").decode("utf-8"))


def _write_xmind_file(path: Path, content: list[dict]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", json.dumps(content, ensure_ascii=False))
        archive.writestr("metadata.json", "{}")
        archive.writestr("manifest.json", "{}")


def _prepare_review_workspace(tmp_path: Path) -> Path:
    project, requirement, rules, _ = write_sources(tmp_path)
    started = start_workspace(project, requirement, rules)
    workspace = Path(started["workspace"])
    submit_business_model(workspace)
    draft_path = write_draft(workspace, make_valid_draft(workspace))
    run_json("submit", "--workspace", str(workspace), "--input", str(draft_path))
    return workspace


def test_finish_generates_xmind_review_and_final_roundtrip(tmp_path: Path) -> None:
    workspace = _prepare_review_workspace(tmp_path)
    review_ready = run_json("finish", "--workspace", str(workspace))
    assert review_ready["package_status"] == "awaiting_review"
    review_xmind = workspace / "test-cases.review.xmind"
    assert review_xmind.is_file()
    assert review_ready["review_xmind"] == str(review_xmind)
    content = _read_xmind_file(review_xmind)
    root = content[0]["rootTopic"]
    review_topic = _find_review_topic(_find_case_topic(root, "BTC-001"))
    review_titles = [topic["title"] for topic in _xmind_children(review_topic)]
    assert "decision: " in review_titles
    assert "decision_reason: " in review_titles
    assert "reviewer: " in review_titles
    assert "comment: " in review_titles

    _set_review_value(review_topic, "decision", "approve")
    _set_review_value(review_topic, "reviewer", "alice")
    _set_review_value(review_topic, "comment", "业务预期明确")
    edited = workspace / "review-edited.xmind"
    _write_xmind_file(edited, content)

    final = run_json(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(edited),
    )
    assert final["package_status"] == "reviewed"
    final_xmind = workspace / "test-cases.xmind"
    assert final_xmind.is_file()
    assert final["document_xmind"] == str(final_xmind)
    final_root = _read_xmind_file(final_xmind)[0]["rootTopic"]
    final_case = _find_case_topic(final_root, "BTC-001")
    assert "审核:approved" in (final_case.get("labels") or [])
    final_review = _find_review_topic(final_case)
    review_values = {topic["title"] for topic in _xmind_children(final_review)}
    assert "decision: approve" in review_values
    assert "reviewer: alice" in review_values
    log = json.loads((workspace / "review-log.json").read_text(encoding="utf-8"))
    assert log["cases"][0]["review"]["decision"] == "approve"
    assert log["review_file"].endswith("review-edited.xmind")


def test_xmind_review_requires_reason_for_modify(tmp_path: Path) -> None:
    workspace = _prepare_review_workspace(tmp_path)
    run_json("finish", "--workspace", str(workspace))
    content = _read_xmind_file(workspace / "test-cases.review.xmind")
    root = content[0]["rootTopic"]
    review_topic = _find_review_topic(_find_case_topic(root, "BTC-001"))
    _set_review_value(review_topic, "decision", "modify")
    _set_review_value(review_topic, "reviewer", "alice")
    edited = workspace / "review-invalid.xmind"
    _write_xmind_file(edited, content)
    result = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        "--review",
        str(edited),
    )
    assert result.returncode == 2
    errors = json.loads(
        (workspace / "review-validation.json").read_text(encoding="utf-8")
    )["errors"]
    assert any(item["code"] == "review.reason_missing" for item in errors)
