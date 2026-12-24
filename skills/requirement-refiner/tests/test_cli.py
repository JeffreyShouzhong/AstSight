from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import threading
import xml.etree.ElementTree as ET
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
CLI = SKILL_ROOT / "scripts" / "rules_skill.py"


def load_cli_module():
    spec = importlib.util.spec_from_file_location("rule_analysis_skill_test_module", CLI)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=cwd or SKILL_ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def finish_consistency(
    installed_cli: Path,
    workspace: Path,
    tmp_path: Path,
) -> None:
    prepare = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "prepare-consistency",
            "--workspace",
            str(workspace),
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert prepare.returncode == 0, prepare.stderr
    source = json.loads(
        (workspace / "consistency.input.json").read_text(encoding="utf-8")
    )
    assert all("source" not in rule for rule in source["rules"])
    serialized_input = json.dumps(source, ensure_ascii=False)
    assert "quote" not in serialized_input
    assert "http://" not in serialized_input
    assert "https://" not in serialized_input
    rule_ids = [rule["rule_id"] for rule in source["rules"]]
    dimensions = [
        "field",
        "entity",
        "action",
        "metric",
        "premise_chain",
        "caliber_chain",
    ]
    if len(rule_ids) >= 8:
        group_count = max(8, (len(rule_ids) + 9) // 10)
        groups = [
            {
                "key": f"fixture-{index + 1:02d}",
                "dimension": dimensions[index % len(dimensions)],
                "rule_ids": rule_ids,
                "relations_checked": [
                    "mutual_exclusion",
                    "redundancy",
                    "gap",
                    "mismatch",
                ],
                "conclusion": "clean",
                "note": "固定夹具分组。",
            }
            for index in range(group_count)
        ]
        summary = (
            "固定夹具扫描；field、entity、action、metric、"
            "premise_chain、caliber_chain 六个维度均已覆盖。"
        )
    else:
        groups = []
        summary = (
            "固定夹具扫描；field、entity、action、metric、"
            "premise_chain、caliber_chain 六个维度均无成组关系；"
            f"孤立规则：{','.join(rule_ids)}。"
        )
    scan = {
        "schema_version": 1,
        "context_id": source["context_id"],
        "summary": summary,
        "groups": groups,
        "conflicts": [],
        "questions": [],
    }
    scan_path = tmp_path / f"{workspace.name}-consistency.json"
    scan_path.write_text(
        json.dumps(scan, ensure_ascii=False),
        encoding="utf-8",
    )
    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "submit",
            "--workspace",
            str(workspace),
            "--input",
            str(scan_path),
            "--kind",
            "consistency",
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest.returncode == 0, ingest.stderr


def test_duplicate_explicit_rule_ids_are_rejected() -> None:
    module = load_cli_module()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": "订单金额必须大于 10。订单金额必须小于 100。",
                    }
                ],
            }
        ],
    }
    rules = [
        {
            "rule_id": "BR-01",
            "text": "订单金额必须大于 10。",
            "source": {
                "doc": "doc.md",
                "section": "规则",
                "quote": "订单金额必须大于 10。",
                "kind": "explicit",
            },
        },
        {
            "rule_id": "BR-01",
            "text": "订单金额必须小于 100。",
            "source": {
                "doc": "doc.md",
                "section": "规则",
                "quote": "订单金额必须小于 100。",
                "kind": "explicit",
            },
        },
    ]

    _, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": rules,
            "questions": [],
            "gaps": [],
            "conflicts": [],
        },
        context,
    )

    assert "rules[1].rule_id is duplicated: BR-01" in errors


def test_xlsx_reader_supports_shared_strings(tmp_path: Path) -> None:
    module = load_cli_module()
    workbook_path = tmp_path / "shared-strings.xlsx"
    with zipfile.ZipFile(workbook_path, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Questions" sheetId="1" r:id="rId1"/></sheets>'
                "</workbook>"
            ),
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                'Target="worksheets/sheet1.xml"/>'
                "</Relationships>"
            ),
        )
        archive.writestr(
            "xl/sharedStrings.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                "<si><t>id</t></si><si><t>answer</t></si>"
                "<si><t>Q-01</t></si><si><t>金额包含运费。</t></si>"
                "</sst>"
            ),
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1">'
                '<c r="A1" t="s"><v>0</v></c>'
                '<c r="B1" t="s"><v>1</v></c>'
                '</row><row r="2">'
                '<c r="A2" t="s"><v>2</v></c>'
                '<c r="B2" t="s"><v>3</v></c>'
                "</row></sheetData></worksheet>"
            ),
        )

    rows = module._read_xlsx_rows(workbook_path)
    assert rows == [
        ["id", "answer"],
        ["Q-01", "金额包含运费。"],
    ]


def test_consistency_validation_enforces_group_coverage_and_output_contract() -> None:
    module = load_cli_module()
    source = {
        "context_id": "context-01",
        "rules": [
            {"rule_id": "BR-01", "text": "规则一"},
            {"rule_id": "BR-02", "text": "规则二"},
        ],
    }
    valid = {
        "schema_version": 1,
        "context_id": "context-01",
        "summary": (
            "field 已分组；entity/action/metric/premise_chain/caliber_chain "
            "均已说明无额外关系；覆盖 BR-01、BR-02。"
        ),
        "groups": [
            {
                "key": "order.status",
                "dimension": "field",
                "rule_ids": ["BR-01", "BR-02"],
                "relations_checked": [
                    "mutual_exclusion",
                    "redundancy",
                    "gap",
                    "mismatch",
                ],
                "conclusion": "clean",
                "note": "两条规则一致。",
            }
        ],
        "conflicts": [],
        "questions": [],
    }
    assert module._validate_consistency(valid, source) == []
    for dimension in ("premise_chain", "caliber_chain"):
        extended = json.loads(json.dumps(valid, ensure_ascii=False))
        extended["groups"][0]["dimension"] = dimension
        assert module._validate_consistency(extended, source) == []

    explained = json.loads(json.dumps(valid, ensure_ascii=False))
    explained["summary"] = (
        "BR-01 与 BR-02 均为孤立规则；field、entity、action、metric、"
        "premise_chain、caliber_chain 六个维度均无成组关系。"
    )
    explained["groups"] = []
    assert module._validate_consistency(explained, source) == []

    invalid = json.loads(json.dumps(valid, ensure_ascii=False))
    invalid["summary"] = (
        "field/entity/action/metric/premise_chain/caliber_chain "
        "已说明；仅覆盖 BR-01。"
    )
    invalid["groups"] = [
        {
            "key": "broken.group",
            "dimension": "api",
            "rule_ids": ["BR-01", "BR-99"],
            "relations_checked": ["gap"],
            "conclusion": "maybe",
        }
    ]
    invalid["conflicts"] = [
        {
            "topic": "错误冲突夹具",
            "kind": "not-a-kind",
            "severity": "not-a-severity",
            "rule_ids": ["BR-01"],
        }
    ]
    invalid["questions"] = [
        {
            "id": "Q-01",
            "text": "未知规则引用",
            "related_rule_ids": ["BR-99"],
        }
    ]

    errors = module._validate_consistency(invalid, source)
    assert "groups[0].dimension is unsupported: 'api'" in errors
    assert (
        "groups[0].relations_checked is missing: mismatch, mutual_exclusion, redundancy"
        in errors
    )
    assert "groups[0].conclusion is unsupported: 'maybe'" in errors
    assert "groups[0] has unknown rule ids: ['BR-99']" in errors
    assert "groups do not cover all input rule ids: BR-02" in errors
    assert "conflicts[0].kind is unsupported: 'not-a-kind'" in errors
    assert "conflicts[0].severity is unsupported: 'not-a-severity'" in errors
    assert "conflicts[0] must reference at least two rules" in errors
    assert "questions[0] references unknown rule ids: ['BR-99']" in errors


def test_framework_conflicts_parse_units_and_warn_on_incomparable_values() -> None:
    module = load_cli_module()

    def rule(rule_id: str, operator: str, value: str) -> dict:
        return {
            "rule_id": rule_id,
            "text": "金额约束",
            "source": {"doc": "doc.md", "section": "金额", "quote": "金额"},
            "constraints": [
                {
                    "field": "amount",
                    "operator": operator,
                    "values": [value],
                    "condition": "",
                    "error_code": "",
                    "exhaustive": None,
                }
            ],
        }

    evidence = [
        {"rule_id": "BR-01", "rule_key": "k1"},
        {"rule_id": "BR-02", "rule_key": "k2"},
    ]
    conflicts, warnings = module._framework_conflicts(
        [rule("BR-01", "min", "100元"), rule("BR-02", "max", "50元")],
        evidence,
    )
    assert len(conflicts) == 1
    assert "100元" in conflicts[0]["reason"]
    assert warnings == []

    conflicts, warnings = module._framework_conflicts(
        [rule("BR-01", "min", "1,000"), rule("BR-02", "max", "500")],
        evidence,
    )
    assert len(conflicts) == 1
    assert "1,000" in conflicts[0]["reason"]
    assert warnings == []

    conflicts, warnings = module._framework_conflicts(
        [rule("BR-01", "min", "100元"), rule("BR-02", "max", "50分")],
        evidence,
    )
    assert conflicts == []
    assert any("incompatible units" in item for item in warnings)

    conflicts, warnings = module._framework_conflicts(
        [rule("BR-01", "min", "X/x"), rule("BR-02", "max", "50")],
        evidence,
    )
    assert conflicts == []
    assert any("non-numeric min/max values" in item for item in warnings)


