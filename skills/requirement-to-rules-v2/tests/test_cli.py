from __future__ import annotations

import importlib.util
import json
import threading
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
CLI = SKILL_ROOT / "scripts" / "a1_skill.py"


def load_cli_module():
    spec = importlib.util.spec_from_file_location("a1_skill_test_module", CLI)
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def finish_a1b(
    installed_cli: Path,
    workspace: Path,
    tmp_path: Path,
) -> None:
    prepare = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "prepare-a1b",
            "--workspace",
            str(workspace),
            "--final",
        ],
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert prepare.returncode == 0, prepare.stderr
    source = json.loads(
        (workspace / "a1b.final.input.json").read_text(encoding="utf-8")
    )
    assert all("source" not in rule for rule in source["rules"])
    serialized_input = json.dumps(source, ensure_ascii=False)
    assert "quote" not in serialized_input
    assert "http://" not in serialized_input
    assert "https://" not in serialized_input
    scan = {
        "schema_version": 1,
        "context_id": source["context_id"],
        "summary": "固定夹具扫描。",
        "groups": [
            {
                "key": rule["rule_id"],
                "dimension": "entity",
                "rule_ids": [rule["rule_id"]],
                "relations_checked": [
                    "mutual_exclusion",
                    "redundancy",
                    "gap",
                    "mismatch",
                ],
                "conclusion": "clean",
                "note": "固定夹具单规则组。",
            }
            for rule in source["rules"]
        ],
        "conflicts": [],
        "questions": [],
    }
    scan_path = tmp_path / f"{workspace.name}-a1b.json"
    scan_path.write_text(json.dumps(scan, ensure_ascii=False), encoding="utf-8")
    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-a1b",
            "--workspace",
            str(workspace),
            "--input",
            str(scan_path),
            "--final",
        ],
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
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

    _, _, errors, _ = module._normalize_a1(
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


def test_a1b_validation_enforces_group_coverage_and_output_contract() -> None:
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
        "summary": "覆盖两条规则。",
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
    assert module._validate_a1b(valid, source) == []

    explained = json.loads(json.dumps(valid, ensure_ascii=False))
    explained["summary"] = "BR-01 与 BR-02 均为孤立规则，无可比较关系。"
    explained["groups"] = []
    assert module._validate_a1b(explained, source) == []

    invalid = json.loads(json.dumps(valid, ensure_ascii=False))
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

    errors = module._validate_a1b(invalid, source)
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


def test_installed_skill_can_initialize_analysis_workspace(tmp_path: Path) -> None:
    install_root = tmp_path / "agent-skills"
    project = tmp_path / "project"

    result = run_cli("install", "--target", str(install_root))
    assert result.returncode == 0, result.stderr

    installed = install_root / "requirement-to-rules-v2"
    installed_cli = installed / "scripts" / "a1_skill.py"
    assert (installed / "SKILL.md").is_file()
    assert installed_cli.is_file()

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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert init.returncode == 0, init.stderr

    manifest_path = project / ".astsight" / "a1" / "analysis-01" / "manifest.json"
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

    installed_cli = install_root / "requirement-to-rules-v2" / "scripts" / "a1_skill.py"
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert init.returncode == 0, init.stderr

    workspace = project / ".astsight" / "a1" / "resume-01"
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert resume.returncode == 0, resume.stderr
    resume_payload = json.loads(resume.stdout)
    assert resume_payload["analysis_id"] == "resume-01"
    assert resume_payload["next_stage"] == "collect"
    assert resume_payload["resumed"] is True


def test_markdown_url_produces_a1_review_package(tmp_path: Path) -> None:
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
            install_root / "requirement-to-rules-v2" / "scripts" / "a1_skill.py"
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert init.returncode == 0, init.stderr
        workspace = project / ".astsight" / "a1" / "markdown-01"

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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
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
        draft_path = tmp_path / "a1.draft.json"
        draft_path.write_text(
            json.dumps(draft, ensure_ascii=False),
            encoding="utf-8",
        )

        ingest = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "ingest-a1",
                "--workspace",
                str(workspace),
                "--input",
                str(draft_path),
            ],
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert ingest.returncode == 0, ingest.stderr

        finish_a1b(installed_cli, workspace, tmp_path)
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert finalize.returncode == 0, finalize.stderr

        main_draft = json.loads(
            (workspace / "rules.draft.json").read_text(encoding="utf-8")
        )
        review = (workspace / "rules.draft.md").read_text(encoding="utf-8")
        manifest = json.loads(
            (workspace / "manifest.json").read_text(encoding="utf-8")
        )
        assert main_draft["rules"][0]["rule_id"] == "BR-01"
        assert "商品数量 qty" in review
        assert "商品数量 qty 必须为 1–99 的整数。" in review
        assert manifest["package_status"] == "complete"
        assert manifest["stages"]["collect"]["status"] == "complete"
        assert manifest["stages"]["a1"]["status"] == "complete"
        assert manifest["stages"]["validate"]["status"] == "complete"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_complete_a1_contract_creates_bilingual_evidence_and_conflicts(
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
        install_root / "requirement-to-rules-v2" / "scripts" / "a1_skill.py"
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".astsight" / "a1" / "complete-01"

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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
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
    draft_path = tmp_path / "complete-a1.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

    ingest = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "ingest-a1",
            "--workspace",
            str(workspace),
            "--input",
            str(draft_path),
        ],
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert ingest.returncode == 0, ingest.stderr

    finish_a1b(installed_cli, workspace, tmp_path)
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert finalize.returncode == 0, finalize.stderr

    main_draft = json.loads(
        (workspace / "rules.draft.json").read_text(encoding="utf-8")
    )
    evidence = json.loads(
        (workspace / "evidence.json").read_text(encoding="utf-8")
    )
    review = (workspace / "rules.draft.md").read_text(encoding="utf-8")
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
            install_root / "requirement-to-rules-v2" / "scripts" / "a1_skill.py"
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert init.returncode == 0, init.stderr
        workspace = project / ".astsight" / "a1" / "html-01"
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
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
            install_root / "requirement-to-rules-v2" / "scripts" / "a1_skill.py"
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert init.returncode == 0, init.stderr
        workspace = project / ".astsight" / "a1" / "image-review-01"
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert ingest_images.returncode == 0, ingest_images.stderr

        base_a1 = {
            "schema_version": 1,
            "context_id": context["context_id"],
            "summary": "正文无额外规则。",
            "rules": [],
            "questions": [],
            "gaps": [],
            "conflicts": [],
        }
        base_path = tmp_path / "base-a1.json"
        base_path.write_text(json.dumps(base_a1, ensure_ascii=False), encoding="utf-8")
        ingest_a1 = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "ingest-a1",
                "--workspace",
                str(workspace),
                "--input",
                str(base_path),
            ],
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert ingest_a1.returncode == 0, ingest_a1.stderr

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
        review_path.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
        ingest_review = subprocess.run(
            [
                sys.executable,
                str(installed_cli),
                "review-images",
                "--workspace",
                str(workspace),
                "--input",
                str(review_path),
            ],
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert ingest_review.returncode == 0, ingest_review.stderr

        finish_a1b(installed_cli, workspace, tmp_path)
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
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert finalize.returncode == 0, finalize.stderr

        main_draft = json.loads(
            (workspace / "rules.draft.json").read_text(encoding="utf-8")
        )
        image_evidence = json.loads(
            (workspace / "image-evidence.json").read_text(encoding="utf-8")
        )
        assert len(main_draft["rules"]) == 1
        merged = main_draft["rules"][0]
        assert merged["source"]["section"] == "图片 IMG-001（视觉转写）"
        assert merged["source"]["kind"] == "inferred"
        assert image_evidence["images"][0]["review"]["decision"] == "accept"
        assert image_evidence["images"][0]["derived_rule_ids"] == [
            merged["rule_id"]
        ]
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
        install_root / "requirement-to-rules-v2" / "scripts" / "a1_skill.py"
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert init.returncode == 0, init.stderr
    workspace = project / ".astsight" / "a1" / "long-01"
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert collect.returncode == 0, collect.stderr

    plan = subprocess.run(
        [
            sys.executable,
            str(installed_cli),
            "plan-a1-chunks",
            "--workspace",
            str(workspace),
            "--max-chars",
            "50",
        ],
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert plan.returncode == 0, plan.stderr
    chunk_plan = json.loads(
        (workspace / "a1.chunks.json").read_text(encoding="utf-8")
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
        "schema_version": 1,
        "context_id": context["context_id"],
        "summary": "分块一",
        "rules": [
            {
                "rule_id": "BR-01",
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
        "gaps": [],
        "conflicts": [],
    }
    chunk_two = {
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
            "merge-a1-chunks",
            "--workspace",
            str(workspace),
            "--input",
            str(chunk_one_path),
            "--input",
            str(chunk_two_path),
        ],
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert merge.returncode == 0, merge.stderr
    merged = json.loads((workspace / "a1.input.json").read_text(encoding="utf-8"))
    assert len(merged["rules"]) == 2
    assert [rule["rule_id"] for rule in merged["rules"]] == ["BR-01", "BR-02"]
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
            / "requirement-to-rules-v2"
            / "scripts"
            / "a1_skill.py"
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
                / "requirement-to-rules-v2"
                / ".install-manifest.json"
            ).read_text(encoding="utf-8")
        )
        assert manifest["agent"] == agent
        assert manifest["name"] == "requirement-to-rules-v2"

    legacy = (
        Path(__file__).resolve().parents[3]
        / ".claude"
        / "skills"
        / "requirement-to-rules"
        / "SKILL.md"
    ).read_text(encoding="utf-8")
    assert "已弃用" in legacy
    assert "requirement-to-rules-v2" in legacy
    assert "disable-model-invocation: true" in legacy