def test_installed_skill_can_initialize_analysis_workspace(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"

    result = run_cli("install", "--target", str(install_root))
    assert result.returncode == 0, result.stderr

    installed = install_root / "requirement-refiner"
    installed_cli = installed / "scripts" / "rules_skill.py"
    assert (installed / "SKILL.md").is_file()
    assert installed_cli.is_file()
    assert not (installed / ".github").exists()

    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            "https://example.test/requirements",
            "--analysis-id",
            "analysis-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr

    manifest_path = project / ".requirement-rules" / "runs" / "analysis-01" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["analysis_id"] == "analysis-01"
    assert manifest["input"] == "https://example.test/requirements"
    assert manifest["package_status"] == "incomplete"
    assert manifest["stages"]["collect"]["status"] == "pending"
    assert manifest["stages"]["finalize"]["status"] == "pending"


def test_status_and_resume_recognize_existing_workspace(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr

    installed_cli = install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            "https://example.test/resume",
            "--analysis-id",
            "resume-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr

    workspace = project / ".requirement-rules" / "runs" / "resume-01"
    status = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "status",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert status.returncode == 0, status.stderr
    status_payload = json.loads(status.stdout)
    assert status_payload["analysis_id"] == "resume-01"
    assert status_payload["package_status"] == "incomplete"
    assert status_payload["next_stage"] == "collect"

    resume = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "resume",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert resume.returncode == 0, resume.stderr
    resume_payload = json.loads(resume.stdout)
    assert resume_payload["analysis_id"] == "resume-01"
    assert resume_payload["next_stage"] == "collect"
    assert resume_payload["resumed"] is True


def test_markdown_url_produces_rule_analysis_review_package(tmp_path: Path) -> None:
    requirement = """# 订单需求

## 商品数量

商品数量 qty 必须为 1–99 的整数。
"""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = requirement.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/requirements"

    try:
        install_root = tmp_path / "agent-skills"
        project = tmp_path / "project"
        install = run_cli("install", "--target", str(install_root))
        assert install.returncode == 0, install.stderr
        installed_cli = (
            install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
        )

        init = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "init",
                "--project",
                str(project),
                "--input",
                url,
                "--analysis-id",
                "markdown-01",
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert init.returncode == 0, init.stderr
        workspace = project / ".requirement-rules" / "runs" / "markdown-01"

        collect = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "collect",
                "--workspace",
                str(workspace),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert collect.returncode == 0, collect.stderr

        context = json.loads(
            (workspace / "context.json").read_text(encoding="utf-8")
        )
        document = context["documents"][0]
        section = document["sections"][0]
        draft = {
            "schema_version": 1,
            "context_id": context["context_id"],
            "summary": "包含一条商品数量约束。",
            "rules": [
                {
                    "rule_id": "BR-01",
                    "text": "商品数量 qty 必须在 1–99 之间。",
                    "type": "business_constraint",
                    "entities": ["订单"],
                    "fields": ["qty"],
                    "constraints": [
                        {
                            "field": "qty",
                            "operator": "between",
                            "values": ["1", "99"],
                            "condition": "",
                            "error_code": "",
                            "exhaustive": None,
                        }
                    ],
                    "relations": [],
                    "source": {
                        "doc": document["doc"],
                        "section": section["path"],
                        "quote": "商品数量 qty 必须为 1–99 的整数。",
                        "kind": "explicit",
                    },
                    "authority": "A",
                    "impact": "P1-功能",
                    "priority": "P1",
                    "reasoning": "",
                }
            ],
            "questions": [],
            "gaps": [],
            "conflicts": [],
        }
        draft_path = tmp_path / "rule-analysis.json"
        draft_path.write_text(
            json.dumps(draft, ensure_ascii=False),
            encoding="utf-8",
        )

        ingest = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "ingest-rules",
                "--workspace",
                str(workspace),
                "--input",
                str(draft_path),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert ingest.returncode == 0, ingest.stderr
        assert (workspace / "consistency.input.json").is_file()

        finish_consistency(installed_cli, workspace, tmp_path)
        finalize = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "finalize",
                "--workspace",
                str(workspace),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert finalize.returncode == 0, finalize.stderr

        main_draft = json.loads(
            (workspace / "规则草稿.json").read_text(encoding="utf-8")
        )
        review = (workspace / "规则草稿.md").read_text(encoding="utf-8")
        manifest = json.loads(
            (workspace / "manifest.json").read_text(encoding="utf-8")
        )
        assert main_draft["rules"][0]["rule_id"] == "BR-01"
        assert "商品数量 qty" in review
        assert "商品数量 qty 必须为 1–99 的整数。" in review
        assert manifest["package_status"] == "complete"
        assert manifest["stages"]["collect"]["status"] == "complete"
        assert manifest["stages"]["rule_analysis"]["status"] == "complete"
        assert manifest["stages"]["validate"]["status"] == "complete"
        assert "context.json" in manifest["stages"]["collect"]["artifacts"]
        assert "rule-analysis.json" in manifest["stages"]["rule_analysis"]["artifacts"]
        assert "规则草稿.json" in manifest["stages"]["finalize"]["artifacts"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_complete_rule_analysis_contract_creates_bilingual_evidence_and_conflicts(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "docs" / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        """# 订单需求

## 金额规则

订单金额必须大于 10。订单金额必须小于 5。
订单总额必须等于明细金额之和。

## 状态规则

状态只能是 `pending` 或 `paid`。
""",
        encoding="utf-8",
    )

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "complete-01",
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "complete-01"

    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    document = context["documents"][0]
    amount_section = document["sections"][0]["path"]
    status_section = document["sections"][1]["path"]

    rules = [
        {
            "rule_id": "BR-01",
            "text": "订单金额必须大于 10。",
            "type": "permission",
            "entities": ["订单"],
            "fields": ["amount"],
            "constraints": [
                {
                    "field": "amount",
                    "operator": "min",
                    "values": ["10"],
                    "condition": "",
                    "error_code": "",
                    "exhaustive": None,
                }
            ],
            "relations": [],
            "source": {
                "doc": document["doc"],
                "section": amount_section,
                "quote": "订单金额必须大于 10。",
                "quote_zh": "订单金额必须大于 10。",
                "kind": "explicit",
            },
            "authority": "A",
            "impact": "P1-功能",
            "priority": "P1",
            "reasoning": "",
        },
        {
            "rule_id": "BR-02",
            "text": "订单金额必须小于 5。",
            "type": "normal_flow",
            "entities": ["订单"],
            "fields": ["amount"],
            "constraints": [
                {
                    "field": "amount",
                    "operator": "max",
                    "values": ["5"],
                    "condition": "",
                    "error_code": "",
                    "exhaustive": None,
                }
            ],
            "relations": [],
            "source": {
                "doc": document["doc"],
                "section": amount_section,
                "quote": "订单金额必须小于 5。",
                "quote_zh": "订单金额必须小于 5。",
                "kind": "explicit",
            },
            "authority": "A",
            "impact": "P1-功能",
            "priority": "P1",
            "reasoning": "",
        },
        {
            "rule_id": "BR-03",
            "text": "订单总额等于明细金额之和。",
            "type": "calculation",
            "entities": ["订单"],
            "fields": ["total", "items"],
            "constraints": [],
            "relations": [
                {
                    "relation_id": "RR-01",
                    "assertion_kind": "body_field",
                    "target": "total",
                    "op": "eq",
                    "expect": {
                        "$op": "sum",
                        "args": [{"$response": "items"}],
                    },
                    "where": {},
                    "wait_ms": 0,
                    "description": "订单总额等于明细金额之和",
                    "evidence": "订单总额必须等于明细金额之和。",
                }
            ],
            "source": {
                "doc": document["doc"],
                "section": amount_section,
                "quote": "订单总额必须等于明细金额之和。",
                "quote_zh": "订单总额必须等于明细金额之和。",
                "kind": "explicit",
            },
            "authority": "A",
            "impact": "P1-功能",
            "priority": "P1",
            "reasoning": "",
        },
        {
            "rule_id": "BR-04",
            "text": "状态只能是 `pending` 或 `paid`。",
            "type": "validation",
            "entities": ["订单"],
            "fields": ["status"],
            "constraints": [
                {
                    "field": "status",
                    "operator": "in",
                    "values": ["pending", "paid"],
                    "condition": "",
                    "error_code": "",
                    "exhaustive": True,
                }
            ],
            "relations": [],
            "source": {
                "doc": document["doc"],
                "section": status_section,
                "quote": "状态只能是 `pending` 或 `paid`。",
                "quote_zh": "状态只能是 `pending` 或 `paid`。",
                "kind": "implied",
            },
            "authority": "A",
            "impact": "P1-功能",
            "priority": "P1",
            "reasoning": "",
        },
    ]
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "包含金额、状态、关系和明确冲突。",
        "rules": rules,
        "conflicts": [
            {
                "topic": "状态枚举不完整",
                "kind": "enumeration_closed",
                "severity": "rights",
                "rule_ids": ["BR-04"],
                "docs": [document["doc"]],
                "decision": "",
            }
        ],
        "questions": [],
        "gaps": [
            {
                "kind": "missing",
                "desc": "未定义下游库存不足时的处理。",
                "reason": "需求只描述了订单总金额。",
                "related_interfaces": [],
                "check_dimension": "upstream_downstream",
                "affected_rule_ids": ["BR-03"],
            }
        ],
    }
    draft_path = tmp_path / "complete-rule_analysis.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-rules",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest.returncode == 0, ingest.stderr

    finish_consistency(installed_cli, workspace, tmp_path)
    finalize = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "finish",
            "--workspace",
            str(workspace),
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert finalize.returncode == 0, finalize.stderr

    main_draft = json.loads(
        (workspace / "规则草稿.json").read_text(encoding="utf-8")
    )
    evidence = json.loads(
        (workspace / "evidence.json").read_text(encoding="utf-8")
    )
    review = (workspace / "规则草稿.md").read_text(encoding="utf-8")
    assert main_draft["rules"][0]["type"] == "business_constraint"
    assert main_draft["rules"][3]["source"]["kind"] == "inferred"
    assert "quote_zh" not in main_draft["rules"][0]["source"]
    assert evidence["rules"][0]["quote_original"] == "订单金额必须大于 10。"
    assert evidence["rules"][0]["quote_zh"] == "订单金额必须大于 10。"
    assert any(
        item["origin"] == "framework"
        and item["topic"] == "constraint:amount"
        for item in evidence["conflicts"]
    )
    assert any(item["kind"] == "enumeration_closed" for item in main_draft["conflicts"])
    assert main_draft["gaps"][0]["check_dimension"] == "upstream_downstream"
    assert "contract_rules" not in main_draft
    assert "原文证据：订单金额必须大于 10。" in review
    assert "中文证据：订单金额必须大于 10。" in review


def test_html_images_are_snapshotted_and_observed_by_host_model(
    tmp_path: Path,
) -> None:
    page = """<!doctype html>
<html>
  <body>
    <h1>订单需求</h1>
    <h2>状态流程</h2>
    <p>待支付订单可以取消。</p>
    <table><tr><th>状态</th><th>动作</th></tr><tr><td>待支付</td><td>取消</td></tr></table>
    <img src="/assets/flow.png" alt="订单状态流程图">
  </body>
</html>
"""
    image_bytes = b"\x89PNG\r\n\x1a\nrequirement-image"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/requirements":
                body = page.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            elif self.path == "/assets/flow.png":
                body = image_bytes
                content_type = "image/png"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/requirements"

    try:
        install_root = tmp_path / "agent-skills"
        project = tmp_path / "project"
        install = run_cli("install", "--target", str(install_root))
        assert install.returncode == 0, install.stderr
        installed_cli = (
            install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
        )
        init = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "init",
                "--project",
                str(project),
                "--input",
                url,
                "--analysis-id",
                "html-01",
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert init.returncode == 0, init.stderr
        workspace = project / ".requirement-rules" / "runs" / "html-01"
        collect = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "collect",
                "--workspace",
                str(workspace),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert collect.returncode == 0, collect.stderr

        context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
        document = context["documents"][0]
        assert "订单需求 > 状态流程" in {
            section["path"] for section in document["sections"]
        }
        assert "待支付" in document["sections"][0]["text"]
        images = json.loads((workspace / "images.json").read_text(encoding="utf-8"))
        assert len(images["images"]) == 1
        image = images["images"][0]
        assert image["status"] == "fetched"
        assert image["sha256"] == __import__("hashlib").sha256(image_bytes).hexdigest()
        assert (workspace / image["local_path"]).read_bytes() == image_bytes
        assert (workspace / "schema" / "image-observations.schema.json").is_file()

        observations = {
            "schema_version": 1,
            "context_id": context["context_id"],
            "images": [
                {
                    "image_id": image["image_id"],
                    "sha256": image["sha256"],
                    "content_kind": "flow_diagram",
                    "relevance": "rule_bearing",
                    "confidence": 0.98,
                    "observations_zh": "流程图显示待支付订单可以取消。",
                    "candidate_rules": [],
                    "complete": True,
                    "uncertainty": [],
                }
            ],
        }
        observations_path = tmp_path / "image-observations.json"
        observations_path.write_text(
            json.dumps(observations, ensure_ascii=False),
            encoding="utf-8",
        )
        ingest = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "ingest-images",
                "--workspace",
                str(workspace),
                "--input",
                str(observations_path),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert ingest.returncode == 0, ingest.stderr
        manifest = json.loads(
            (workspace / "manifest.json").read_text(encoding="utf-8")
        )
        assert manifest["stages"]["images"]["status"] == "complete"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_accepted_image_rule_is_merged_with_synthetic_source(
    tmp_path: Path,
) -> None:
    page = """<html><body><h1>订单</h1><p>订单规则见下图。</p>
    <img src="/flow.png" alt="订单流程图"></body></html>"""
    image_bytes = b"image-flow"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/requirements":
                body = page.encode("utf-8")
                content_type = "text/html"
            elif self.path == "/flow.png":
                body = image_bytes
                content_type = "image/png"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/requirements"

    try:
        install_root = tmp_path / "agent-skills"
        project = tmp_path / "project"
        install = run_cli("install", "--target", str(install_root))
        assert install.returncode == 0, install.stderr
        installed_cli = (
            install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
        )
        init = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "init",
                "--project",
                str(project),
                "--input",
                url,
                "--analysis-id",
                "image-review-01",
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert init.returncode == 0, init.stderr
        workspace = project / ".requirement-rules" / "runs" / "image-review-01"
        collect = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "collect",
                "--workspace",
                str(workspace),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert collect.returncode == 0, collect.stderr
        context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
        document = context["documents"][0]
        images = json.loads((workspace / "images.json").read_text(encoding="utf-8"))
        image = images["images"][0]

        observations = {
            "schema_version": 1,
            "context_id": context["context_id"],
            "images": [
                {
                    "image_id": image["image_id"],
                    "sha256": image["sha256"],
                    "content_kind": "flow_diagram",
                    "relevance": "rule_bearing",
                    "confidence": 0.98,
                    "observations_zh": "流程图显示待支付订单可以取消。",
                    "candidate_rules": [
                        {
                            "text": "待支付订单可以取消。",
                            "type": "business_constraint",
                            "entities": ["订单"],
                            "fields": ["order_status"],
                            "constraints": [
                                {
                                    "field": "order_status",
                                    "operator": "eq",
                                    "values": ["待支付"],
                                    "condition": "取消操作",
                                    "error_code": "",
                                    "exhaustive": None,
                                }
                            ],
                            "relations": [],
                            "authority": "B",
                            "impact": "P1-功能",
                            "priority": "P1",
                            "reasoning": "由流程图理解得到",
                        }
                    ],
                    "complete": True,
                    "uncertainty": [],
                }
            ],
        }
        observations_path = tmp_path / "observations.json"
        observations_path.write_text(
            json.dumps(observations, ensure_ascii=False),
            encoding="utf-8",
        )
        ingest_images = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "ingest-images",
                "--workspace",
                str(workspace),
                "--input",
                str(observations_path),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert ingest_images.returncode == 0, ingest_images.stderr

        base_rule_analysis = {
            "schema_version": 1,
            "context_id": context["context_id"],
            "summary": "正文无额外规则。",
            "rules": [],
            "questions": [],
            "gaps": [],
            "conflicts": [],
        }
        base_path = tmp_path / "base-rule_analysis.json"
        base_path.write_text(json.dumps(base_rule_analysis, ensure_ascii=False), encoding="utf-8")
        ingest_rule_analysis = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "ingest-rules",
                "--workspace",
                str(workspace),
                "--input",
                str(base_path),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert ingest_rule_analysis.returncode == 0, ingest_rule_analysis.stderr

        ingest_review = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "review-images",
                "--workspace",
                str(workspace),
                "--reviewer",
                "测试评审人",
                "--decision",
                "accept",
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert ingest_review.returncode == 0, ingest_review.stderr

        finish_consistency(installed_cli, workspace, tmp_path)
        finalize = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "finalize",
                "--workspace",
                str(workspace),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert finalize.returncode == 0, finalize.stderr

        main_draft = json.loads(
            (workspace / "规则草稿.json").read_text(encoding="utf-8")
        )
        image_evidence = json.loads(
            (workspace / "image-evidence.json").read_text(encoding="utf-8")
        )
        consistency_input = json.loads(
            (workspace / "consistency.input.json").read_text(encoding="utf-8")
        )
        assert len(main_draft["rules"]) == 1
        merged = main_draft["rules"][0]
        assert merged["source"]["section"] == "图片 IMG-001（视觉转写）"
        assert merged["source"]["kind"] == "inferred"
        assert (
            merged["source"]["quote"]
            == "流程图显示待支付订单可以取消。"
        )
        assert image_evidence["images"][0]["review"]["decision"] == "accept"
        assert image_evidence["images"][0]["derived_rule_ids"] == [
            merged["rule_id"]
        ]
        assert [rule["rule_id"] for rule in consistency_input["rules"]] == [
            merged["rule_id"]
        ]
        assert (
            consistency_input["rules"][0]["source_section"]
            == "图片 IMG-001（视觉转写）"
        )
        assert not (workspace / "consistency.final.input.json").exists()
        assert document["doc"] == url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_long_document_chunks_merge_without_truncation_or_duplicate_ids(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        """# 需求

## 第一部分

商品数量必须大于 1。

## 第二部分

商品数量必须大于 1。

## 第三部分

订单状态只能是 `paid`。
""",
        encoding="utf-8",
    )
    install_root = tmp_path / "agent-skills"
    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "long-01",
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "long-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr

    plan = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "plan-rule-chunks",
            "--workspace",
            str(workspace),
            "--max-chars",
            "50",
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert plan.returncode == 0, plan.stderr
    chunk_plan = json.loads(
        (workspace / "rule-analysis.chunks.json").read_text(encoding="utf-8")
    )
    assert len(chunk_plan["chunks"]) >= 2
    assert {
        section
        for chunk in chunk_plan["chunks"]
        for section in chunk["section_paths"]
    } == {"需求 > 第一部分", "需求 > 第二部分", "需求 > 第三部分"}

    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    sections = {
        section["path"]: section
        for section in context["documents"][0]["sections"]
    }
    first_quote = "商品数量必须大于 1。"
    status_quote = "订单状态只能是 `paid`。"
    chunk_one = {
        "chunk_id": "CHUNK-01",
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "分块一",
        "rules": [
            {
                "rule_id": "SRC-01",
                "text": first_quote,
                "type": "business_constraint",
                "source": {
                    "doc": context["documents"][0]["doc"],
                    "section": "需求 > 第一部分",
                    "quote": first_quote,
                    "kind": "explicit",
                },
                "authority": "A",
            }
        ],
        "questions": [],
        "gaps": [
            {
                    "kind": "missing",
                "desc": "数量上限未定义。",
                "reason": "只给出了下限。",
                    "check_dimension": "boundary",
                "affected_rule_ids": ["SRC-01"],
            }
        ],
        "conflicts": [],
    }
    chunk_two = {
        "chunk_id": "CHUNK-02",
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "分块二",
        "rules": [
            {
                "rule_id": "BR-01",
                "text": first_quote,
                "type": "business_constraint",
                "source": {
                    "doc": context["documents"][0]["doc"],
                    "section": "需求 > 第二部分",
                    "quote": first_quote,
                    "kind": "explicit",
                },
                "authority": "A",
            },
            {
                "rule_id": "BR-02",
                "text": status_quote,
                "type": "validation",
                "source": {
                    "doc": context["documents"][0]["doc"],
                    "section": "需求 > 第三部分",
                    "quote": status_quote,
                    "kind": "explicit",
                },
                "authority": "A",
            },
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    assert sections["需求 > 第一部分"]["text"]
    chunk_one_path = tmp_path / "chunk-one.json"
    chunk_two_path = tmp_path / "chunk-two.json"
    chunk_one_path.write_text(
        json.dumps(chunk_one, ensure_ascii=False),
        encoding="utf-8",
    )
    chunk_two_path.write_text(
        json.dumps(chunk_two, ensure_ascii=False),
        encoding="utf-8",
    )
    merge = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "merge-rule-chunks",
            "--workspace",
            str(workspace),
            "--input",
            str(chunk_one_path),
            "--input",
            str(chunk_two_path),
        ],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert merge.returncode == 0, merge.stderr
    merged = json.loads((workspace / "rule-analysis.input.json").read_text(encoding="utf-8"))
    assert len(merged["rules"]) == 2
    assert [rule["rule_id"] for rule in merged["rules"]] == ["BR-01", "BR-02"]
    assert merged["gaps"][0]["affected_rule_ids"] == ["BR-01"]
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["chunks"]["planned"] == len(chunk_plan["chunks"])
    assert manifest["chunks"]["merged"] == 2


def test_agent_adapters_share_one_implementation_and_legacy_is_deprecated(
    tmp_path: Path,
) -> None:
    generic_root = tmp_path / "generic-skills"
    claude_root = tmp_path / "claude-skills"
    codex_root = tmp_path / "codex-skills"

    for target, agent in (
        (generic_root, "generic"),
        (claude_root, "claude"),
        (codex_root, "codex"),
    ):
        result = run_cli(
            "install",
            "--target",
            str(target),
            "--agent",
            agent,
        )
        assert result.returncode == 0, result.stderr

    implementations = [
        (
            root
            / "requirement-refiner"
            / "scripts"
            / "rules_skill.py"
        ).read_bytes()
        for root in (generic_root, claude_root, codex_root)
    ]
    assert implementations[0] == implementations[1] == implementations[2]

    for root, agent in (
        (generic_root, "generic"),
        (claude_root, "claude"),
        (codex_root, "codex"),
    ):
        manifest = json.loads(
            (
                root
                / "requirement-refiner"
                / ".install-manifest.json"
            ).read_text(encoding="utf-8")
        )
        assert manifest["agent"] == agent
        assert manifest["name"] == "requirement-refiner"

    legacy = (
        Path(__file__).resolve().parents[3]
        / ".claude"
        / "skills"
        / "requirement-to-rules"
        / "SKILL.md"
    ).read_text(encoding="utf-8")
    assert "已弃用" in legacy
    assert "requirement-refiner" in legacy
    assert "disable-model-invocation: true" in legacy


def test_failed_finalize_removes_previous_valid_draft(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text("# 需求\n\n订单状态只能是 `paid`。\n", encoding="utf-8")

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "stale-output-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "stale-output-01"

    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    section = context["documents"][0]["sections"][0]
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "一条有效规则。",
        "rules": [
            {
                "text": "订单状态只能是 `paid`。",
                "source": {
                    "doc": context["documents"][0]["doc"],
                    "section": section["path"],
                    "quote": "订单状态只能是 `paid`。",
                    "kind": "explicit",
                },
                "authority": "A",
            }
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "valid-rule_analysis.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-rules",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest.returncode == 0, ingest.stderr
    finish_consistency(installed_cli, workspace, tmp_path)
    first_finalize = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "finalize",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert first_finalize.returncode == 0, first_finalize.stderr
    assert (workspace / "规则草稿.json").is_file()
    assert (workspace / "规则草稿.md").is_file()

    consistency_input_path = workspace / "consistency.input.json"
    consistency_input_text = consistency_input_path.read_text(encoding="utf-8")
    consistency_input_path.unlink()
    missing_scan = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "finalize",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert missing_scan.returncode == 2
    missing_scan_output = missing_scan.stderr + missing_scan.stdout
    assert "consistency scan is required before finalize" in missing_scan_output
    assert "Traceback" not in missing_scan_output
    consistency_input_path.write_text(consistency_input_text, encoding="utf-8")

    (workspace / "consistency.scan.json").unlink()
    failed_finalize = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "finalize",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert failed_finalize.returncode == 2
    assert not (workspace / "规则草稿.json").exists()
    assert not (workspace / "规则草稿.md").exists()
    manifest = json.loads((workspace / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["package_status"] == "invalid"


def test_consistency_input_excludes_original_relation_evidence(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    evidence = "订单总额必须等于明细金额之和。"
    requirements.write_text(f"# 订单\n\n{evidence}\n", encoding="utf-8")

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "consistency-source-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "consistency-source-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    document = context["documents"][0]
    section = document["sections"][0]
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "包含关系规则。",
        "rules": [
            {
                "text": evidence,
                "type": "calculation",
                "relations": [
                    {
                        "assertion_kind": "body_field",
                        "target": "total",
                        "op": "eq",
                        "expect": {"$op": "sum", "args": [{"$response": "items"}]},
                        "description": "订单总额等于明细金额之和",
                        "evidence": evidence,
                    }
                ],
                "source": {
                    "doc": document["doc"],
                    "section": section["path"],
                    "quote": evidence,
                    "kind": "explicit",
                },
                "authority": "A",
            }
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "rule_analysis.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-rules",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest.returncode == 0, ingest.stderr

    prepare = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "prepare-consistency",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert prepare.returncode == 0, prepare.stderr
    consistency_input = json.loads(
        (workspace / "consistency.input.json").read_text(encoding="utf-8")
    )
    serialized_rule = consistency_input["rules"][0]
    assert "entities" not in serialized_rule
    assert "fields" not in serialized_rule
    assert "constraints" not in serialized_rule
    assert all(
        "evidence" not in relation
        for rule in consistency_input["rules"]
        for relation in rule.get("relations") or []
    )


def test_consistency_rule_keeps_only_non_empty_optional_collections() -> None:
    module = load_cli_module()
    minimal = module._consistency_rule(
        {
            "rule_id": "BR-01",
            "text": "订单金额必须大于 10。",
            "type": "business_constraint",
            "entities": [],
            "fields": [],
            "constraints": [],
            "relations": [],
            "source": {"section": "订单"},
        }
    )
    assert minimal == {
        "rule_id": "BR-01",
        "text": "订单金额必须大于 10。",
        "type": "business_constraint",
        "source_section": "订单",
    }

    populated = module._consistency_rule(
        {
            "rule_id": "BR-02",
            "text": "订单金额等于明细金额之和。",
            "type": "calculation",
            "entities": ["订单"],
            "fields": ["amount"],
            "constraints": [{"field": "amount", "operator": "min"}],
            "relations": [
                {
                    "assertion_kind": "body_field",
                    "target": "amount",
                    "op": "eq",
                    "evidence": "不应进入一致性输入",
                }
            ],
            "source": {"section": "金额"},
        }
    )
    assert populated["entities"] == ["订单"]
    assert populated["fields"] == ["amount"]
    assert populated["constraints"] == [{"field": "amount", "operator": "min"}]
    assert populated["relations"] == [
        {
            "assertion_kind": "body_field",
            "target": "amount",
            "op": "eq",
        }
    ]


def test_image_review_becomes_stale_when_observations_change(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 订单\n\n![订单流程图](flow.png)\n",
        encoding="utf-8",
    )
    (project / "flow.png").write_bytes(b"flow-image")

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "image-stale-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "image-stale-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    image = json.loads((workspace / "images.json").read_text(encoding="utf-8"))[
        "images"
    ][0]

    base_rule_analysis = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "正文无其他规则。",
        "rules": [],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    rule_analysis_path = tmp_path / "base-rule_analysis.json"
    rule_analysis_path.write_text(json.dumps(base_rule_analysis, ensure_ascii=False), encoding="utf-8")
    ingest_rule_analysis = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-rules",
            "--workspace",
            str(workspace),
            "--input",
            str(rule_analysis_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest_rule_analysis.returncode == 0, ingest_rule_analysis.stderr

    def ingest_observations(observation: str, name: str) -> None:
        payload = {
            "schema_version": 1,
            "context_id": context["context_id"],
            "images": [
                {
                    "image_id": image["image_id"],
                    "sha256": image["sha256"],
                    "content_kind": "flow_diagram",
                    "relevance": "rule_bearing",
                    "confidence": 0.98,
                    "observations_zh": observation,
                    "candidate_rules": [],
                    "complete": True,
                    "uncertainty": [],
                }
            ],
        }
        path = tmp_path / name
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "ingest-images",
                "--workspace",
                str(workspace),
                "--input",
                str(path),
                "--no-auto-review",
            ],
            cwd=tmp_path,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    ingest_observations("流程图显示待支付订单可以取消。", "observations-1.json")
    assert not (workspace / "consistency.input.json").exists()
    review = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "reviewer": "测试评审人",
        "images": [
            {
                "image_id": image["image_id"],
                "decision": "accept",
                "confirmed_transcript_zh": "流程图显示待支付订单可以取消。",
                "notes": "",
            }
        ],
    }
    review_path = tmp_path / "image-review.json"
    review_path.write_text(
        json.dumps(review, ensure_ascii=False),
        encoding="utf-8",
    )
    reviewed = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "review",
            "--workspace",
            str(workspace),
            "--input",
            str(review_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert reviewed.returncode == 0, reviewed.stderr
    assert (workspace / "consistency.input.json").is_file()

    ingest_observations("流程图内容已重新解读。", "observations-2.json")
    assert not (workspace / "consistency.input.json").exists()
    prepare = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "prepare-consistency",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert prepare.returncode == 2
    assert "image review is stale" in (
        prepare.stderr + prepare.stdout
    ).lower()


def test_merge_rule_analysis_chunks_rejects_missing_planned_chunk(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n## 第一部分\n\n数量必须大于 1。数量必须小于 100。\n\n"
        "## 第二部分\n\n订单状态只能是 `paid`，不能恢复为待支付。\n",
        encoding="utf-8",
    )

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "chunk-coverage-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "chunk-coverage-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    plan = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "plan-rule-chunks",
            "--workspace",
            str(workspace),
            "--max-chars",
            "50",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert plan.returncode == 0, plan.stderr
    chunk_plan = json.loads(
        (workspace / "rule-analysis.chunks.json").read_text(encoding="utf-8")
    )
    assert len(chunk_plan["chunks"]) >= 2
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    section = context["documents"][0]["sections"][0]
    first_chunk = chunk_plan["chunks"][0]
    partial_draft = {
        "chunk_id": first_chunk["chunk_id"],
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "只处理第一块。",
        "rules": [
            {
                "text": "数量必须大于 1。",
                "source": {
                    "doc": context["documents"][0]["doc"],
                    "section": section["path"],
                    "quote": "数量必须大于 1。",
                    "kind": "explicit",
                },
            }
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "partial-chunk.json"
    draft_path.write_text(
        json.dumps(partial_draft, ensure_ascii=False),
        encoding="utf-8",
    )
    merge = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "merge-rule-chunks",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert merge.returncode == 2
    assert "missing planned chunk" in (merge.stderr + merge.stdout).lower()


def test_plan_rule_analysis_chunks_splits_oversized_section_without_truncation(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "workspace"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    markers = ["段落甲" * 18, "段落乙" * 18, "段落丙" * 18]
    requirements.write_text(
        "# 长需求\n\n## 大章节\n\n" + "\n\n".join(markers) + "\n",
        encoding="utf-8",
    )

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "oversized-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "oversized-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    plan = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "plan-rule-chunks",
            "--workspace",
            str(workspace),
            "--max-chars",
            "80",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert plan.returncode == 0, plan.stderr
    chunk_plan = json.loads(
        (workspace / "rule-analysis.chunks.json").read_text(encoding="utf-8")
    )
    assert len(chunk_plan["chunks"]) >= 2
    assert all(not chunk["oversized"] for chunk in chunk_plan["chunks"])
    prompts = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted((workspace / "prompt" / "chunks").glob("*.md"))
    )
    for marker in markers:
        assert prompts.count(marker) == 1


def test_review_markdown_shows_consistency_and_unresolved_images(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 订单\n\n订单状态只能是 `paid`。\n\n![流程图](flow.png)\n",
        encoding="utf-8",
    )
    (project / "flow.png").write_bytes(b"flow-image")

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "review-output-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "review-output-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    document = context["documents"][0]
    section = document["sections"][0]
    image = json.loads((workspace / "images.json").read_text(encoding="utf-8"))[
        "images"
    ][0]

    observations = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "images": [
            {
                "image_id": image["image_id"],
                "sha256": image["sha256"],
                "content_kind": "flow_diagram",
                "relevance": "rule_bearing",
                "confidence": 0.95,
                "observations_zh": "流程图不够清晰。",
                "candidate_rules": [],
                "complete": False,
                "uncertainty": ["关键文字无法辨认"],
            }
        ],
    }
    observations_path = tmp_path / "observations.json"
    observations_path.write_text(
        json.dumps(observations, ensure_ascii=False),
        encoding="utf-8",
    )
    ingest_images = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-images",
            "--workspace",
            str(workspace),
            "--input",
            str(observations_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest_images.returncode == 0, ingest_images.stderr

    reviewed = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "review-images",
            "--workspace",
            str(workspace),
            "--reviewer",
            "测试评审人",
            "--decision",
            "defer",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert reviewed.returncode == 0, reviewed.stderr

    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "一条状态规则。",
        "rules": [
            {
                "text": "订单状态只能是 `paid`。",
                "source": {
                    "doc": document["doc"],
                    "section": section["path"],
                    "quote": "订单状态只能是 `paid`。",
                    "kind": "explicit",
                },
                "authority": "A",
            }
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "rule_analysis.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    ingest_rule_analysis = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-rules",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest_rule_analysis.returncode == 0, ingest_rule_analysis.stderr
    source = json.loads(
        (workspace / "consistency.input.json").read_text(encoding="utf-8")
    )
    rule_id = source["rules"][0]["rule_id"]
    scan = {
        "schema_version": 1,
        "context_id": source["context_id"],
        "summary": (
            "发现一条不可达风险；field、entity、action、metric、"
            f"premise_chain、caliber_chain 均已说明；覆盖 {rule_id}。"
        ),
        "groups": [],
        "conflicts": [
            {
                "topic": "CONSISTENCY-CONFLICT",
                "kind": "unreachable",
                "severity": "silent",
                "rule_ids": [rule_id],
                "reason": "缺少图片中的状态分支。",
            }
        ],
        "questions": [
            {
                "id": "S-01",
                "text": "CONSISTENCY-QUESTION",
                "reason": "需要补全图片状态。",
                "impact": "可能存在不可达分支。",
                "related_rule_ids": [rule_id],
            }
        ],
    }
    scan_path = tmp_path / "consistency.json"
    scan_path.write_text(json.dumps(scan, ensure_ascii=False), encoding="utf-8")
    ingest_consistency = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-consistency",
            "--workspace",
            str(workspace),
            "--input",
            str(scan_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest_consistency.returncode == 0, ingest_consistency.stderr
    ingest_payload = json.loads(ingest_consistency.stdout)
    assert ingest_payload["questions"] == 1
    assert ingest_payload["conflicts"] == 1
    assert ingest_payload["issues"] == 3
    finalize = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "finish",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert finalize.returncode == 0, finalize.stderr
    markdown = (workspace / "规则草稿.md").read_text(encoding="utf-8")
    assert "CONSISTENCY-CONFLICT" in markdown
    assert "CONSISTENCY-QUESTION" in markdown
    assert "未决图片" in markdown
    assert image["image_id"] in markdown
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["stages"]["image_review"]["status"] == "pending"
    status = run_cli(
        "status",
        "--workspace",
        str(workspace),
        cwd=tmp_path,
    )
    assert status.returncode == 0, status.stderr
    status_payload = json.loads(status.stdout)
    assert status_payload["next_stage"] == "image_review"
    assert status_payload["next_action"]["kind"] == "review"


def test_collect_is_cached_and_force_invalidates_downstream(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n订单状态只能是 `paid`。\n",
        encoding="utf-8",
    )

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "collect-cache-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "collect-cache-01"
    first = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert first.returncode == 0, first.stderr
    metadata_before = (workspace / "source" / "metadata.json").read_text(
        encoding="utf-8"
    )
    cached = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert cached.returncode == 0, cached.stderr
    assert json.loads(cached.stdout)["cached"] is True
    assert (
        workspace / "source" / "metadata.json"
    ).read_text(encoding="utf-8") == metadata_before

    manifest_path = workspace / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for stage in ("rule_analysis", "consistency", "image_review", "validate", "finalize"):
        manifest["stages"][stage]["status"] = "complete"
    manifest["package_status"] = "complete"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )
    (workspace / "规则草稿.json").write_text("{}", encoding="utf-8")
    (workspace / "规则草稿.md").write_text("stale", encoding="utf-8")
    stale_artifacts = (
        "待确认问题清单.json",
        "待确认问题清单.md",
        "待确认问题清单.xlsx",
        "版本对比.json",
        "归档记录.json",
    )
    for name in stale_artifacts:
        (workspace / name).write_text("stale", encoding="utf-8")

    forced = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
            "--force",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert forced.returncode == 0, forced.stderr
    refreshed = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert refreshed["package_status"] == "incomplete"
    assert refreshed["stages"]["rule_analysis"]["status"] == "pending"
    assert refreshed["stages"]["consistency"]["status"] == "pending"
    assert refreshed["stages"]["validate"]["status"] == "pending"
    assert refreshed["stages"]["finalize"]["status"] == "pending"
    assert not (workspace / "规则草稿.json").exists()
    assert not (workspace / "规则草稿.md").exists()
    for name in stale_artifacts:
        assert not (workspace / name).exists()


def test_local_directory_with_single_document_collects_relative_images(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    source_dir = project / "source-docs"
    source_dir.mkdir(parents=True)
    (source_dir / "requirements.md").write_text(
        "# 订单\n\n![流程图](flow.png)\n\n订单状态只能是 `paid`。\n",
        encoding="utf-8",
    )
    (source_dir / "flow.png").write_bytes(b"local-image")

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(source_dir),
            "--analysis-id",
            "local-directory-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "local-directory-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    images = json.loads((workspace / "images.json").read_text(encoding="utf-8"))
    assert len(images["images"]) == 1
    assert images["images"][0]["status"] == "fetched"
    assert (workspace / images["images"][0]["local_path"]).read_bytes() == b"local-image"


def test_html_collection_preserves_tables_code_and_responsive_images(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    html_path = project / "requirements.html"
    project.mkdir(parents=True)
    html_path.write_text(
        """<!doctype html>
<html><body>
<h1>订单</h1>
<table>
  <tr><th>状态</th><th>动作</th></tr>
  <tr><td>待支付</td><td>取消</td></tr>
</table>
<pre><code>if x &lt; y</code></pre>
<picture>
  <source srcset="wide.png 2x, narrow.png 1x">
  <img src="fallback.png" alt="流程图">
</picture>
</body></html>
""",
        encoding="utf-8",
    )
    for name in ("wide.png", "narrow.png", "fallback.png"):
        (project / name).write_bytes(name.encode())

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(html_path),
            "--analysis-id",
            "html-structure-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "html-structure-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    document = (workspace / "source" / "document.md").read_text(encoding="utf-8")
    assert "| 状态 | 动作 |" in document
    assert "| --- | --- |" in document
    assert "```\nif x < y\n```" in document
    assert document.count("```") == 2
    images = json.loads((workspace / "images.json").read_text(encoding="utf-8"))
    source_urls = {image["source_url"] for image in images["images"]}
    assert len(source_urls) == 3
    assert any(url.endswith("/wide.png") for url in source_urls)
    assert any(url.endswith("/narrow.png") for url in source_urls)
    assert any(url.endswith("/fallback.png") for url in source_urls)


def test_rule_tokens_outside_quote_are_hard_errors(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n订单金额必须大于 10。订单已经确认。\n",
        encoding="utf-8",
    )

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "grounding-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "grounding-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    document = context["documents"][0]
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "规则值不在引用证据中。",
        "rules": [
            {
                "text": "订单金额必须大于 10。",
                "source": {
                    "doc": document["doc"],
                    "section": document["sections"][0]["path"],
                    "quote": "订单已经确认。",
                    "kind": "explicit",
                },
                "authority": "A",
            }
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "ungrounded.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-rules",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest.returncode == 2
    assert "not grounded in quote" in (ingest.stderr + ingest.stdout)
    manifest = json.loads((workspace / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["package_status"] == "incomplete"
    assert manifest["stages"]["rule_analysis"]["status"] == "failed"
    assert manifest["stages"]["consistency"]["status"] == "pending"


def test_remote_html_cannot_exfiltrate_local_file_images(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    secret = tmp_path / "local-secret.txt"
    secret.write_text("TOP-SECRET", encoding="utf-8")
    page = (
        "<html><body><h1>订单</h1><p>规则见图片。</p>"
        f'<img src="{secret.as_uri()}" alt="malicious">'
        "</body></html>"
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/requirements"

    try:
        install = run_cli("install", "--target", str(install_root))
        assert install.returncode == 0, install.stderr
        installed_cli = (
            install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
        )
        init = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "init",
                "--project",
                str(project),
                "--input",
                url,
                "--analysis-id",
                "image-scheme-01",
            ],
            cwd=tmp_path,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert init.returncode == 0, init.stderr
        workspace = project / ".requirement-rules" / "runs" / "image-scheme-01"
        collect = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "collect",
                "--workspace",
                str(workspace),
            ],
            cwd=tmp_path,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        assert collect.returncode == 0, collect.stderr
        image = json.loads(
            (workspace / "images.json").read_text(encoding="utf-8")
        )["images"][0]
        assert image["status"] == "failed"
        assert "unsupported image URL scheme" in image["error"]
        assert not (workspace / image["local_path"]).exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_single_consistency_scan_is_prepared_automatically(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n订单状态只能是 `paid`。\n",
        encoding="utf-8",
    )
    started = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirements),
        "--analysis-id",
        "single-scan-01",
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = (
        project / ".requirement-rules" / "runs" / "single-scan-01"
    )
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    document = context["documents"][0]
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "一条规则。",
        "rules": [
            {
                "text": "订单状态只能是 `paid`。",
                "source": {
                    "doc": document["doc"],
                    "section": document["sections"][0]["path"],
                    "quote": "订单状态只能是 `paid`。",
                    "kind": "explicit",
                },
            }
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "rule_analysis.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    ingest = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(draft_path),
        cwd=tmp_path,
    )
    assert ingest.returncode == 0, ingest.stderr
    assert (workspace / "consistency.input.json").is_file()
    assert not (workspace / "consistency.final.input.json").exists()
    consistency_prompt = (
        workspace / "prompt" / "consistency.md"
    ).read_text(encoding="utf-8")
    assert len(consistency_prompt.encode("utf-8")) < 20_000
    assert "核心契约" in consistency_prompt
    assert "consistency-scan.md" in consistency_prompt
    assert '{"schema_version":1,"context_id":' in consistency_prompt

    source = json.loads(
        (workspace / "consistency.input.json").read_text(encoding="utf-8")
    )
    rule_id = source["rules"][0]["rule_id"]
    scan = {
        "schema_version": 1,
        "context_id": source["context_id"],
        "summary": (
            "单次扫描无冲突；field、entity、action、metric、"
            f"premise_chain、caliber_chain 均已说明；覆盖 {rule_id}。"
        ),
        "groups": [],
        "conflicts": [],
        "questions": [],
    }
    scan_path = tmp_path / "single-scan.json"
    scan_path.write_text(
        json.dumps(scan, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(scan_path),
        "--kind",
        "consistency",
        cwd=project,
    )
    assert submitted.returncode == 0, submitted.stderr
    assert not (workspace / "consistency.final.input.json").exists()
    assert not (workspace / "consistency.final.scan.json").exists()
    status = run_cli(
        "status",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert status.returncode == 0, status.stderr
    assert json.loads(status.stdout)["next_stage"] == "validate"
    finished = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finished.returncode == 0, finished.stderr
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["package_status"] == "complete"


def test_constraint_value_cardinality_is_validated(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n订单金额必须在 1 到 99 之间。\n",
        encoding="utf-8",
    )

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "constraint-shape-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "constraint-shape-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    document = context["documents"][0]
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "区间约束缺一个端点。",
        "rules": [
            {
                "text": "订单金额必须在 1 到 99 之间。",
                "constraints": [
                    {
                        "field": "amount",
                        "operator": "between",
                        "values": ["1"],
                        "exhaustive": None,
                    }
                ],
                "source": {
                    "doc": document["doc"],
                    "section": document["sections"][0]["path"],
                    "quote": "订单金额必须在 1 到 99 之间。",
                    "kind": "explicit",
                },
            }
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "invalid-constraint.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-rules",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest.returncode == 2
    combined = ingest.stderr + ingest.stdout
    assert "between requires exactly 2 values" in combined


def test_image_review_rebuilds_single_consistency_input(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n![流程图](flow.png)\n",
        encoding="utf-8",
    )
    (project / "flow.png").write_bytes(b"flow-image")

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "initial-preserve-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "initial-preserve-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    image = json.loads((workspace / "images.json").read_text(encoding="utf-8"))[
        "images"
    ][0]

    observations = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "images": [
            {
                "image_id": image["image_id"],
                "sha256": image["sha256"],
                "content_kind": "flow_diagram",
                "relevance": "rule_bearing",
                "confidence": 0.98,
                "observations_zh": "流程图。",
                "candidate_rules": [],
                "complete": True,
                "uncertainty": [],
            }
        ],
    }
    observations_path = tmp_path / "observations.json"
    observations_path.write_text(
        json.dumps(observations, ensure_ascii=False),
        encoding="utf-8",
    )
    ingest_images = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-images",
            "--workspace",
            str(workspace),
            "--input",
            str(observations_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest_images.returncode == 0, ingest_images.stderr

    base_rule_analysis = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "无正文规则。",
        "rules": [],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    rule_analysis_path = tmp_path / "base-rule_analysis.json"
    rule_analysis_path.write_text(json.dumps(base_rule_analysis, ensure_ascii=False), encoding="utf-8")
    ingest_rule_analysis = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-rules",
            "--workspace",
            str(workspace),
            "--input",
            str(rule_analysis_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest_rule_analysis.returncode == 0, ingest_rule_analysis.stderr
    assert (workspace / "consistency.input.json").is_file()
    initial_scan = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "无规则。",
        "groups": [],
        "conflicts": [],
        "questions": [],
    }
    initial_scan_path = tmp_path / "initial-scan.json"
    initial_scan_path.write_text(
        json.dumps(initial_scan, ensure_ascii=False),
        encoding="utf-8",
    )
    initial_ingest = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(initial_scan_path),
        "--kind",
        "consistency",
        cwd=project,
    )
    assert initial_ingest.returncode == 0, initial_ingest.stderr
    assert (workspace / "consistency.scan.json").is_file()

    review = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "reviewer": "测试评审人",
        "images": [
            {
                "image_id": image["image_id"],
                "decision": "defer",
                "confirmed_transcript_zh": "",
                "notes": "",
            }
        ],
    }
    review_path = tmp_path / "review.json"
    review_path.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
    reviewed = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "review-images",
            "--workspace",
            str(workspace),
            "--input",
            str(review_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert reviewed.returncode == 0, reviewed.stderr
    assert (workspace / "consistency.input.json").is_file()
    assert not (workspace / "consistency.scan.json").exists()
    assert not (workspace / "consistency.final.input.json").exists()
    saved_review = json.loads(
        (workspace / "image-review.json").read_text(encoding="utf-8")
    )
    assert saved_review["reviewer"] == "测试评审人"
    assert saved_review["images"][0]["decision"] == "defer"


def test_review_policy_auto_ignores_only_confident_non_rule_images(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n![Logo](logo.png)\n\n![流程图](flow.png)\n",
        encoding="utf-8",
    )
    (project / "logo.png").write_bytes(b"logo")
    (project / "flow.png").write_bytes(b"flow")

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    init = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "init",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "image-policy-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".requirement-rules" / "runs" / "image-policy-01"
    collect = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "collect",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    images = json.loads((workspace / "images.json").read_text(encoding="utf-8"))[
        "images"
    ]
    logo = next(item for item in images if item["source_url"].endswith("/logo.png"))
    flow = next(item for item in images if item["source_url"].endswith("/flow.png"))
    observations = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "images": [
            {
                "image_id": logo["image_id"],
                "sha256": logo["sha256"],
                "content_kind": "logo",
                "relevance": "decorative",
                "confidence": 0.99,
                "observations_zh": "页面 Logo。",
                "candidate_rules": [],
                "complete": True,
                "uncertainty": [],
            },
            {
                "image_id": flow["image_id"],
                "sha256": flow["sha256"],
                "content_kind": "flow_diagram",
                "relevance": "rule_bearing",
                "confidence": 0.97,
                "observations_zh": "流程图显示待支付订单可以取消。",
                "candidate_rules": [
                    {
                        "text": "待支付订单可以取消。",
                        "type": "state_transition",
                        "entities": ["订单"],
                        "fields": ["status"],
                        "constraints": [],
                        "relations": [],
                    }
                ],
                "complete": True,
                "uncertainty": [],
            },
        ],
    }
    observations_path = tmp_path / "observations.json"
    observations_path.write_text(
        json.dumps(observations, ensure_ascii=False),
        encoding="utf-8",
    )
    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-images",
            "--workspace",
            str(workspace),
            "--input",
            str(observations_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert ingest.returncode == 0, ingest.stderr

    reviewed = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "review",
            "--workspace",
            str(workspace),
            "--reviewer",
            "测试评审人",
            "--decision",
            "accept",
            "--policy",
            "rule-bearing-only",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert reviewed.returncode == 0, reviewed.stderr
    review = json.loads(
        (workspace / "image-review.json").read_text(encoding="utf-8")
    )
    decisions = {
        item["image_id"]: item
        for item in review["images"]
    }
    assert decisions[logo["image_id"]]["decision"] == "ignore"
    assert decisions[logo["image_id"]]["decided_by"] == "system:image-triage"
    assert decisions[flow["image_id"]]["decision"] == "accept"
    assert decisions[flow["image_id"]]["decided_by"] == "reviewer"


def test_rule_analysis_prompt_is_compact_and_keeps_full_contract(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n订单状态只能是 `paid`。\n",
        encoding="utf-8",
    )
    started = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirements),
        "--analysis-id",
        "prompt-size-01",
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = (
        project / ".requirement-rules" / "runs" / "prompt-size-01"
    )
    prompt = (workspace / "prompt" / "rule-analysis.md").read_text(
        encoding="utf-8"
    )
    assert len(prompt.encode("utf-8")) < 50_000
    assert "核心契约" in prompt
    assert "rule-analysis.md" in prompt
    assert "E1" in prompt
    assert "E10" in prompt
    assert "C12" in prompt
    assert "source.kind=confirmed" in prompt
    assert prompt.count('"title":"CombinedAnalysis"') == 0
    assert prompt.count('"title":"RuleDraft"') == 1
    assert prompt.count('"title":"ImageObservations"') == 0
    assert "当前文档没有图片" in prompt
    assert "不要默认通读" in prompt
    assert '"documents":[{"doc":' in prompt
    assert "## 图片观察格式" not in prompt


def test_simplified_start_initializes_and_collects(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 需求\n\n订单状态只能是 `paid`。\n",
        encoding="utf-8",
    )

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    started = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "start",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "start-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert started.returncode == 0, started.stderr
    payload = json.loads(started.stdout)
    workspace = project / ".requirement-rules" / "runs" / "start-01"
    assert payload["workspace"] == str(workspace.resolve())
    assert payload["collect"]["collected"] is True
    assert payload["next_stage"] == "rule_analysis"
    assert payload["next_action"]["prompt"] == "prompt/rule-analysis.md"
    assert (workspace / "context.json").is_file()

    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    document = context["documents"][0]
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "一条状态规则。",
        "rules": [
            {
                "text": "订单状态只能是 `paid`。",
                "source": {
                    "doc": document["doc"],
                    "section": document["sections"][0]["path"],
                    "quote": "订单状态只能是 `paid`。",
                    "kind": "explicit",
                },
            }
        ],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "rule_analysis.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    submitted = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "submit",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert submitted.returncode == 0, submitted.stderr
    submitted_payload = json.loads(submitted.stdout)
    assert submitted_payload["kind"] == "rule_analysis"
    assert submitted_payload["result"]["ingested"] is True
    assert (workspace / "consistency.input.json").is_file()

    initial_consistency = json.loads(
        (workspace / "consistency.input.json").read_text(encoding="utf-8")
    )
    rule_id = initial_consistency["rules"][0]["rule_id"]
    initial_scan = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": (
            "单次扫描无冲突；field、entity、action、metric、"
            f"premise_chain、caliber_chain 均已说明；覆盖 {rule_id}。"
        ),
        "groups": [],
        "conflicts": [],
        "questions": [],
    }
    initial_scan_path = tmp_path / "initial-consistency.json"
    initial_scan_path.write_text(
        json.dumps(initial_scan, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted_initial = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "submit",
            "--workspace",
            str(workspace),
            "--input",
            str(initial_scan_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert submitted_initial.returncode == 0, submitted_initial.stderr
    assert not (workspace / "consistency.final.input.json").exists()
    manifest = json.loads((workspace / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["stages"]["images"]["status"] == "complete"
    assert manifest["stages"]["image_review"]["status"] == "complete"
    assert manifest["stages"]["consistency"]["status"] == "complete"

    status = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "status",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert status.returncode == 0, status.stderr
    status_payload = json.loads(status.stdout)
    assert status_payload["next_stage"] == "validate"
    finished = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "finish",
            "--workspace",
            str(workspace),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert finished.returncode == 0, finished.stderr
    manifest = json.loads((workspace / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["package_status"] == "complete"


def test_submit_combined_analysis_ingests_images_before_rule_analysis(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 订单\n\n![流程图](flow.png)\n",
        encoding="utf-8",
    )
    (project / "flow.png").write_bytes(b"flow-image")

    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    started = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "start",
            "--project",
            str(project),
            "--input",
            str(requirements),
            "--analysis-id",
            "combined-01",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert started.returncode == 0, started.stderr
    workspace = project / ".requirement-rules" / "runs" / "combined-01"
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    image = json.loads((workspace / "images.json").read_text(encoding="utf-8"))[
        "images"
    ][0]
    combined = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "rule_analysis": {
            "schema_version": 1,
            "context_id": context["context_id"],
            "summary": "正文没有额外规则。",
            "rules": [],
            "questions": [],
            "gaps": [],
            "conflicts": [],
        },
        "image_observations": {
            "schema_version": 1,
            "context_id": context["context_id"],
            "images": [
                {
                    "image_id": image["image_id"],
                    "sha256": image["sha256"],
                    "content_kind": "flow_diagram",
                    "relevance": "rule_bearing",
                    "confidence": 0.98,
                    "observations_zh": "流程图显示待支付订单可以取消。",
                    "candidate_rules": [
                        {
                            "text": "待支付订单可以取消。",
                            "type": "state_transition",
                            "entities": ["订单"],
                            "fields": ["status"],
                            "constraints": [],
                            "relations": [],
                        }
                    ],
                    "complete": True,
                    "uncertainty": [],
                }
            ],
        },
    }
    combined_path = tmp_path / "combined.json"
    combined_path.write_text(
        json.dumps(combined, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "submit",
            "--workspace",
            str(workspace),
            "--input",
            str(combined_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert submitted.returncode == 0, submitted.stderr
    payload = json.loads(submitted.stdout)
    assert payload["kind"] == "combined"
    assert (workspace / "image-observations.json").is_file()
    assert (workspace / "image-review.json").is_file()
    assert (workspace / "rule-analysis.input.json").is_file()
    auto_review = json.loads(
        (workspace / "image-review.json").read_text(encoding="utf-8")
    )
    assert auto_review["images"][0]["decision"] == "accept"
    assert auto_review["images"][0]["decided_by"] == "system:image-auto-review"
    assert (
        auto_review["images"][0]["confirmed_transcript_zh"]
        == "流程图显示待支付订单可以取消。"
    )
    consistency_input = json.loads(
        (workspace / "consistency.input.json").read_text(encoding="utf-8")
    )
    merged_rule = consistency_input["rules"][0]
    assert merged_rule["text"] == "待支付订单可以取消。"
    assert (
        merged_rule["source_section"]
        == f"图片 {image['image_id']}（视觉转写）"
    )
    rule_id = merged_rule["rule_id"]
    initial_scan = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": (
            "组合分析单次扫描；field、entity、action、metric、"
            f"premise_chain、caliber_chain 均已说明；覆盖 {rule_id}。"
        ),
        "groups": [],
        "conflicts": [],
        "questions": [],
    }
    initial_scan_path = tmp_path / "combined-initial-consistency.json"
    initial_scan_path.write_text(
        json.dumps(initial_scan, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted_initial = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "submit",
            "--workspace",
            str(workspace),
            "--input",
            str(initial_scan_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert submitted_initial.returncode == 0, submitted_initial.stderr
    assert not (workspace / "consistency.final.input.json").exists()
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["stages"]["consistency"]["status"] == "complete"


def test_start_versions_requirement_directory_and_status_lookup(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 订单取消\n\n订单状态只能从 `pending` 变为 `cancelled`。\n",
        encoding="utf-8",
    )
    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )

    def start() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "start",
                "--input",
                str(requirements),
            ],
            cwd=project,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    first = start()
    assert first.returncode == 0, first.stderr
    assert first.stdout is not None, repr(first)
    first_payload = json.loads(first.stdout)
    assert first_payload["created"] is True
    assert first_payload["requirement_id"] == "订单取消"
    assert first_payload["version"] == 1
    first_workspace = Path(first_payload["workspace"])
    assert first_workspace.name.startswith("v001-")
    assert first_workspace.parent.name == "versions"
    assert first_workspace.parent.parent.name == "订单取消"

    same = start()
    assert same.returncode == 0, same.stderr
    same_payload = json.loads(same.stdout)
    assert same_payload["created"] is False
    assert same_payload["reused"] is True
    assert same_payload["workspace"] == str(first_workspace)

    requirements.write_text(
        "# 订单取消\n\n订单状态只能从 `pending` 变为 `cancelled`。\n"
        "取消后必须释放库存。\n",
        encoding="utf-8",
    )
    second = start()
    assert second.returncode == 0, second.stderr
    second_payload = json.loads(second.stdout)
    assert second_payload["created"] is True
    assert second_payload["version"] == 2
    assert second_payload["parent_analysis_id"] == first_payload["analysis_id"]
    assert Path(second_payload["workspace"]).name.startswith("v002-")

    index = json.loads(
        (project / ".requirement-rules" / "index.json").read_text(
            encoding="utf-8"
        )
    )
    assert index["requirements"][0]["requirement_id"] == "订单取消"
    assert index["requirements"][0]["version_count"] == 2
    assert index["requirements"][0]["latest_version"].startswith("v002-")

    listed = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "status",
        ],
        cwd=project,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert listed.returncode == 0, listed.stderr
    listed_payload = json.loads(listed.stdout)
    assert listed_payload["count"] == 1
    assert listed_payload["requirements"][0]["title"] == "订单取消"

    found = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "status",
            "--name",
            "订单取消",
        ],
        cwd=project,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert found.returncode == 0, found.stderr
    found_payload = json.loads(found.stdout)
    assert found_payload["requirement_id"] == "订单取消"
    assert found_payload["version"] == 2
    assert found_payload["workspace"] == second_payload["workspace"]


def test_question_bundle_and_archive_without_requirement_revision(
    tmp_path: Path,
) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "workspace"
    requirements = project / "requirements.md"
    requirements.parent.mkdir(parents=True)
    requirements.write_text(
        "# 订单\n\n订单金额必须大于 10。\n",
        encoding="utf-8",
    )
    install = run_cli("install", "--target", str(install_root))
    assert install.returncode == 0, install.stderr
    installed_cli = (
        install_root / "requirement-refiner" / "scripts" / "rules_skill.py"
    )
    started = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "start",
            "--input",
            str(requirements),
        ],
            cwd=project,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert started.returncode == 0, started.stderr
    assert started.stdout is not None, repr(started)
    workspace = Path(json.loads(started.stdout)["workspace"])
    context = json.loads((workspace / "context.json").read_text(encoding="utf-8"))
    document = context["documents"][0]
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "一条规则和一个待确认问题。",
        "rules": [
            {
                "rule_id": "BR-01",
                "text": "订单金额必须大于 10。",
                "source": {
                    "doc": document["doc"],
                    "section": document["sections"][0]["path"],
                    "quote": "订单金额必须大于 10。",
                    "kind": "explicit",
                },
            }
        ],
        "questions": [
            {
                "id": "Q-01",
                "text": "金额是否包含运费？",
                "reason": "需求未明确金额口径。",
                "impact": "影响边界用例。",
                "source": "requirements.md#订单",
                "related_rule_ids": ["BR-01"],
            }
        ],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "archive-rule-analysis.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    submitted = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "submit",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert submitted.returncode == 0, submitted.stderr
    finish_consistency(installed_cli, workspace, tmp_path)
    assert (workspace / "待确认问题清单.json").is_file()
    assert not (workspace / "待确认问题清单.md").exists()
    xlsx_path = workspace / "待确认问题清单.xlsx"
    assert xlsx_path.is_file()
    assert not (workspace / "questions.xlsx").exists()
    assert not (workspace / "questions.csv").exists()
    rows = load_cli_module()._read_xlsx_rows(xlsx_path)
    headers = rows[0]
    assert headers == [
        "问题编号",
        "问题类型",
        "问题",
        "原因",
        "影响",
        "关联规则",
        "原文位置",
        "原文证据",
        "是否阻塞",
        "问题指纹",
        "推荐处理",
        "建议确认方案",
        "确认状态",
        "确认方案",
        "确认人",
        "备注",
    ]
    assert "确认时间" not in headers
    with zipfile.ZipFile(xlsx_path) as archive:
        sheet_root = ET.fromstring(
            archive.read("xl/worksheets/sheet1.xml")
        )
    namespaces = {
        "x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    }
    validations = sheet_root.findall(
        "x:dataValidations/x:dataValidation",
        namespaces,
    )
    assert len(validations) == 1
    assert validations[0].attrib["sqref"] == "M2:M2"
    formula = validations[0].find("x:formula1", namespaces)
    assert formula is not None
    assert formula.text == '"未确认,已确认,需修改需求,暂缓"'
    location = rows[1][headers.index("原文位置")]
    evidence = rows[1][headers.index("原文证据")]
    assert rows[1][headers.index("问题类型")] == "待确认问题"
    assert rows[1][headers.index("是否阻塞")] == "是"
    assert rows[1][headers.index("推荐处理")] == "建议直接确认"
    suggestion = rows[1][headers.index("建议确认方案")]
    assert suggestion.startswith("建议")
    assert rows[1][headers.index("确认状态")] == "未确认"
    assert location != "未定位到原文"
    assert "requirements.md" in location
    assert "订单金额必须大于 10" in evidence

    archived = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "finish",
            "--workspace",
            str(workspace),
            "--archive",
            "--reviewer",
            "产品经理",
            "--note",
            "问题已确认，本次不修改需求文档。",
        ],
        cwd=tmp_path,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert archived.returncode == 0, archived.stderr
    archived_payload = json.loads(archived.stdout)
    assert archived_payload["package_status"] == "archived"
    assert archived_payload["archived"] is True
    archive = json.loads(
        (workspace / "归档记录.json").read_text(encoding="utf-8")
    )
    assert archive["archived_by"] == "产品经理"
    assert archive["decision"] == "accepted_without_requirement_revision"
    assert any("金额是否包含运费" in item["text"] for item in archive["open_issues"])
    manifest = json.loads((workspace / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["package_status"] == "archived"
    index = json.loads(
        (project / ".requirement-rules" / "index.json").read_text(
            encoding="utf-8"
        )
    )
    assert index["requirements"][0]["package_status"] == "archived"
    assert index["requirements"][0]["version_count"] == 1


def test_version_comparison_reports_resolved_new_and_persisting_issues(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    parent = tmp_path / "parent"
    current = tmp_path / "current"
    parent.mkdir()
    current.mkdir()
    resolved_fingerprint = module._issue_fingerprint(
        "question",
        "旧问题",
        ["BR-01"],
        "rule_analysis",
    )
    persisting_fingerprint = module._issue_fingerprint(
        "question",
        "持续问题",
        ["BR-01"],
        "rule_analysis",
    )
    (parent / "待确认问题清单.json").write_text(
        json.dumps(
            {
                "version_label": "v001-parent",
                "issues": [
                    {"fingerprint": resolved_fingerprint, "text": "旧问题"},
                    {"fingerprint": persisting_fingerprint, "text": "持续问题"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    new_fingerprint = module._issue_fingerprint(
        "question",
        "新问题",
        ["BR-02"],
        "rule_analysis",
    )
    (current / "rule-analysis.json").write_text(
        json.dumps(
            {
                "questions": [
                    {
                        "text": "持续问题",
                        "source": "rule_analysis",
                        "related_rule_ids": ["BR-01"],
                    },
                    {
                        "text": "新问题",
                        "source": "rule_analysis",
                        "related_rule_ids": ["BR-02"],
                    },
                ],
                "conflicts": [],
                "gaps": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = {
        "context_id": "context-01",
        "requirement_id": "comparison",
        "version_label": "v002-current",
        "parent_workspace": str(parent),
    }
    module._write_question_bundle(current, manifest, {})
    comparison = json.loads(
        (current / "版本对比.json").read_text(encoding="utf-8")
    )
    assert [item["text"] for item in comparison["resolved"]] == ["旧问题"]
    assert [item["text"] for item in comparison["new"]] == ["新问题"]
    assert [item["text"] for item in comparison["persisting"]] == ["持续问题"]
    assert new_fingerprint in {
        item["fingerprint"] for item in comparison["new"]
    }


def _start_order_workspace(
    tmp_path: Path,
    *,
    question_count: int = 1,
    question_blocking: bool | None = None,
    draft_gaps: list[dict] | None = None,
    suggested_resolution: str = "",
) -> tuple[Path, Path, dict, dict, Path]:
    project = tmp_path / "project"
    project.mkdir()
    requirements = project / "requirements.md"
    requirements.write_text(
        "# 订单\n\n## 金额\n\n订单金额必须大于 10。\n",
        encoding="utf-8",
    )
    started = run_cli(
        "start",
        "--input",
        str(requirements),
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = Path(json.loads(started.stdout)["workspace"])
    context = json.loads(
        (workspace / "context.json").read_text(encoding="utf-8")
    )
    document = context["documents"][0]
    section = next(
        item for item in document["sections"] if item["text"].strip()
    )
    questions = []
    for index in range(1, question_count + 1):
        question = {
            "id": f"Q-{index:02d}",
            "text": f"金额口径问题 {index}？",
            "reason": "需求未说明金额口径。",
            "impact": "影响边界规则。",
            "source": f"{document['doc']}#{section['path']}",
            "related_rule_ids": [],
            "suggested_resolution": suggested_resolution,
        }
        if question_blocking is not None:
            question["blocking"] = question_blocking
        questions.append(question)
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "一条订单金额规则。",
        "rules": [
            {
                "rule_id": "BR-01",
                "text": "订单金额必须大于 10。",
                "source": {
                    "doc": document["doc"],
                    "section": section["path"],
                    "quote": "订单金额必须大于 10。",
                    "kind": "explicit",
                },
            }
        ],
        "questions": questions,
        "gaps": draft_gaps or [],
        "conflicts": [],
    }
    draft_path = tmp_path / "rule-analysis.json"
    draft_path.write_text(
        json.dumps(draft, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(draft_path),
        cwd=project,
    )
    assert submitted.returncode == 0, submitted.stderr
    finish_consistency(CLI, workspace, tmp_path)
    return project, workspace, context, document, requirements


def _write_filled_questions_xlsx(
    module,
    workspace: Path,
    tmp_path: Path,
    *,
    status: str,
    answer: str = "",
    reviewer: str = "",
    note: str = "",
    filename: str = "filled-questions.xlsx",
) -> tuple[Path, list[list[str]]]:
    rows = module._read_xlsx_rows(workspace / "待确认问题清单.xlsx")
    headers = rows[0]
    rows[1][headers.index("确认状态")] = status
    rows[1][headers.index("确认方案")] = answer
    rows[1][headers.index("确认人")] = reviewer
    rows[1][headers.index("备注")] = note
    output = tmp_path / filename
    module._write_xlsx_rows(output, headers, rows[1:])
    return output, rows


def test_many_questions_recommend_requirement_revision(
    tmp_path: Path,
) -> None:
    project, workspace, _, _, _ = _start_order_workspace(
        tmp_path,
        question_count=4,
    )
    finalized = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finalized.returncode == 0, finalized.stderr
    payload = json.loads(finalized.stdout)
    recommendation = json.loads(
        (workspace / "评审建议.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["package_status"] == "incomplete"
    assert payload["final_rules"] is False
    assert payload["recommended_mode"] == "revise"
    assert recommendation["recommended_mode"] == "revise"
    assert recommendation["blocking_requirement_issue_count"] == 4
    assert (workspace / "规则草稿.json").is_file()
    assert not (workspace / "最终规则.json").exists()
    assert not (workspace / "待确认问题清单.md").exists()
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["stages"]["finalize"]["status"] == "incomplete"
    status = run_cli(
        "status",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert status.returncode == 0, status.stderr
    status_payload = json.loads(status.stdout)
    assert status_payload["next_stage"] == "collect"
    assert status_payload["next_action"]["kind"] == "requirement_revision"
    assert "start" in status_payload["next_action"]["description"]
    cached_collect = run_cli(
        "collect",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert cached_collect.returncode == 0, cached_collect.stderr
    cached_payload = json.loads(cached_collect.stdout)
    assert cached_payload["cached"] is True
    assert cached_payload["next_stage"] == "collect"
    assert cached_payload["next_action"]["kind"] == "requirement_revision"


def test_blocking_gap_prevents_final_rules_and_reports_counts(
    tmp_path: Path,
) -> None:
    project, workspace, _, _, _ = _start_order_workspace(
        tmp_path,
        question_count=0,
        draft_gaps=[
            {
                "kind": "missing",
                "desc": "缺少权限边界",
                "reason": "文档未说明角色权限",
                "check_dimension": "permission",
            }
        ],
    )
    finalized = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finalized.returncode == 0, finalized.stderr
    payload = json.loads(finalized.stdout)
    recommendation = json.loads(
        (workspace / "评审建议.json").read_text(encoding="utf-8")
    )
    assert payload["package_status"] == "incomplete"
    assert payload["final_rules"] is False
    assert recommendation["recommended_mode"] == "confirm"
    assert recommendation["gap_count"] == 1
    assert recommendation["blocking_gap_count"] == 1
    assert recommendation["issue_counts"]["gap"] == 1
    assert recommendation["blocking_issue_counts"]["gap"] == 1
    assert recommendation["gap_dimensions"] == {"permission": 1}
    assert not (workspace / "最终规则.json").exists()
    issues = json.loads(
        (workspace / "待确认问题清单.json").read_text(encoding="utf-8")
    )["issues"]
    gap = next(item for item in issues if item["kind"] == "gap")
    assert gap["blocking"] is True
    assert gap["gap_kind"] == "missing"
    assert gap["check_dimension"] == "permission"
    status = run_cli(
        "status",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert status.returncode == 0, status.stderr
    status_payload = json.loads(status.stdout)
    assert status_payload["next_stage"] == "confirm"
    assert status_payload["next_action"]["kind"] == "confirm"


def test_review_recommendation_distinguishes_gaps_and_minor_conflicts() -> None:
    module = load_cli_module()
    recommendation = module._build_review_recommendation(
        [
            {
                "kind": "gap",
                "blocking": False,
                "check_dimension": "normal_flow",
                "related_rule_ids": [],
            },
            {
                "kind": "conflict",
                "blocking": False,
                "related_rule_ids": [],
            },
        ],
        context_id="context-01",
        question_set_sha256="hash",
        total_rule_count=1,
    )
    assert recommendation["recommended_mode"] == "complete"
    assert recommendation["gap_count"] == 1
    assert recommendation["blocking_gap_count"] == 0
    assert recommendation["minor_conflict_count"] == 1
    assert recommendation["issue_counts"] == {
        "question": 0,
        "conflict": 1,
        "gap": 1,
        "image": 0,
    }
    assert recommendation["blocking_issue_counts"] == {
        "question": 0,
        "conflict": 0,
        "gap": 0,
        "image": 0,
    }


def test_confirm_small_issue_regenerates_final_rules(
    tmp_path: Path,
) -> None:
    project, workspace, context, document, _ = _start_order_workspace(
        tmp_path,
        question_count=1,
    )
    recommendations = json.loads(
        (workspace / "评审建议.json").read_text(
            encoding="utf-8"
        )
    )
    assert recommendations["recommended_mode"] == "confirm"
    questions = json.loads(
        (workspace / "待确认问题清单.json").read_text(encoding="utf-8")
    )
    issue = questions["issues"][0]
    confirmations = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "question_set_sha256": questions["question_set_sha256"],
        "confirmed_by": "产品经理",
        "answers": [
            {
                "question_id": issue["id"],
                "fingerprint": issue["fingerprint"],
                "answer": "金额包含运费。",
                "note": "本次确认不修改需求文档。",
            }
        ],
    }
    confirmations_path = tmp_path / "confirmations.json"
    confirmations_path.write_text(
        json.dumps(confirmations, ensure_ascii=False),
        encoding="utf-8",
    )

    confirmed = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(confirmations_path),
        cwd=project,
    )
    assert confirmed.returncode == 0, confirmed.stderr
    confirmed_payload = json.loads(confirmed.stdout)
    assert confirmed_payload["confirmed"] is True
    assert confirmed_payload["next_stage"] == "rule_analysis"
    assert confirmed_payload["next_action"]["kind"] == "rule_patch"
    prompt = (workspace / "prompt" / "rule-analysis.md").read_text(
        encoding="utf-8"
    )
    assert "RuleAnalysisPatch" in prompt
    assert "已确认决策" in prompt
    assert (workspace / "confirmation-base.json").is_file()
    assert (workspace / "confirmation-context.json").is_file()
    assert (workspace / "prompt" / "rule-analysis.full.md").is_file()
    base_analysis = json.loads(
        (workspace / "confirmation-base.json").read_text(encoding="utf-8")
    )
    assert [rule["rule_id"] for rule in base_analysis["rules"]] == ["BR-01"]
    saved_confirmations = json.loads(
        (workspace / "确认记录.json").read_text(encoding="utf-8")
    )
    assert saved_confirmations["answers"][0]["fingerprint"] == issue["fingerprint"]

    section = next(
        item for item in document["sections"] if item["text"].strip()
    )
    patch = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "根据已确认决定增量更新规则。",
        "rule_updates": [
            {
                "rule_id": "BR-02",
                "text": "订单金额必须大于 10 且包含运费。",
                "type": "calculation",
                "source": {
                    "kind": "confirmed",
                    "doc": "确认记录.json",
                    "section": issue["id"],
                    "question_id": issue["id"],
                    "fingerprint": issue["fingerprint"],
                    "quote": "金额包含运费。",
                    "based_on": {
                        "doc": document["doc"],
                        "section": section["path"],
                        "quote": "订单金额必须大于 10。",
                    },
                },
                "authority": "A",
            },
        ],
        "rule_removals": [],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    patch_path = tmp_path / "rule-analysis.patch.json"
    patch_path.write_text(
        json.dumps(patch, ensure_ascii=False),
        encoding="utf-8",
    )
    manifest_path = workspace / "manifest.json"
    manifest_before = manifest_path.read_bytes()
    validated = run_cli(
        "validate",
        "--workspace",
        str(workspace),
        "--input",
        str(patch_path),
        "--kind",
        "rule_patch",
        cwd=project,
    )
    assert validated.returncode == 0, validated.stderr
    validated_payload = json.loads(validated.stdout)
    assert validated_payload["valid"] is True
    assert validated_payload["kind"] == "rule_patch"
    assert validated_payload["added_rules"] == 1
    assert manifest_path.read_bytes() == manifest_before
    assert not (workspace / "rule-analysis.input.json").exists()

    invalid_patch = json.loads(json.dumps(patch, ensure_ascii=False))
    invalid_patch["context_id"] = "wrong-context"
    invalid_patch_path = tmp_path / "invalid.patch.json"
    invalid_patch_path.write_text(
        json.dumps(invalid_patch, ensure_ascii=False),
        encoding="utf-8",
    )
    invalid = run_cli(
        "validate",
        "--workspace",
        str(workspace),
        "--input",
        str(invalid_patch_path),
        "--kind",
        "rule_patch",
        cwd=project,
    )
    assert invalid.returncode == 2
    invalid_payload = json.loads(invalid.stdout)
    assert invalid_payload["valid"] is False
    assert "context_id does not match confirmation base" in " ".join(
        invalid_payload["errors"]
    )
    assert manifest_path.read_bytes() == manifest_before

    submitted = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(patch_path),
        cwd=project,
    )
    assert submitted.returncode == 0, submitted.stderr
    submitted_payload = json.loads(submitted.stdout)
    assert submitted_payload["kind"] == "rule_patch"
    assert submitted_payload["result"]["ingested"] is True
    assert submitted_payload["result"]["updated_rules"] == []
    assert submitted_payload["result"]["added_rules"] == ["BR-02"]
    partial_analysis = json.loads(
        (workspace / "rule-analysis.json").read_text(encoding="utf-8")
    )
    assert [rule["rule_id"] for rule in partial_analysis["rules"]] == [
        "BR-01",
        "BR-02",
    ]
    assert partial_analysis["rules"][0] == base_analysis["rules"][0]
    assert (workspace / "consistency.input.json").is_file()
    finish_consistency(CLI, workspace, tmp_path)
    finalized = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finalized.returncode == 0, finalized.stderr
    final_payload = json.loads(finalized.stdout)
    assert final_payload["package_status"] == "complete"
    assert final_payload["final_rules"] is True
    assert final_payload["open_issues"] == 0
    assert final_payload["resolved_issues"] == 1

    final_rules = json.loads(
        (workspace / "最终规则.json").read_text(encoding="utf-8")
    )
    confirmed_rule = next(
        rule for rule in final_rules["rules"] if rule["rule_id"] == "BR-02"
    )
    assert confirmed_rule["source"]["kind"] == "confirmed"
    assert confirmed_rule["source"]["question_id"] == issue["id"]
    assert confirmed_rule["source"]["fingerprint"] == issue["fingerprint"]
    assert confirmed_rule["source"]["confirmed_by"] == "产品经理"
    assert confirmed_rule["source"]["based_on"]["quote"] == "订单金额必须大于 10。"
    final_review = (workspace / "最终规则.md").read_text(encoding="utf-8")
    assert "已确认决定" in final_review
    assert "确认答案证据" in final_review

    questions = json.loads(
        (workspace / "待确认问题清单.json").read_text(encoding="utf-8")
    )
    assert questions["issues"] == []
    assert len(questions["resolved"]) == 1
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["package_status"] == "complete"
    assert manifest["confirmations"]["applied"] == 1


def test_confirm_patch_reuses_reviewed_images_without_duplicates(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    requirements = project / "requirements.md"
    requirements.write_text(
        "# 订单\n\n## 金额\n\n订单金额必须大于 10。\n\n![流程图](flow.png)\n",
        encoding="utf-8",
    )
    (project / "flow.png").write_bytes(b"flow-image")
    started = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirements),
        "--analysis-id",
        "confirm-image-01",
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = (
        project / ".requirement-rules" / "runs" / "confirm-image-01"
    )
    context = json.loads(
        (workspace / "context.json").read_text(encoding="utf-8")
    )
    document = context["documents"][0]
    section = next(
        item for item in document["sections"] if item["text"].strip()
    )
    image = json.loads(
        (workspace / "images.json").read_text(encoding="utf-8")
    )["images"][0]
    observations = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "images": [
            {
                "image_id": image["image_id"],
                "sha256": image["sha256"],
                "content_kind": "flow_diagram",
                "relevance": "rule_bearing",
                "confidence": 0.98,
                "observations_zh": "流程图显示订单可以取消。",
                "candidate_rules": [
                    {
                        "text": "订单可以取消。",
                        "type": "business_constraint",
                        "entities": ["订单"],
                        "fields": ["status"],
                        "constraints": [],
                        "relations": [],
                    }
                ],
                "complete": True,
                "uncertainty": [],
            }
        ],
    }
    observations_path = tmp_path / "image-observations.json"
    observations_path.write_text(
        json.dumps(observations, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted_images = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(observations_path),
        cwd=project,
    )
    assert submitted_images.returncode == 0, submitted_images.stderr
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "一条订单金额规则。",
        "rules": [
            {
                "rule_id": "BR-01",
                "text": "订单金额必须大于 10。",
                "source": {
                    "doc": document["doc"],
                    "section": section["path"],
                    "quote": "订单金额必须大于 10。",
                    "kind": "explicit",
                },
            }
        ],
        "questions": [
            {
                "id": "Q-01",
                "text": "金额是否包含运费？",
                "reason": "需求未说明金额口径。",
                "impact": "影响金额规则。",
                "source": f"{document['doc']}#{section['path']}",
                "related_rule_ids": ["BR-01"],
            }
        ],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "rule-analysis.json"
    draft_path.write_text(
        json.dumps(draft, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted_rules = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(draft_path),
        cwd=project,
    )
    assert submitted_rules.returncode == 0, submitted_rules.stderr
    finish_consistency(CLI, workspace, tmp_path)
    questions = json.loads(
        (workspace / "待确认问题清单.json").read_text(encoding="utf-8")
    )
    issue = questions["issues"][0]
    confirmations = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "question_set_sha256": questions["question_set_sha256"],
        "confirmed_by": "产品经理",
        "answers": [
            {
                "question_id": issue["id"],
                "fingerprint": issue["fingerprint"],
                "answer": "金额包含运费。",
            }
        ],
    }
    confirmations_path = tmp_path / "confirmations.json"
    confirmations_path.write_text(
        json.dumps(confirmations, ensure_ascii=False),
        encoding="utf-8",
    )
    confirmed = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(confirmations_path),
        cwd=project,
    )
    assert confirmed.returncode == 0, confirmed.stderr
    base = json.loads(
        (workspace / "confirmation-base.json").read_text(encoding="utf-8")
    )
    assert any(item.get("image_id") == image["image_id"] for item in base["rules"])
    confirmation_context = json.loads(
        (workspace / "confirmation-context.json").read_text(
            encoding="utf-8"
        )
    )
    assert confirmation_context["images"] == []
    assert confirmation_context["reviewed_images"][0]["decision"] == "accept"
    assert any(
        f"图片 {image['image_id']}" in item.get("path", "")
        for item in confirmation_context["documents"][0]["sections"]
    )
    prompt = (workspace / "prompt" / "rule-analysis.md").read_text(
        encoding="utf-8"
    )
    assert "不需要也不应重新查看原图" in prompt

    patch = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "补充确认金额口径。",
        "rule_updates": [
            {
                "rule_id": "BR-03",
                "text": "订单金额包含运费。",
                "type": "calculation",
                "source": {
                    "kind": "confirmed",
                    "doc": "确认记录.json",
                    "section": issue["id"],
                    "question_id": issue["id"],
                    "fingerprint": issue["fingerprint"],
                    "quote": "金额包含运费。",
                    "based_on": {
                        "doc": document["doc"],
                        "section": section["path"],
                        "quote": "订单金额必须大于 10。",
                    },
                },
                "authority": "A",
            }
        ],
        "rule_removals": [],
        "questions": [],
        "gaps": [],
        "conflicts": [],
    }
    patch_path = tmp_path / "rule-analysis.patch.json"
    patch_path.write_text(
        json.dumps(patch, ensure_ascii=False),
        encoding="utf-8",
    )
    patched = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(patch_path),
        cwd=project,
    )
    assert patched.returncode == 0, patched.stderr
    consistency_input = json.loads(
        (workspace / "consistency.input.json").read_text(encoding="utf-8")
    )
    image_section = f"图片 {image['image_id']}（视觉转写）"
    assert sum(
        1
        for rule in consistency_input["rules"]
        if rule.get("source_section") == image_section
    ) == 1
    assert len(
        {rule["rule_id"] for rule in consistency_input["rules"]}
    ) == len(consistency_input["rules"])
    finish_consistency(CLI, workspace, tmp_path)
    finalized = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finalized.returncode == 0, finalized.stderr
    assert json.loads(finalized.stdout)["package_status"] == "complete"


def test_confirm_accepts_filled_questions_xlsx_and_rejects_stale_input(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project, workspace, context, _, _ = _start_order_workspace(
        tmp_path,
        question_count=1,
    )
    questions_path = workspace / "待确认问题清单.xlsx"
    assert questions_path.is_file()
    assert not (workspace / "questions.xlsx").exists()
    assert not (workspace / "questions.csv").exists()
    with zipfile.ZipFile(questions_path) as archive:
        assert archive.testzip() is None
        assert {
            "[Content_Types].xml",
            "_rels/.rels",
            "xl/workbook.xml",
            "xl/styles.xml",
            "xl/worksheets/sheet1.xml",
        }.issubset(archive.namelist())
    rows = module._read_xlsx_rows(questions_path)
    headers = rows[0]
    id_index = headers.index("问题编号")
    fingerprint_index = headers.index("问题指纹")
    status_index = headers.index("确认状态")
    answer_index = headers.index("确认方案")
    reviewer_index = headers.index("确认人")
    assert rows[1][status_index] == "未确认"
    assert rows[1][answer_index] == ""
    rows[1][status_index] = "已确认"
    rows[1][answer_index] = "金额包含运费。"
    rows[1][reviewer_index] = "产品经理"
    filled_path = tmp_path / "filled-questions.xlsx"
    module._write_xlsx_rows(filled_path, headers, rows[1:])

    confirmed = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(filled_path),
        cwd=project,
    )
    assert confirmed.returncode == 0, confirmed.stderr
    recorded = json.loads(
        (workspace / "确认记录.json").read_text(encoding="utf-8")
    )
    assert recorded["answers"][0]["answer"] == "金额包含运费。"
    assert recorded["answers"][0]["confirmed_by"] == "产品经理"
    assert recorded["answers"][0]["confirmation_status"] == "confirmed"
    assert recorded["answers"][0]["confirmation_status_label"] == "已确认"
    assert recorded["answers"][0]["confirmed_at"]
    assert recorded["source_input"]["file_name"] == "filled-questions.xlsx"
    assert recorded["source_input"]["format"] == "xlsx"
    assert (
        recorded["source_input"]["sha256"]
        == module._file_sha256(filled_path)
    )

    stale = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "question_set_sha256": "stale-question-set",
        "answers": [
            {
                "question_id": rows[1][id_index],
                "fingerprint": rows[1][fingerprint_index],
                "answer": "金额不包含运费。",
                "confirmed_by": "产品经理",
            }
        ],
    }
    stale_path = tmp_path / "stale-confirmations.json"
    stale_path.write_text(
        json.dumps(stale, ensure_ascii=False),
        encoding="utf-8",
    )
    rejected = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(stale_path),
        cwd=project,
    )
    assert rejected.returncode == 2
    assert "question_set_sha256 is stale" in (
        rejected.stdout + rejected.stderr
    )


def test_question_workbook_prefills_action_and_suggested_resolution(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    _project, workspace, _, _, _ = _start_order_workspace(
        tmp_path,
        suggested_resolution="金额包含运费。",
    )
    rows = module._read_xlsx_rows(workspace / "待确认问题清单.xlsx")
    headers = rows[0]
    assert "确认时间" not in headers
    assert rows[1][headers.index("推荐处理")] == "建议直接确认"
    assert rows[1][headers.index("建议确认方案")] == "金额包含运费。"
    assert rows[1][headers.index("确认状态")] == "未确认"
    fallback = module._question_suggested_resolution(
        {"kind": "gap", "check_dimension": "concurrency"}
    )
    assert fallback.startswith("建议")
    assert "并发" in fallback


def test_confirm_requires_explicit_status_answer_and_reviewer(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project, workspace, _, _, _ = _start_order_workspace(tmp_path)

    missing_status, _ = _write_filled_questions_xlsx(
        module,
        workspace,
        tmp_path,
        status="",
        answer="金额包含运费。",
        reviewer="产品经理",
    )
    rejected = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(missing_status),
        cwd=project,
    )
    assert rejected.returncode == 2
    assert "confirmation_status must be one of" in rejected.stdout

    missing_answer, _ = _write_filled_questions_xlsx(
        module,
        workspace,
        tmp_path,
        status="已确认",
        reviewer="产品经理",
    )
    rejected = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(missing_answer),
        cwd=project,
    )
    assert rejected.returncode == 2
    assert "answer must not be empty" in rejected.stdout

    missing_reviewer, _ = _write_filled_questions_xlsx(
        module,
        workspace,
        tmp_path,
        status="已确认",
        answer="金额包含运费。",
    )
    rejected = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(missing_reviewer),
        cwd=project,
    )
    assert rejected.returncode == 2
    assert "confirmed_by is required" in rejected.stdout

    valid, _ = _write_filled_questions_xlsx(
        module,
        workspace,
        tmp_path,
        status="已确认",
        answer="金额包含运费。",
        reviewer="产品经理",
    )
    confirmed = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(valid),
        cwd=project,
    )
    assert confirmed.returncode == 0, confirmed.stderr
    payload = json.loads(confirmed.stdout)
    assert payload["confirmed"] is True
    assert payload["confirmed_answers"] == 1


def test_confirm_requirement_revision_skips_patch_and_blocks_final(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project, workspace, _, _, _ = _start_order_workspace(tmp_path)

    missing_note, _ = _write_filled_questions_xlsx(
        module,
        workspace,
        tmp_path,
        status="需修改需求",
    )
    rejected = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(missing_note),
        cwd=project,
    )
    assert rejected.returncode == 2
    assert "note must describe the required requirement change" in (
        rejected.stdout
    )

    revision, _ = _write_filled_questions_xlsx(
        module,
        workspace,
        tmp_path,
        status="需修改需求",
        note="补充金额是否包含运费的说明。",
    )
    recorded = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(revision),
        cwd=project,
    )
    assert recorded.returncode == 0, recorded.stderr
    payload = json.loads(recorded.stdout)
    assert payload["confirmed"] is False
    assert payload["needs_requirement_revision"] is True
    assert payload["next_action"]["kind"] == "requirement_revision"
    assert not (workspace / "confirmation-base.json").exists()
    assert not (workspace / "prompt" / "rule-analysis.md").exists()
    confirmation = json.loads(
        (workspace / "确认记录.json").read_text(encoding="utf-8")
    )
    assert confirmation["answers"][0]["confirmation_status"] == (
        "needs_requirement_revision"
    )
    assert "补充金额是否包含运费" in confirmation["answers"][0]["note"]
    manifest_after_confirm = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert (
        manifest_after_confirm["stages"]["collect"]["status"] == "pending"
    )
    status = run_cli(
        "status",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert status.returncode == 0, status.stderr
    status_payload = json.loads(status.stdout)
    assert status_payload["next_stage"] == "collect"
    assert status_payload["next_action"]["kind"] == "requirement_revision"

    finalized = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finalized.returncode == 0, finalized.stderr
    final_payload = json.loads(finalized.stdout)
    assert final_payload["package_status"] == "incomplete"
    assert final_payload["final_rules"] is False
    assert final_payload["needs_requirement_revision"] is True
    assert not (workspace / "最终规则.json").exists()
    recommendation = json.loads(
        (workspace / "评审建议.json").read_text(encoding="utf-8")
    )
    assert recommendation["recommended_mode"] == "revise"
    assert recommendation["needs_requirement_revision"] is True


def test_deferred_issue_stays_open_and_does_not_generate_patch(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project, workspace, _, _, _ = _start_order_workspace(tmp_path)
    deferred, _ = _write_filled_questions_xlsx(
        module,
        workspace,
        tmp_path,
        status="暂缓",
        note="等待产品补充口径。",
    )
    recorded = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(deferred),
        cwd=project,
    )
    assert recorded.returncode == 0, recorded.stderr
    payload = json.loads(recorded.stdout)
    assert payload["confirmed"] is False
    assert payload["deferred"] == 1
    assert not (workspace / "confirmation-base.json").exists()
    assert not (workspace / "prompt" / "rule-analysis.md").exists()

    finalized = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finalized.returncode == 0, finalized.stderr
    final_payload = json.loads(finalized.stdout)
    assert final_payload["package_status"] == "incomplete"
    assert final_payload["blocking_open_issues"] == 1
    assert final_payload["final_rules"] is False
    rows = module._read_xlsx_rows(workspace / "待确认问题清单.xlsx")
    headers = rows[0]
    assert rows[1][headers.index("确认状态")] == "暂缓"
    assert rows[1][headers.index("备注")] == "等待产品补充口径。"


def test_confirm_keeps_legacy_answer_column_compatibility(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project, workspace, _, _, _ = _start_order_workspace(tmp_path)
    rows = module._read_xlsx_rows(workspace / "待确认问题清单.xlsx")
    headers = rows[0]
    legacy_headers = headers[:10] + [
        "回答",
        "确认人",
        "确认时间",
        "备注",
    ]
    legacy_row = rows[1][:10] + [
        "金额包含运费。",
        "产品经理",
        "",
        "旧格式确认。",
    ]
    legacy_path = tmp_path / "legacy-questions.xlsx"
    module._write_xlsx_rows(legacy_path, legacy_headers, [legacy_row])

    confirmed = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(legacy_path),
        cwd=project,
    )
    assert confirmed.returncode == 0, confirmed.stderr
    recorded = json.loads(
        (workspace / "确认记录.json").read_text(encoding="utf-8")
    )
    assert recorded["answers"][0]["confirmation_status"] == "confirmed"
    assert recorded["answers"][0]["answer"] == "金额包含运费。"
    assert recorded["source_input"]["file_name"] == "legacy-questions.xlsx"


def test_confirm_rejects_nonstandard_xlsx_headers(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project, workspace, _, _, _ = _start_order_workspace(tmp_path)
    rows = module._read_xlsx_rows(workspace / "待确认问题清单.xlsx")
    headers = list(rows[0])
    headers[headers.index("备注")] = "修改说明"
    bad_path = tmp_path / "renamed-headers.xlsx"
    module._write_xlsx_rows(bad_path, headers, rows[1:])

    rejected = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(bad_path),
        cwd=project,
    )
    assert rejected.returncode == 2
    assert "表头不符合脚本模板" in rejected.stderr
    assert not (workspace / "确认记录.json").exists()


def test_mixed_confirmed_and_deferred_rows_only_patch_confirmed(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project, workspace, _, _, _ = _start_order_workspace(
        tmp_path,
        question_count=2,
    )
    rows = module._read_xlsx_rows(workspace / "待确认问题清单.xlsx")
    headers = rows[0]
    rows[1][headers.index("确认状态")] = "已确认"
    rows[1][headers.index("确认方案")] = "金额包含运费。"
    rows[1][headers.index("确认人")] = "产品经理"
    rows[2][headers.index("确认状态")] = "暂缓"
    rows[2][headers.index("备注")] = "等待业务确认。"
    filled_path = tmp_path / "mixed-questions.xlsx"
    module._write_xlsx_rows(filled_path, headers, rows[1:])

    confirmed = run_cli(
        "confirm",
        "--workspace",
        str(workspace),
        "--input",
        str(filled_path),
        cwd=project,
    )
    assert confirmed.returncode == 0, confirmed.stderr
    payload = json.loads(confirmed.stdout)
    assert payload["confirmed_answers"] == 1
    assert payload["total_confirmations"] == 1
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["confirmations"]["confirmed"] == 1
    assert manifest["confirmations"]["deferred"] == 1
    assert manifest["confirmation_patch"] == {
        "available": True,
        "answers": 1,
    }
    recorded = json.loads(
        (workspace / "确认记录.json").read_text(encoding="utf-8")
    )
    statuses = {
        item["confirmation_status"] for item in recorded["answers"]
    }
    assert statuses == {"confirmed", "deferred"}
    indexed_by_fingerprint, indexed_by_id = module._confirmation_index(
        recorded
    )
    assert len(indexed_by_fingerprint) == 1
    assert len(indexed_by_id) == 1
    assert next(iter(indexed_by_fingerprint.values()))[
        "confirmation_status"
    ] == "confirmed"


def test_question_collection_keeps_distinct_items_with_same_related_rules(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    (tmp_path / "rule-analysis.json").write_text(
        json.dumps(
            {
                "rules": [],
                "questions": [
                    {
                        "text": "线路编号是否唯一？",
                        "source": "doc.md#导出",
                        "related_rule_ids": ["BR-32"],
                    },
                    {
                        "text": "方案编号是否由更多字段唯一确定？",
                        "source": "doc.md#导出",
                        "related_rule_ids": ["BR-32"],
                    },
                ],
                "gaps": [
                    {
                        "kind": "implicit",
                        "desc": "并发写入缺少互斥定义。",
                        "reason": "文档未定义并发控制。",
                        "check_dimension": "concurrency",
                        "affected_rule_ids": ["BR-07", "BR-15"],
                    },
                    {
                        "kind": "missing",
                        "desc": "查询响应时效无测量条件。",
                        "reason": "文档未给出数据量与时延要求。",
                        "check_dimension": "performance",
                        "affected_rule_ids": ["BR-07", "BR-15"],
                    },
                ],
                "conflicts": [
                    {
                        "topic": "重叠放行条件冲突",
                        "kind": "cross_section",
                        "severity": "silent",
                        "rule_ids": ["BR-11", "BR-29"],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    issues = module._collect_question_issues(tmp_path, {})

    assert len(issues) == 5
    assert {item["text"] for item in issues} == {
        "线路编号是否唯一？",
        "方案编号是否由更多字段唯一确定？",
        "并发写入缺少互斥定义。",
        "查询响应时效无测量条件。",
        "重叠放行条件冲突",
    }


def test_grounding_rejects_numeric_substrings_and_chinese_numeral_changes() -> None:
    module = load_cli_module()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": (
                            "订单金额不得超过150元。\n"
                            "比例不得超过百分之五十。"
                        ),
                    }
                ],
            }
        ],
    }

    bad_numeric = {
        "schema_version": 1,
        "context_id": "context-01",
        "rules": [
            {
                "text": "订单金额不得超过50元。",
                "source": {
                    "doc": "doc.md",
                    "section": "规则",
                    "quote": "订单金额不得超过150元。",
                },
            }
        ],
    }
    _, _, errors, _ = module._normalize_rule_analysis(
        bad_numeric,
        context,
    )
    assert any("token '50'" in error for error in errors)

    bad_constraint = {
        "schema_version": 1,
        "context_id": "context-01",
        "rules": [
            {
                "text": "订单金额超过限额。",
                "source": {
                    "doc": "doc.md",
                    "section": "规则",
                    "quote": "订单金额不得超过150元。",
                },
                "constraints": [
                    {
                        "field": "amount",
                        "operator": "max",
                        "values": ["50"],
                    }
                ],
            }
        ],
    }
    _, _, errors, _ = module._normalize_rule_analysis(
        bad_constraint,
        context,
    )
    assert any("token '50'" in error for error in errors)

    bad_chinese = {
        "schema_version": 1,
        "context_id": "context-01",
        "rules": [
            {
                "text": "比例不得超过百分之三十。",
                "source": {
                    "doc": "doc.md",
                    "section": "规则",
                    "quote": "比例不得超过百分之五十。",
                },
            }
        ],
    }
    _, _, errors, _ = module._normalize_rule_analysis(
        bad_chinese,
        context,
    )
    assert any("百分之三十" in error for error in errors)

    valid = {
        "schema_version": 1,
        "context_id": "context-01",
        "rules": [
            {
                "text": "订单金额不得超过150元。",
                "source": {
                    "doc": "doc.md",
                    "section": "规则",
                    "quote": "订单金额不得超过150元。",
                },
                "constraints": [
                    {
                        "field": "amount",
                        "operator": "max",
                        "values": ["150"],
                    }
                ],
            }
        ],
    }
    _, _, errors, _ = module._normalize_rule_analysis(valid, context)
    assert errors == []

    assert module._token_occurs_in_text(
        "100",
        "金额不得超过100.",
    )
    assert module._token_occurs_in_text(
        "100",
        "金额为100, 200",
    )
    assert not module._token_occurs_in_text(
        "100",
        "金额不得超过100.5",
    )
    assert "万一" not in module._text_tokens("万一失败则重试")
    assert "千万" not in module._text_tokens("千万不要重试")
    assert "百分之三十" in module._text_tokens("不得超过百分之三十")
    assert "五" in module._text_tokens("数量为五")
    assert "第三" not in module._text_tokens("第三方渠道")
    assert "每一次" not in module._text_tokens("每一次都重试")
    assert "每一天" not in module._text_tokens("每一天都执行")
    assert "第三条" in module._text_tokens("执行第三条规则")


def test_authority_a_requires_grounded_concrete_content() -> None:
    module = load_cli_module()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "背景",
                        "number": None,
                        "text": "订单需要处理。",
                    }
                ],
            }
        ],
    }
    normalized, _, errors, warnings = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "text": "订单需要处理。",
                    "source": {
                        "doc": "doc.md",
                        "section": "背景",
                        "quote": "订单需要处理。",
                    },
                    "authority": "A",
                }
            ],
        },
        context,
    )

    assert errors == []
    assert normalized["rules"][0]["authority"] == "B"
    assert any("authority=A downgraded to B" in item for item in warnings)

    normalized, _, errors, warnings = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "text": "订单需要处理。",
                    "source": {
                        "doc": "doc.md",
                        "section": "背景",
                        "quote": "订单需要处理。",
                    },
                    "authority": "C",
                }
            ],
        },
        context,
    )
    assert errors == []
    assert normalized["rules"][0]["authority"] == "B"
    assert any("authority='C' downgraded to B" in item for item in warnings)


def test_rule_array_limits_text_length_and_schema_are_enforced() -> None:
    module = load_cli_module()
    long_text = "规则" * 260
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": long_text,
                    }
                ],
            }
        ],
    }
    relation = {
        "assertion_kind": "body_field",
        "target": "result",
        "op": "eq",
        "expect": {"$response": "value"},
        "where": {},
        "wait_ms": 0,
        "description": "规则关系",
        "evidence": "规则",
    }
    constraints = [
        {
            "field": "status",
            "operator": "in",
            "values": ["规则"] * 21,
            "exhaustive": True,
        }
    ] + [
        {
            "field": f"field_{index}",
            "operator": "other",
            "values": [],
        }
        for index in range(50)
    ]
    _, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "text": long_text,
                    "source": {
                        "doc": "doc.md",
                        "section": "规则",
                        "quote": long_text,
                    },
                    "entities": [f"e{i}" for i in range(51)],
                    "fields": [f"f{i}" for i in range(51)],
                    "constraints": constraints,
                    "relations": [
                        {**relation, "relation_id": f"RR-{i:02d}"}
                        for i in range(21)
                    ],
                }
            ],
        },
        context,
    )

    assert any(".text exceeds limit" in item for item in errors)
    assert any(".entities exceeds limit" in item for item in errors)
    assert any(".fields exceeds limit" in item for item in errors)
    assert any(".constraints exceeds limit" in item for item in errors)
    assert any(".relations exceeds limit" in item for item in errors)
    assert any(".values exceeds limit" in item for item in errors)

    schema = module._rule_analysis_schema()
    rule_properties = schema["properties"]["rules"]["items"]["properties"]
    assert rule_properties["text"]["maxLength"] == module.MAX_RULE_TEXT_CHARS
    assert (
        rule_properties["entities"]["maxItems"] == module.MAX_RULE_ENTITIES
    )
    assert rule_properties["fields"]["maxItems"] == module.MAX_RULE_FIELDS
    assert (
        rule_properties["constraints"]["maxItems"]
        == module.MAX_RULE_CONSTRAINTS
    )
    assert (
        rule_properties["constraints"]["items"]["properties"]["values"][
            "maxItems"
        ]
        == module.MAX_CONSTRAINT_VALUES
    )
    assert (
        rule_properties["relations"]["maxItems"]
        == module.MAX_RULE_RELATIONS
    )
    assert schema["properties"]["gaps"]["items"]["properties"]["kind"][
        "enum"
    ] == sorted(module.GAP_KINDS)


def test_identical_rules_are_deduplicated_and_ids_must_be_sequential() -> None:
    module = load_cli_module()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": "订单金额必须大于 10。",
                    }
                ],
            }
        ],
    }
    duplicate = {
        "text": "订单金额必须大于 10。",
        "source": {
            "doc": "doc.md",
            "section": "规则",
            "quote": "订单金额必须大于 10。",
        },
    }
    normalized, _, errors, warnings = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {**duplicate, "rule_id": "BR-01"},
                {**duplicate, "rule_id": "BR-02"},
            ],
        },
        context,
    )
    assert errors == []
    assert len(normalized["rules"]) == 1
    assert normalized["rules"][0]["rule_id"] == "BR-01"
    assert any("duplicate rule collapsed" in item for item in warnings)

    normalized, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [{**duplicate, "rule_id": "BR-05"}],
        },
        context,
    )
    assert any("breaks sequential numbering" in item for item in errors)
    assert normalized["rules"][0]["rule_id"] == "BR-01"

    constraint = {
        "field": "amount",
        "operator": "min",
        "values": ["10"],
    }
    normalized, _, errors, warnings = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    **duplicate,
                    "constraints": [constraint, dict(constraint)],
                }
            ],
        },
        context,
    )
    assert errors == []
    assert len(normalized["rules"][0]["constraints"]) == 1
    assert any("duplicate constraint collapsed" in item for item in warnings)


def test_internal_normalization_preserves_rule_id_gaps() -> None:
    module = load_cli_module()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": "金额大于 10。金额小于 100。",
                    }
                ],
            }
        ],
    }
    normalized, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "rule_id": "BR-01",
                    "text": "金额大于 10。",
                    "source": {
                        "doc": "doc.md",
                        "section": "规则",
                        "quote": "金额大于 10。",
                    },
                },
                {
                    "rule_id": "BR-03",
                    "text": "金额小于 100。",
                    "source": {
                        "doc": "doc.md",
                        "section": "规则",
                        "quote": "金额小于 100。",
                    },
                },
            ],
        },
        context,
        enforce_sequential_ids=False,
    )

    assert errors == []
    assert [rule["rule_id"] for rule in normalized["rules"]] == [
        "BR-01",
        "BR-03",
    ]


def test_questions_and_gaps_runtime_validation() -> None:
    module = load_cli_module()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": "订单金额必须大于 10。",
                    }
                ],
            }
        ],
    }
    draft = {
        "schema_version": 1,
        "context_id": "context-01",
        "rules": [
            {
                "rule_id": "BR-01",
                "text": "订单金额必须大于 10。",
                "source": {
                    "doc": "doc.md",
                    "section": "规则",
                    "quote": "订单金额必须大于 10。",
                },
            }
        ],
        "questions": [
            {"id": "Q-01", "text": "第一个问题"},
            {"id": "Q-01", "text": "第二个问题"},
            {"id": "Q-03", "text": ""},
            {
                "id": "Q-04",
                "text": "未知规则问题",
                "related_rule_ids": ["BR-99"],
            },
        ],
        "gaps": [
            {
                "kind": "mystery",
                "desc": "",
                "reason": "",
            },
            {
                "kind": "implicit",
                "desc": "缺少隐含假设",
                "reason": "未说明前提",
            },
            {
                "kind": "missing",
                "desc": "未知规则缺口",
                "reason": "关联了不存在的规则",
                "check_dimension": "boundary",
                "affected_rule_ids": ["BR-99"],
            },
        ],
        "conflicts": [
            {
                "topic": "未知引用冲突",
                "kind": "value",
                "severity": "silent",
                "rule_ids": ["BR-99"],
            }
        ],
    }
    _, _, errors, _ = module._normalize_rule_analysis(
        draft,
        context,
    )

    assert "questions[1].id is duplicated: Q-01" in errors
    assert "questions[2].text is required" in errors
    assert any(
        "questions[3].related_rule_ids references unknown" in item
        for item in errors
    )
    assert "gaps[0].kind is unsupported: 'mystery'" in errors
    assert "gaps[0].desc is required" in errors
    assert "gaps[0].reason is required" in errors
    assert "gaps[1].check_dimension is required when kind=implicit" in errors
    assert any(
        "gaps[2].affected_rule_ids references unknown" in item
        for item in errors
    )
    assert any(
        "conflicts[0].rule_ids references unknown" in item
        for item in errors
    )

    _, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "text": "订单金额必须大于 10。",
                    "source": {
                        "doc": "doc.md",
                        "section": "规则",
                        "quote": "订单金额必须大于 10。",
                    },
                    "constraints": [
                        {
                            "field": "amount",
                            "operator": "in",
                            "values": ["10"],
                        }
                    ],
                }
            ],
        },
        context,
    )
    assert any("requires boolean exhaustive" in item for item in errors)


def test_consistency_validation_enforces_group_count_and_size() -> None:
    module = load_cli_module()
    source = {
        "context_id": "context-01",
        "rules": [
            {"rule_id": f"BR-{index:02d}", "text": str(index)}
            for index in range(1, 33)
        ],
    }
    dimensions = [
        "field",
        "entity",
        "action",
        "metric",
        "premise_chain",
        "caliber_chain",
    ]
    rule_ids = [rule["rule_id"] for rule in source["rules"]]
    groups = [
        {
            "key": f"group-{index:02d}",
            "dimension": dimensions[index % len(dimensions)],
            "rule_ids": rule_ids,
            "relations_checked": [
                "mutual_exclusion",
                "redundancy",
                "gap",
                "mismatch",
            ],
            "conclusion": "clean",
            "note": "固定夹具。",
        }
        for index in range(8)
    ]
    scan = {
        "schema_version": 1,
        "context_id": "context-01",
        "summary": "field/entity/action/metric/premise_chain/caliber_chain",
        "groups": groups,
        "conflicts": [],
        "questions": [],
    }
    assert module._validate_consistency(scan, source) == []

    too_few = {**scan, "groups": groups[:1]}
    errors = module._validate_consistency(too_few, source)
    assert "groups count is below minimum: 1 < 8" in errors

    singleton = json.loads(json.dumps(scan, ensure_ascii=False))
    singleton["groups"][0]["rule_ids"] = ["BR-01"]
    errors = module._validate_consistency(singleton, source)
    assert (
        "groups[0].rule_ids must contain at least 2 distinct rules" in errors
    )

    small_source = {
        "context_id": "context-01",
        "rules": [
            {"rule_id": "BR-01", "text": "规则一"},
            {"rule_id": "BR-02", "text": "规则二"},
        ],
    }
    small_scan = {
        "schema_version": 1,
        "context_id": "context-01",
        "summary": (
            "field、entity、action、metric、premise_chain、caliber_chain "
            "均已说明；规则均为孤立规则。"
        ),
        "groups": [],
        "conflicts": [],
        "questions": [],
    }
    errors = module._validate_consistency(small_scan, small_source)
    assert (
        "groups do not cover all input rule ids: BR-01, BR-02" in errors
    )


def test_framework_conflicts_cover_enum_ranges_and_error_codes() -> None:
    module = load_cli_module()
    evidence = [
        {"rule_id": "BR-01", "rule_key": "k1"},
        {"rule_id": "BR-02", "rule_key": "k2"},
    ]

    def rule(
        rule_id: str,
        field: str,
        operator: str,
        values: list[str],
        *,
        error_code: str = "",
        exhaustive: bool | None = None,
    ) -> dict:
        return {
            "rule_id": rule_id,
            "text": "冲突夹具",
            "constraints": [
                {
                    "field": field,
                    "operator": operator,
                    "values": values,
                    "condition": "",
                    "error_code": error_code,
                    "exhaustive": exhaustive,
                }
            ],
        }

    conflicts, _ = module._framework_conflicts(
        [
            rule("BR-01", "status", "eq", ["draft"]),
            rule(
                "BR-02",
                "status",
                "in",
                ["pending", "paid"],
                exhaustive=True,
            ),
        ],
        evidence,
    )
    assert len(conflicts) == 1
    assert "outside IN values" in conflicts[0]["reason"]

    conflicts, _ = module._framework_conflicts(
        [
            rule("BR-01", "amount", "between", ["10", "20"]),
            rule("BR-02", "amount", "min", ["30"]),
        ],
        evidence,
    )
    assert len(conflicts) == 1
    assert "below min" in conflicts[0]["reason"]

    conflicts, _ = module._framework_conflicts(
        [
            rule(
                "BR-01",
                "status",
                "in",
                ["a", "b"],
                exhaustive=True,
            ),
            rule(
                "BR-02",
                "status",
                "not_in",
                ["a", "b"],
                exhaustive=False,
            ),
        ],
        evidence,
    )
    assert len(conflicts) == 1
    assert "no value left after not_in" in conflicts[0]["reason"]

    conflicts, _ = module._framework_conflicts(
        [
            rule("BR-01", "amount", "required", [], error_code="E001"),
            rule("BR-02", "amount", "required", [], error_code="E002"),
        ],
        evidence,
    )
    assert len(conflicts) == 1
    assert "conflicting error codes" in conflicts[0]["reason"]


def test_invalid_consistency_scan_returns_errors_without_crashing(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    manifest = {
        "schema_version": 1,
        "analysis_id": "consistency-error",
        "package_status": "complete",
        "stages": {
            stage: {"status": "complete", "updated_at": None, "artifacts": {}}
            for stage in module.STAGES
        },
    }
    (workspace / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )
    (workspace / "consistency.input.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "context_id": "context-01",
                "input_sha256": "hash",
                "rules": [{"rule_id": "BR-01", "text": "规则"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    bad_scan = tmp_path / "bad-consistency.json"
    bad_scan.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "context_id": "wrong-context",
                "summary": "",
                "groups": [],
                "conflicts": [],
                "questions": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = run_cli(
        "ingest-consistency",
        "--workspace",
        str(workspace),
        "--input",
        str(bad_scan),
    )

    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["ingested"] is False
    assert payload["errors"]
    updated = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert updated["stages"]["consistency"]["status"] == "failed"
    assert updated["stages"]["finalize"]["status"] == "pending"


def test_collect_populates_structure_warnings(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    requirements = project / "requirements.md"
    requirements.write_text(
        "覆盖页面：P-03、P-04、P-05\n\n"
        + "注册字段校验与异常处理。" * 200,
        encoding="utf-8",
    )

    started = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirements),
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = Path(json.loads(started.stdout)["workspace"])
    context = json.loads(
        (workspace / "context.json").read_text(encoding="utf-8")
    )
    warnings = context["warnings"]

    assert any(item.startswith("sections_collapsed:") for item in warnings)
    assert any(item.startswith("section_path_flat:") for item in warnings)
    assert any(
        item.startswith("declared_scope_uncovered:")
        and "P-03,P-04,P-05" in item
        for item in warnings
    )


def test_duplicate_section_path_resolves_by_quote() -> None:
    module = load_cli_module()
    sections = module._split_sections(
        "# 订单\n\n## 校验\n\n第一段内容。\n\n## 校验\n\n第二段内容。\n",
        "doc.md",
    )
    warnings = module._document_structure_warnings("doc.md", sections)
    assert any(
        "duplicate_section_path:doc.md#订单 > 校验" in item
        for item in warnings
    )
    context = {
        "context_id": "context-01",
        "documents": [{"doc": "doc.md", "sections": sections}],
    }
    resolved = module._find_section(
        context,
        "doc.md",
        "订单 > 校验",
        quote="第二段内容。",
    )
    assert resolved is not None
    assert resolved["text"] == "第二段内容。"

    _, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "text": "第二段内容。",
                    "source": {
                        "doc": "doc.md",
                        "section": "订单 > 校验",
                        "quote": "第二段内容。",
                    },
                }
            ],
        },
        context,
    )
    assert errors == []


def test_chunk_merge_maps_rule_ids_per_source_chunk() -> None:
    module = load_cli_module()
    drafts = [
        {
            "chunk_id": "CHUNK-01",
            "context_id": "context-01",
            "rules": [
                {
                    "rule_id": "BR-01",
                    "text": "规则一",
                    "source": {"doc": "doc.md", "quote": "规则一"},
                }
            ],
            "questions": [],
            "gaps": [],
            "conflicts": [],
        },
        {
            "chunk_id": "CHUNK-02",
            "context_id": "context-01",
            "rules": [
                {
                    "rule_id": "BR-01",
                    "text": "规则二",
                    "source": {"doc": "doc.md", "quote": "规则二"},
                },
                {
                    "rule_id": "BR-02",
                    "text": "规则三",
                    "source": {"doc": "doc.md", "quote": "规则三"},
                },
            ],
            "questions": [
                {
                    "id": "Q-01",
                    "text": "关联两个本地规则",
                    "related_rule_ids": ["BR-01", "BR-02"],
                }
            ],
            "gaps": [
                {
                    "kind": "missing",
                    "desc": "关联一个本地规则",
                    "reason": "测试",
                    "check_dimension": "boundary",
                    "affected_rule_ids": ["BR-01"],
                }
            ],
            "conflicts": [
                {
                    "topic": "跨本地规则冲突",
                    "kind": "value",
                    "severity": "silent",
                    "rule_ids": ["BR-01", "BR-02"],
                }
            ],
        },
    ]
    merged, errors = module._merge_chunk_drafts(
        drafts,
        {"context_id": "context-01"},
        {"CHUNK-01", "CHUNK-02"},
    )

    assert errors == []
    assert [
        (rule["rule_id"], rule["text"]) for rule in merged["rules"]
    ] == [
        ("BR-01", "规则一"),
        ("BR-02", "规则二"),
        ("BR-03", "规则三"),
    ]
    assert merged["questions"][0]["related_rule_ids"] == [
        "BR-02",
        "BR-03",
    ]
    assert merged["gaps"][0]["affected_rule_ids"] == ["BR-02"]
    assert merged["conflicts"][0]["rule_ids"] == ["BR-02", "BR-03"]

    drafts[1]["conflicts"][0]["rule_ids"] = ["BR-99"]
    _, errors = module._merge_chunk_drafts(
        drafts,
        {"context_id": "context-01"},
        {"CHUNK-01", "CHUNK-02"},
    )
    assert (
        "chunk[1].conflicts[0] references unknown local rule id: BR-99"
        in errors
    )


def test_single_document_source_doc_and_based_on_doc_are_optional() -> None:
    module = load_cli_module()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": "订单金额必须大于 10。",
                    }
                ],
            }
        ],
    }
    normalized, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "text": "订单金额必须大于 10。",
                    "source": {
                        "section": "规则",
                        "quote": "订单金额必须大于 10。",
                    },
                }
            ],
        },
        context,
    )
    assert errors == []
    assert normalized["rules"][0]["source"]["doc"] == "doc.md"

    confirmations = {
        "schema_version": 1,
        "answers": [
            {
                "question_id": "Q-01",
                "fingerprint": "IQ-confirmed",
                "confirmation_status": "confirmed",
                "answer": "金额包含运费。",
                "confirmed_by": "产品经理",
                "confirmed_at": "2026-12-18T00:00:00+00:00",
            }
        ],
    }
    normalized, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "text": "金额包含运费。",
                    "source": {
                        "kind": "confirmed",
                        "section": "Q-01",
                        "question_id": "Q-01",
                        "fingerprint": "IQ-confirmed",
                        "quote": "金额包含运费。",
                        "based_on": {
                            "section": "规则",
                            "quote": "订单金额必须大于 10。",
                        },
                    },
                }
            ],
        },
        context,
        confirmations,
    )
    assert errors == []
    assert normalized["rules"][0]["source"]["doc"] == "确认记录.json"
    assert normalized["rules"][0]["source"]["based_on"]["doc"] == "doc.md"

    multi_document_context = {
        "context_id": "context-01",
        "documents": [
            context["documents"][0],
            {
                "doc": "other.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": "其他规则。",
                    }
                ],
            },
        ],
    }
    _, _, errors, _ = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                {
                    "text": "订单金额必须大于 10。",
                    "source": {
                        "section": "规则",
                        "quote": "订单金额必须大于 10。",
                    },
                }
            ],
        },
        multi_document_context,
    )
    assert (
        "rules[0].source.doc is required when context has multiple documents"
        in errors
    )


def test_rule_prompt_selects_combined_schema_only_when_images_exist() -> None:
    module = load_cli_module()
    schema = module._rule_analysis_schema()
    image_schema = module._image_schema()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {"path": "规则", "number": None, "text": "规则"}
                ],
            }
        ],
        "images": [{"image_id": "IMG-001"}],
    }
    prompt = module._prompt_markdown(context, schema, image_schema)

    assert "输出格式（CombinedAnalysis）" in prompt
    assert '"title":"CombinedAnalysis"' in prompt
    assert "若 context 中列出了图片" in prompt
    assert "不要默认通读" in prompt
    assert '"documents":[{"doc":' in prompt


def test_validate_command_checks_rule_analysis_without_writing(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    requirements = project / "requirements.md"
    requirements.write_text(
        "# 需求\n\n订单金额必须大于 10。\n",
        encoding="utf-8",
    )
    started = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirements),
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = Path(json.loads(started.stdout)["workspace"])
    context = json.loads(
        (workspace / "context.json").read_text(encoding="utf-8")
    )
    document = context["documents"][0]
    section = document["sections"][0]
    candidate = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "rules": [
            {
                "text": "订单金额必须大于 10。",
                "source": {
                    "section": section["path"],
                    "quote": "订单金额必须大于 10。",
                },
            }
        ],
    }
    candidate_path = tmp_path / "candidate-rules.json"
    candidate_path.write_text(
        json.dumps(candidate, ensure_ascii=False),
        encoding="utf-8",
    )
    manifest_path = workspace / "manifest.json"
    manifest_before = manifest_path.read_bytes()

    validated = run_cli(
        "validate",
        "--workspace",
        str(workspace),
        "--input",
        str(candidate_path),
        cwd=project,
    )
    assert validated.returncode == 0, validated.stderr
    payload = json.loads(validated.stdout)
    assert payload["valid"] is True
    assert payload["kind"] == "rule_analysis"
    assert payload["rules"] == 1
    assert manifest_path.read_bytes() == manifest_before
    assert not (workspace / "rule-analysis.input.json").exists()

    candidate["rules"][0]["source"]["doc"] = "missing.md"
    candidate_path.write_text(
        json.dumps(candidate, ensure_ascii=False),
        encoding="utf-8",
    )
    rejected = run_cli(
        "validate",
        "--workspace",
        str(workspace),
        "--input",
        str(candidate_path),
        cwd=project,
    )
    assert rejected.returncode == 2
    rejected_payload = json.loads(rejected.stdout)
    assert rejected_payload["valid"] is False
    assert rejected_payload["errors"]
    assert not (workspace / "rule-analysis.input.json").exists()


def test_validate_command_checks_consistency_without_writing(
    tmp_path: Path,
) -> None:
    project, workspace, _, _, _ = _start_order_workspace(tmp_path)
    source = json.loads(
        (workspace / "consistency.input.json").read_text(encoding="utf-8")
    )
    rule_id = source["rules"][0]["rule_id"]
    candidate = {
        "schema_version": 1,
        "context_id": source["context_id"],
        "summary": (
            "field、entity、action、metric、premise_chain、caliber_chain "
            f"均已说明；覆盖 {rule_id}。"
        ),
        "groups": [],
        "conflicts": [],
        "questions": [],
    }
    candidate_path = tmp_path / "candidate-consistency.json"
    candidate_path.write_text(
        json.dumps(candidate, ensure_ascii=False),
        encoding="utf-8",
    )
    scan_path = workspace / "consistency.scan.json"
    scan_before = scan_path.read_bytes()

    validated = run_cli(
        "validate",
        "--workspace",
        str(workspace),
        "--input",
        str(candidate_path),
        cwd=project,
    )
    assert validated.returncode == 0, validated.stderr
    payload = json.loads(validated.stdout)
    assert payload["valid"] is True
    assert payload["kind"] == "consistency"
    assert payload["groups"] == 0
    assert scan_path.read_bytes() == scan_before

    candidate["context_id"] = "wrong-context"
    candidate_path.write_text(
        json.dumps(candidate, ensure_ascii=False),
        encoding="utf-8",
    )
    rejected = run_cli(
        "validate",
        "--workspace",
        str(workspace),
        "--input",
        str(candidate_path),
        cwd=project,
    )
    assert rejected.returncode == 2
    assert json.loads(rejected.stdout)["valid"] is False
    assert scan_path.read_bytes() == scan_before


def test_declared_pages_recognizes_requirement_scope_only() -> None:
    module = load_cli_module()
    sections = [
        {
            "path": "需求范围",
            "number": None,
            "text": "覆盖页面：P-01、P-02",
        },
        {
            "path": "本次不做",
            "number": None,
            "text": "覆盖页面：P-03、P-04",
        },
    ]
    warnings = module._document_structure_warnings("doc.md", sections)

    assert (
        "declared_scope_uncovered:doc.md:P-01,P-02" in warnings
    )
    assert all(
        "P-03" not in warning and "P-04" not in warning
        for warning in warnings
    )


def test_failed_images_are_excluded_from_visual_context(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project = tmp_path / "project"
    project.mkdir()
    requirements = project / "requirements.md"
    requirements.write_text(
        "# 需求\n\n![缺失图片](missing.png)\n\n订单金额必须大于 10。\n",
        encoding="utf-8",
    )

    started = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirements),
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = Path(json.loads(started.stdout)["workspace"])
    context = json.loads(
        (workspace / "context.json").read_text(encoding="utf-8")
    )
    images = json.loads(
        (workspace / "images.json").read_text(encoding="utf-8")
    )
    failed = images["images"][0]
    assert failed["status"] == "failed"
    assert context["images"] == []
    prompt = (workspace / "prompt" / "rule-analysis.md").read_text(
        encoding="utf-8"
    )
    assert "当前文档没有图片" in prompt
    assert '"title":"CombinedAnalysis"' not in prompt

    errors, observed = module._validate_image_observations(
        {
            "schema_version": 1,
            "context_id": context["context_id"],
            "images": [
                {
                    "image_id": failed["image_id"],
                    "sha256": "",
                    "relevance": "decorative",
                    "confidence": 0.0,
                    "candidate_rules": [],
                    "complete": True,
                    "uncertainty": [],
                }
            ],
        },
        images,
    )
    assert errors == []
    assert observed == {}


def _start_two_rule_baseline(
    tmp_path: Path,
) -> tuple[Path, Path, dict, dict, Path]:
    project = tmp_path / "project"
    project.mkdir()
    requirements = project / "requirements.md"
    requirements.write_text(
        "# 订单\n\n## 金额\n\n"
        "订单金额必须大于 10。订单金额必须小于 100。\n",
        encoding="utf-8",
    )
    started = run_cli(
        "start",
        "--input",
        str(requirements),
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = Path(json.loads(started.stdout)["workspace"])
    context = json.loads(
        (workspace / "context.json").read_text(encoding="utf-8")
    )
    document = context["documents"][0]
    section = next(
        item for item in document["sections"] if item["text"].strip()
    )
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "金额下限规则。",
        "rules": [
            {
                "rule_id": "BR-01",
                "text": "订单金额必须大于 10。",
                "source": {
                    "doc": document["doc"],
                    "section": section["path"],
                    "quote": "订单金额必须大于 10。",
                    "kind": "explicit",
                },
            }
        ],
        "questions": [
            {
                "id": "Q-01",
                "text": "金额是否包含运费？",
                "reason": "需求未说明金额口径。",
                "impact": "影响金额规则。",
                "source": f"{document['doc']}#{section['path']}",
                "related_rule_ids": ["BR-01"],
                "suggested_resolution": "请确认金额是否包含运费。",
            }
        ],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "baseline-draft.json"
    draft_path.write_text(
        json.dumps(draft, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(draft_path),
        cwd=project,
    )
    assert submitted.returncode == 0, submitted.stderr
    finish_consistency(CLI, workspace, tmp_path)
    return project, workspace, context, document, requirements


def test_baseline_review_uses_patch_mode_and_preserves_rule_ids(
    tmp_path: Path,
) -> None:
    project, parent, context, document, requirements = (
        _start_two_rule_baseline(tmp_path)
    )
    parent_manifest = json.loads(
        (parent / "manifest.json").read_text(encoding="utf-8")
    )
    assert parent_manifest["current_baseline_sha256"]

    started = run_cli(
        "start",
        "--input",
        str(requirements),
        "--mode",
        "review",
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    started_payload = json.loads(started.stdout)
    assert started_payload["created"] is True
    assert started_payload["analysis_mode"] == "review"
    workspace = Path(started_payload["workspace"])
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["analysis_mode"] == "review"
    assert manifest["baseline_sha256"] == parent_manifest[
        "current_baseline_sha256"
    ]
    prompt = (workspace / "prompt" / "rule-analysis.md").read_text(
        encoding="utf-8"
    )
    assert "基线复核模式（Patch Only）" in prompt
    assert "BaselineReviewPatch" in prompt

    section = next(
        item
        for item in document["sections"]
        if item["text"].strip()
    )
    patch = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "baseline_sha256": manifest["baseline_sha256"],
        "summary": "补充金额上限并关闭金额口径问题。",
        "rule_changes": [
            {
                "action": "add",
                "rule_id": None,
                "rule": {
                    "text": "订单金额必须小于 100。",
                    "type": "business_constraint",
                    "source": {
                        "doc": document["doc"],
                        "section": section["path"],
                        "quote": "订单金额必须小于 100。",
                        "kind": "explicit",
                    },
                },
                "change_reason": "复核补齐原文中的金额上限规则。",
            }
        ],
        "issue_changes": [
            {
                "action": "resolve",
                "kind": "question",
                "fingerprint": json.loads(
                    (parent / "待确认问题清单.json").read_text(
                        encoding="utf-8"
                    )
                )["issues"][0]["fingerprint"],
                "change_reason": "本轮复核确认无需保留该问题。",
            }
        ],
    }
    patch_path = tmp_path / "baseline-review.patch.json"
    patch_path.write_text(
        json.dumps(patch, ensure_ascii=False),
        encoding="utf-8",
    )
    validated = run_cli(
        "validate",
        "--workspace",
        str(workspace),
        "--input",
        str(patch_path),
        cwd=project,
    )
    assert validated.returncode == 0, validated.stderr
    assert json.loads(validated.stdout)["kind"] == "baseline_review"
    submitted = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(patch_path),
        cwd=project,
    )
    assert submitted.returncode == 0, submitted.stderr
    normalized = json.loads(
        (workspace / "rule-analysis.json").read_text(encoding="utf-8")
    )
    assert [item["rule_id"] for item in normalized["rules"]] == [
        "BR-01",
        "BR-02",
    ]

    finish_consistency(CLI, workspace, tmp_path)
    comparison = json.loads(
        (workspace / "版本对比.json").read_text(encoding="utf-8")
    )
    assert comparison["schema_version"] == 2
    assert [item["rule_id"] for item in comparison["rules"]["added"]] == [
        "BR-02"
    ]
    assert comparison["rules"]["unchanged"] == ["BR-01"]
    assert comparison["issues"]["removed"][0]["fingerprint"]

    finalized = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finalized.returncode == 0, finalized.stderr
    final_rules = json.loads(
        (workspace / "最终规则.json").read_text(encoding="utf-8")
    )
    assert [item["rule_id"] for item in final_rules["rules"]] == [
        "BR-01",
        "BR-02",
    ]


def test_full_mode_requires_reason_and_injects_baseline(
    tmp_path: Path,
) -> None:
    project, _, _, _, requirements = _start_two_rule_baseline(tmp_path)
    reused = run_cli(
        "start",
        "--input",
        str(requirements),
        cwd=project,
    )
    assert reused.returncode == 0, reused.stderr
    assert json.loads(reused.stdout)["reused"] is True

    without_reason = run_cli(
        "start",
        "--input",
        str(requirements),
        "--mode",
        "full",
        cwd=project,
    )
    assert without_reason.returncode == 2
    assert "--reason" in without_reason.stderr

    started = run_cli(
        "start",
        "--input",
        str(requirements),
        "--mode",
        "full",
        "--reason",
        "复核规则时显式全量重算",
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    payload = json.loads(started.stdout)
    assert payload["analysis_mode"] == "full_with_baseline"
    workspace = Path(payload["workspace"])
    prompt = (workspace / "prompt" / "rule-analysis.md").read_text(
        encoding="utf-8"
    )
    assert "既有基线（强制对照）" in prompt
    assert payload["baseline_sha256"]
    manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["reanalyze_reason"] == "复核规则时显式全量重算"


def test_full_with_baseline_preserves_existing_ids_and_writes_rule_diff(
    tmp_path: Path,
) -> None:
    project, parent, context, document, requirements = (
        _start_two_rule_baseline(tmp_path)
    )
    started = run_cli(
        "start",
        "--input",
        str(requirements),
        "--mode",
        "full",
        "--reason",
        "原需求新增金额上限规则",
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = Path(json.loads(started.stdout)["workspace"])
    section = next(
        item
        for item in document["sections"]
        if item["text"].strip()
    )
    parent_draft = json.loads(
        (parent / "rule-analysis.json").read_text(encoding="utf-8")
    )
    draft = {
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "补充金额上限并保留原金额下限。",
        "rules": [
            {
                "text": "订单金额必须小于 100。",
                "source": {
                    "doc": document["doc"],
                    "section": section["path"],
                    "quote": "订单金额必须小于 100。",
                    "kind": "explicit",
                },
                "change_reason": "本轮全量分析新增原文中的金额上限规则。",
            },
            {
                "rule_id": "BR-01",
                "text": "订单金额必须大于 10。",
                "source": {
                    "doc": document["doc"],
                    "section": section["path"],
                    "quote": "订单金额必须大于 10。",
                    "kind": "explicit",
                },
            },
        ],
        "questions": parent_draft["questions"],
        "gaps": [],
        "conflicts": [],
    }
    draft_path = tmp_path / "full-with-baseline.json"
    draft_path.write_text(
        json.dumps(draft, ensure_ascii=False),
        encoding="utf-8",
    )
    submitted = run_cli(
        "submit",
        "--workspace",
        str(workspace),
        "--input",
        str(draft_path),
        cwd=project,
    )
    assert submitted.returncode == 0, submitted.stderr
    normalized = json.loads(
        (workspace / "rule-analysis.json").read_text(encoding="utf-8")
    )
    assert [item["rule_id"] for item in normalized["rules"]] == [
        "BR-02",
        "BR-01",
    ]

    finish_consistency(CLI, workspace, tmp_path)
    comparison = json.loads(
        (workspace / "版本对比.json").read_text(encoding="utf-8")
    )
    assert comparison["schema_version"] == 2
    assert comparison["rules"]["unchanged"] == ["BR-01"]
    assert [item["rule_id"] for item in comparison["rules"]["added"]] == [
        "BR-02"
    ]


def test_baseline_issue_diff_rejects_unexplained_new_issue() -> None:
    module = load_cli_module()
    rule = {"rule_id": "BR-01", "rule_fingerprint": "RF-01"}
    baseline = {
        "rules": [rule],
        "issues": [
            {
                "id": "Q-01",
                "fingerprint": "IQ-old",
                "related_rule_ids": ["BR-01"],
            }
        ],
    }
    normalized = {"rules": [rule]}
    unchanged = {
        "id": "Q-01",
        "fingerprint": "IQ-old",
        "related_rule_ids": ["BR-01"],
    }
    unexplained = {
        "id": "Q-02",
        "fingerprint": "IQ-new",
        "related_rule_ids": ["BR-01"],
    }
    errors = module._validate_baseline_issue_diff(
        {"analysis_mode": "review"},
        baseline,
        normalized,
        [unchanged, unexplained],
    )
    assert any("requires change_reason" in item for item in errors)

    explained = {**unexplained, "change_reason": "补充原文证据后新增"}
    assert (
        module._validate_baseline_issue_diff(
            {"analysis_mode": "review"},
            baseline,
            normalized,
            [unchanged, explained],
        )
        == []
    )


def test_source_bundle_hash_changes_when_image_bytes_change(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    document = tmp_path / "requirements.md"
    image = tmp_path / "flow.png"
    document.write_text(
        "# 需求\n\n![流程图](flow.png)\n",
        encoding="utf-8",
    )
    image.write_bytes(b"image-v1")
    first = module._source_bundle_hash(
        document.read_text(encoding="utf-8"),
        document.as_uri(),
    )
    image.write_bytes(b"image-v2")
    second = module._source_bundle_hash(
        document.read_text(encoding="utf-8"),
        document.as_uri(),
    )
    assert first != second


def test_committed_baseline_rejects_inplace_mutation_commands(
    tmp_path: Path,
) -> None:
    project, workspace, _, _, requirements = (
        _start_two_rule_baseline(tmp_path)
    )
    start_force = run_cli(
        "start",
        "--input",
        str(requirements),
        "--force",
        cwd=project,
    )
    assert start_force.returncode == 2
    assert "committed baseline" in start_force.stderr

    collect_force = run_cli(
        "collect",
        "--workspace",
        str(workspace),
        "--force",
        cwd=project,
    )
    assert collect_force.returncode == 2
    assert "committed baseline" in collect_force.stderr

    chunks = run_cli(
        "plan-rule-chunks",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert chunks.returncode == 2
    assert "committed baseline" in chunks.stderr

    ingest = run_cli(
        "ingest-rules",
        "--workspace",
        str(workspace),
        "--input",
        str(workspace / "rule-analysis.json"),
        cwd=project,
    )
    assert ingest.returncode == 2
    assert "committed baseline" in ingest.stderr


def test_full_with_baseline_resolved_issues_require_known_fingerprint_and_reason(
) -> None:
    module = load_cli_module()
    rule = {
        "rule_id": "BR-01",
        "rule_fingerprint": "RF-01",
    }
    baseline = {
        "rules": [rule],
        "issues": [
            {
                "id": "Q-01",
                "fingerprint": "IQ-01",
                "kind": "question",
                "text": "金额口径",
                "source": "rule_analysis",
                "related_rule_ids": ["BR-01"],
            }
        ],
    }
    normalized = {"rules": [rule]}

    missing_reason = module._validate_baseline_analysis(
        {
            "resolved_issues": [
                {"fingerprint": "IQ-01", "change_reason": ""}
            ]
        },
        normalized,
        baseline,
        check_issues=False,
    )
    assert any("change_reason is required" in item for item in missing_reason)

    unknown = module._validate_baseline_analysis(
        {
            "resolved_issues": [
                {
                    "fingerprint": "IQ-unknown",
                    "change_reason": "无效目标",
                }
            ]
        },
        normalized,
        baseline,
        check_issues=False,
    )
    assert any("unknown baseline issue" in item for item in unknown)

    valid = module._validate_baseline_analysis(
        {
            "resolved_issues": [
                {
                    "fingerprint": "IQ-01",
                    "change_reason": "复核后确认关闭",
                }
            ]
        },
        normalized,
        baseline,
        check_issues=False,
    )
    assert valid == []


def test_removed_issue_requires_explicit_resolution_even_when_rule_changed() -> None:
    module = load_cli_module()
    baseline = {
        "rules": [{"rule_id": "BR-01", "rule_fingerprint": "RF-old"}],
        "issues": [
            {
                "id": "Q-01",
                "fingerprint": "IQ-01",
                "kind": "question",
                "related_rule_ids": ["BR-01"],
            }
        ],
    }
    normalized = {
        "rules": [{"rule_id": "BR-01", "rule_fingerprint": "RF-new"}]
    }
    errors = module._validate_baseline_issue_diff(
        {"analysis_mode": "full_with_baseline"},
        baseline,
        normalized,
        [],
    )
    assert any("requires explicit" in item for item in errors)

    resolved = module._validate_baseline_issue_diff(
        {
            "analysis_mode": "full_with_baseline",
            "resolved_issue_fingerprints": ["IQ-01"],
        },
        baseline,
        normalized,
        [],
    )
    assert resolved == []


def test_new_version_inherits_monotonic_id_counters(tmp_path: Path) -> None:
    project, parent, _, _, requirements = _start_two_rule_baseline(tmp_path)
    manifest_path = parent / "manifest.json"
    parent_manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )
    parent_manifest["next_rule_seq"] = 7
    parent_manifest["next_issue_seq"] = 9
    manifest_path.write_text(
        json.dumps(parent_manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    started = run_cli(
        "start",
        "--input",
        str(requirements),
        "--mode",
        "review",
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    workspace = Path(json.loads(started.stdout)["workspace"])
    child_manifest = json.loads(
        (workspace / "manifest.json").read_text(encoding="utf-8")
    )
    assert child_manifest["next_rule_seq"] >= 7
    assert child_manifest["next_issue_seq"] >= 9


def test_unlisted_rule_id_is_reassigned_without_counter_jump() -> None:
    module = load_cli_module()
    context = {
        "context_id": "context-01",
        "documents": [
            {
                "doc": "doc.md",
                "sections": [
                    {
                        "path": "规则",
                        "number": None,
                        "text": "金额必须大于 10。金额必须小于 100。",
                    }
                ],
            }
        ],
    }

    def rule(
        rule_id: str | None,
        text: str,
        quote: str,
    ) -> dict:
        payload = {
            "text": text,
            "type": "business_constraint",
            "source": {
                "doc": "doc.md",
                "section": "规则",
                "quote": quote,
                "kind": "explicit",
            },
        }
        if rule_id:
            payload["rule_id"] = rule_id
        return payload

    baseline_draft = {
        "schema_version": 1,
        "context_id": "context-01",
        "rules": [rule("BR-01", "金额必须大于 10。", "金额必须大于 10。")],
    }
    baseline_normalized, _, errors, _ = module._normalize_rule_analysis(
        baseline_draft,
        context,
    )
    assert errors == []
    baseline = {
        "rules": baseline_normalized["rules"],
        "issues": [],
    }
    state = {"next_rule_seq": 2}
    normalized, _, errors, warnings = module._normalize_rule_analysis(
        {
            "schema_version": 1,
            "context_id": "context-01",
            "rules": [
                rule(
                    "BR-999",
                    "金额必须小于 100。",
                    "金额必须小于 100。",
                ),
                rule(
                    "BR-01",
                    "金额必须大于 10。",
                    "金额必须大于 10。",
                ),
            ],
        },
        context,
        enforce_sequential_ids=False,
        baseline=baseline,
        id_state=state,
        reassign_unlisted_rule_ids=True,
    )
    assert errors == []
    assert [item["rule_id"] for item in normalized["rules"]] == [
        "BR-02",
        "BR-01",
    ]
    assert state["next_rule_seq"] == 3
    assert any("reassigned" in item for item in warnings)


def test_review_mode_enforces_submission_kind(tmp_path: Path) -> None:
    project, parent, _, _, requirements = _start_two_rule_baseline(tmp_path)
    started = run_cli(
        "start",
        "--input",
        str(requirements),
        "--mode",
        "review",
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    review_workspace = Path(json.loads(started.stdout)["workspace"])
    wrong_submission = run_cli(
        "submit",
        "--workspace",
        str(review_workspace),
        "--input",
        str(parent / "rule-analysis.json"),
        cwd=project,
    )
    assert wrong_submission.returncode == 2
    assert "BaselineReviewPatch" in wrong_submission.stderr

    wrong_validation = run_cli(
        "validate",
        "--workspace",
        str(review_workspace),
        "--input",
        str(parent / "rule-analysis.json"),
        cwd=project,
    )
    assert wrong_validation.returncode == 2
    assert json.loads(wrong_validation.stdout)["valid"] is False

    wrong_mode_patch = tmp_path / "wrong-mode-patch.json"
    wrong_mode_patch.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "context_id": "ctx",
                "baseline_sha256": "sha",
                "summary": "",
                "rule_changes": [],
                "issue_changes": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    wrong_mode = run_cli(
        "submit",
        "--workspace",
        str(parent),
        "--input",
        str(wrong_mode_patch),
        cwd=project,
    )
    assert wrong_mode.returncode == 2
    assert "requires `start --mode review`" in wrong_mode.stderr


def test_changed_image_hash_prevents_parent_review_copy(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    parent = tmp_path / "parent"
    current = tmp_path / "current"
    parent.mkdir()
    current.mkdir()
    for root, sha in ((parent, "image-old"), (current, "image-new")):
        (root / "context.json").write_text(
            json.dumps(
                {"context_id": "context-01"},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (root / "images.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "context_id": "context-01",
                    "images": [
                        {
                            "image_id": "IMG-001",
                            "source_url": "https://example.test/flow.png",
                            "alt_text": "流程图",
                            "status": "fetched",
                            "sha256": sha,
                            "error": "",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    (parent / "image-review.json").write_text(
        json.dumps(
            {"schema_version": 1, "images": []},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    reused = module._reuse_parent_image_results(
        current,
        parent,
        {},
        {},
    )
    assert reused is False
    assert not (current / "image-review.json").exists()


def test_new_image_issue_gets_baseline_change_reason(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "rule-analysis.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "context_id": "context-01",
                "summary": "",
                "rules": [],
                "questions": [],
                "gaps": [],
                "conflicts": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (workspace / "images.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "context_id": "context-01",
                "images": [
                    {
                        "image_id": "IMG-001",
                        "source_url": "https://example.test/flow.png",
                        "alt_text": "流程图",
                        "status": "fetched",
                        "sha256": "image-new",
                        "error": "",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (workspace / "image-observations.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "context_id": "context-01",
                "images": [
                    {
                        "image_id": "IMG-001",
                        "complete": False,
                        "uncertainty": [],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (workspace / "image-review.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "context_id": "context-01",
                "images": [
                    {
                        "image_id": "IMG-001",
                        "decision": "defer",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    baseline_body = {
        "schema_version": 1,
        "analysis_id": "v001",
        "requirement_id": "requirement",
        "version_label": "v001",
        "source_bundle_sha256": "bundle-old",
        "content_sha256": "content",
        "contract_sha256": "contract",
        "rules": [],
        "issues": [],
        "draft": {
            "schema_version": 1,
            "context_id": "context-01",
            "summary": "",
            "questions": [],
            "gaps": [],
            "conflicts": [],
        },
        "consistency": {},
        "image_hashes": [
            {
                "image_id": "IMG-001",
                "source_url": "https://example.test/flow.png",
                "alt_text": "流程图",
                "status": "fetched",
                "sha256": "image-old",
                "error": "",
            }
        ],
        "next_rule_seq": 1,
        "next_issue_seq": 1,
    }
    baseline_sha = module._baseline_body_hash(baseline_body)
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(
        json.dumps(
            {
                **baseline_body,
                "baseline_sha256": baseline_sha,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = {
        "analysis_id": "v002",
        "requirement_id": "requirement",
        "version_label": "v002",
        "analysis_mode": "full_with_baseline",
        "context_id": "context-01",
        "baseline_snapshot": str(baseline_path),
        "baseline_sha256": baseline_sha,
        "next_issue_seq": 1,
    }
    bundle = module._write_question_bundle(workspace, manifest, {})
    image_issues = [
        item
        for item in bundle.get("issues") or []
        if item.get("kind") == "image"
    ]
    assert len(image_issues) == 1
    assert image_issues[0]["change_reason"]


def test_baseline_prompt_rule_strips_internal_fields() -> None:
    module = load_cli_module()
    rule = {
        "rule_id": "BR-01",
        "rule_fingerprint": "RF-internal",
        "text": "金额必须大于 10。",
        "type": "business_constraint",
        "entities": ["金额"],
        "fields": ["amount"],
        "constraints": [
            {
                "field": "amount",
                "operator": "min",
                "values": ["10"],
            }
        ],
        "relations": [
            {
                "relation_key": "RR-internal",
                "target": "amount",
                "op": "gte",
                "description": "关系",
                "evidence": "金额必须大于 10。",
            }
        ],
        "source": {
            "doc": "doc.md",
            "section": "规则",
            "quote": "金额必须大于 10。",
            "kind": "explicit",
        },
        "authority": "A",
        "impact": "P1-功能",
        "priority": "P1",
        "reasoning": "",
    }
    prompt_rule = module._baseline_prompt_rule(rule)
    schema = module._rule_analysis_schema()
    allowed_rule_keys = set(
        schema["properties"]["rules"]["items"]["properties"]
    )
    allowed_relation_keys = set(
        schema["properties"]["rules"]["items"]["properties"]["relations"][
            "items"
        ]["properties"]
    )
    assert "rule_fingerprint" not in prompt_rule
    assert set(prompt_rule) <= allowed_rule_keys
    assert set(prompt_rule["relations"][0]) <= allowed_relation_keys


def test_collect_uses_preflight_image_payload_without_second_fetch(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    project = tmp_path / "project"
    project.mkdir()
    document = project / "requirements.md"
    image = project / "flow.png"
    document.write_text(
        "# 需求\n\n![流程图](flow.png)\n",
        encoding="utf-8",
    )
    image.write_bytes(b"image-v1")
    initialized = run_cli(
        "init",
        "--project",
        str(project),
        "--input",
        str(document),
        "--analysis-id",
        "preflight-cache-01",
        cwd=project,
    )
    assert initialized.returncode == 0, initialized.stderr
    workspace = (
        project
        / ".requirement-rules"
        / "runs"
        / "preflight-cache-01"
    )
    raw_text, normalized_text, final_url, content_type = (
        module._read_normalized_source(str(document))
    )
    image_entries = module._image_hash_entries_for_text(
        normalized_text,
        final_url,
    )
    assert image_entries[0]["status"] == "fetched"
    assert image_entries[0]["_payload"] == b"image-v1"

    image.write_bytes(b"image-v2")

    collect_args = type(
        "CollectArgs",
        (),
        {
            "workspace": str(workspace),
            "force": False,
            "preflight": {
                "text": raw_text,
                "normalized_text": normalized_text,
                "final_url": final_url,
                "content_type": content_type,
                "images": image_entries,
            },
        },
    )()

    assert module.cmd_collect(collect_args) == 0
    collected = json.loads(
        (workspace / "images.json").read_text(encoding="utf-8")
    )["images"][0]
    assert collected["sha256"] == image_entries[0]["sha256"]
    assert (
        workspace / collected["local_path"]
    ).read_bytes() == b"image-v1"


def test_skill_contract_hash_ignores_docs_and_tracks_hard_contract(
    tmp_path: Path,
) -> None:
    module = load_cli_module()
    original_hash = module._skill_contract_hash()
    original_root = module.SKILL_ROOT
    try:
        (tmp_path / "references").mkdir()
        (tmp_path / "SKILL.md").write_text(
            "wording-only change\n",
            encoding="utf-8",
        )
        (tmp_path / "references" / "rule-analysis-core.md").write_text(
            "wording-only change\n",
            encoding="utf-8",
        )
        module.SKILL_ROOT = tmp_path
        assert module._skill_contract_hash() == original_hash

        module.RULE_TYPES.add("__contract_probe__")
        assert module._skill_contract_hash() != original_hash
    finally:
        module.SKILL_ROOT = original_root
        module.RULE_TYPES.discard("__contract_probe__")


def test_non_blocking_question_does_not_block_final_rules(
    tmp_path: Path,
) -> None:
    project, workspace, _, _, _ = _start_order_workspace(
        tmp_path,
        question_count=1,
        question_blocking=False,
    )
    normalized = json.loads(
        (workspace / "rule-analysis.json").read_text(encoding="utf-8")
    )
    assert normalized["questions"][0]["blocking"] is False

    question_bundle = json.loads(
        (workspace / "待确认问题清单.json").read_text(encoding="utf-8")
    )
    assert len(question_bundle["issues"]) == 1
    assert question_bundle["issues"][0]["blocking"] is False

    recommendation = json.loads(
        (workspace / "评审建议.json").read_text(encoding="utf-8")
    )
    assert recommendation["blocking_requirement_issue_count"] == 0
    assert recommendation["recommended_mode"] == "complete"

    finalized = run_cli(
        "finish",
        "--workspace",
        str(workspace),
        cwd=project,
    )
    assert finalized.returncode == 0, finalized.stderr
    finalized_payload = json.loads(finalized.stdout)
    assert finalized_payload["package_status"] == "complete"
    assert finalized_payload["final_rules"] is True
    assert finalized_payload["open_issues"] == 1
    assert finalized_payload["blocking_open_issues"] == 0


def test_empty_leaf_heading_is_preserved_and_requires_structure_gap() -> None:
    module = load_cli_module()
    sections = module._split_sections(
        "# 订单\n\n## 退款\n\n## 取消\n\n取消后恢复库存。\n",
        "doc.md",
    )
    refund = next(
        item for item in sections if item["path"] == "订单 > 退款"
    )
    assert refund["empty_section"] is True
    assert refund["text"] == ""
    assert refund.get("quote") == "退款"
    assert not any(item["path"] == "订单" for item in sections)

    warnings = module._document_structure_warnings("doc.md", sections)
    assert any(
        item == "empty_section:doc.md#订单 > 退款"
        for item in warnings
    )
    context = {
        "context_id": "context-01",
        "documents": [{"doc": "doc.md", "sections": sections}],
    }
    missing = module._empty_section_gap_errors(context, [])
    assert len(missing) == 1
    assert "empty section requires document_structure gap" in missing[0]
    present = module._empty_section_gap_errors(
        context,
        [
            {
                "kind": "document_structure",
                "desc": "订单 > 退款 章节为空，需补充退款规则。",
                "reason": "空章节无法形成可验证规则。",
            }
        ],
    )
    assert present == []


def test_knowledge_base_is_auxiliary_context_and_versions_changes(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    requirement = tmp_path / "requirements.md"
    requirement.write_text(
        "# 合伙人注册\n\n## 签约限制\n\n待审核合伙人不得进入签约流程。\n",
        encoding="utf-8",
    )
    knowledge_base = tmp_path / "knowledge-base"
    services = knowledge_base / "services"
    services.mkdir(parents=True)
    service_doc = services / "partner-service.md"
    service_doc.write_text(
        "# 合伙人服务\n\n合伙人状态由注册域维护。\n",
        encoding="utf-8",
    )
    (knowledge_base / "catalog.md").write_text(
        "# 服务目录\n\n合作伙伴服务负责审核与签约。\n",
        encoding="utf-8",
    )

    started = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirement),
        "--knowledge-base",
        str(knowledge_base),
        cwd=project,
    )
    assert started.returncode == 0, started.stderr
    payload = json.loads(started.stdout)
    workspace = Path(payload["workspace"])
    context = json.loads(
        (workspace / "context.json").read_text(encoding="utf-8")
    )
    assert len(context["documents"]) == 1
    knowledge_documents = context["knowledge_base"]["documents"]
    assert len(knowledge_documents) == 2
    assert any(
        "合伙人状态由注册域维护" in item["text"]
        for item in knowledge_documents
    )
    assert (workspace / "source" / "knowledge-base" / "metadata.json").is_file()
    prompt = (workspace / "prompt" / "rule-analysis.md").read_text(
        encoding="utf-8"
    )
    assert "仅用于理解业务术语" in prompt
    assert "不得作为规则证据" in prompt

    reused = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirement),
        "--knowledge-base",
        str(knowledge_base),
        cwd=project,
    )
    assert reused.returncode == 0, reused.stderr
    assert json.loads(reused.stdout)["reused"] is True

    service_doc.write_text(
        "# 合伙人服务\n\n合伙人状态由注册域维护，审核结果由风控域回写。\n",
        encoding="utf-8",
    )
    changed = run_cli(
        "start",
        "--project",
        str(project),
        "--input",
        str(requirement),
        "--knowledge-base",
        str(knowledge_base),
        cwd=project,
    )
    assert changed.returncode == 0, changed.stderr
    changed_payload = json.loads(changed.stdout)
    assert changed_payload["created"] is True
    assert changed_payload["version"] == 2
    assert (
        changed_payload["source_bundle_sha256"]
        != payload["source_bundle_sha256"]
    )


