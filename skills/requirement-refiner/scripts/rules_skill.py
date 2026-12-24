#!/usr/bin/env python3
"""Portable command entry for the requirement rule-analysis Skill."""

from __future__ import annotations

import argparse
import csv
import hashlib
import html as html_lib
import io
import json
import posixpath
import re
import shutil
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from contextlib import redirect_stdout
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

SKILL_NAME = "requirement-refiner"
SKILL_CONTRACT_VERSION = 3
SKILL_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = Path(".requirement-rules") / "runs"
PROJECT_RULES_ROOT = Path(".requirement-rules")
REQUIREMENTS_ROOT = PROJECT_RULES_ROOT
PROJECT_INDEX = PROJECT_RULES_ROOT / "index.json"
STAGES = (
    "collect",
    "images",
    "rule_analysis",
    "image_review",
    "consistency",
    "validate",
    "finalize",
)
START_MODES = {"auto", "review", "full"}
BASELINE_ANALYSIS_MODES = {"review", "full_with_baseline"}
ANALYSIS_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
MAX_RULE_ANALYSIS_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024
KNOWLEDGE_BASE_EXTENSIONS = {
    ".md",
    ".markdown",
    ".txt",
    ".html",
    ".htm",
    ".json",
}
MAX_RULES = 500
MAX_RULE_TEXT_CHARS = 500
MAX_RULE_ENTITIES = 50
MAX_RULE_FIELDS = 50
MAX_RULE_CONSTRAINTS = 50
MAX_RULE_RELATIONS = 20
MAX_CONSTRAINT_VALUES = 20
AUTO_IGNORE_CONFIDENCE = 0.9
IMAGE_RELEVANCE = {"rule_bearing", "contextual", "decorative"}
RULE_TYPES = {
    "business_constraint",
    "validation",
    "calculation",
    "state_transition",
    "error_handling",
    "data_consistency",
    "other",
}
TYPE_ALIASES = {
    "idempotency": "data_consistency",
    "permission": "business_constraint",
    "security": "business_constraint",
    "concurrency": "data_consistency",
    "input_validation": "validation",
    "boundary": "validation",
    "normal_flow": "business_constraint",
    "exception_flow": "error_handling",
    "upstream_downstream": "other",
    "performance": "other",
}
RULE_OPERATORS = {
    "eq",
    "ne",
    "in",
    "not_in",
    "min",
    "max",
    "between",
    "pattern",
    "required",
    "forbidden",
    "transition",
    "other",
}
OPERATOR_ALIASES = {"gte": "min", "lte": "max", "exists": "required"}
SOURCE_KINDS = {"explicit", "inferred", "confirmed"}
CONFLICT_KINDS = {
    "semantic",
    "cross_section",
    "value",
    "enumeration_closed",
    "unreachable",
    "bidirectional",
    "self_trigger",
    "other",
}
CONFLICT_SEVERITIES = {"loss", "silent", "rights", "untestable", "minor"}
CHECK_DIMENSIONS = {
    "normal_flow",
    "exception_flow",
    "boundary",
    "permission",
    "concurrency",
    "idempotency",
    "data_consistency",
    "state_transition",
    "upstream_downstream",
    "input_validation",
    "security",
    "performance",
}
GAP_KINDS = {
    "missing",
    "implicit",
    "document_structure",
    "tech_choice",
}
BLOCKING_GAP_DIMENSIONS = {
    "permission",
    "concurrency",
    "idempotency",
    "security",
}
STRUCTURE_MIN_CHARS = 2_000
DETAIL_MIN_CHARS = 200
PAGE_ID_RE = re.compile(r"P-\d{2}")
SCOPE_PATH_HINTS = ("本次做", "本次不做", "需求范围")
DECLARED_SCOPE_PATH_HINTS = ("本次做", "需求范围")
CHINESE_NUMERIC_CHARS = "零〇一二两三四五六七八九十百千万亿"
CHINESE_NUMBER_RE = re.compile(
    rf"(?P<prefix>百分之|第|每)?"
    rf"(?P<body>[{CHINESE_NUMERIC_CHARS}]+"
    rf"(?:点[{CHINESE_NUMERIC_CHARS}]+)?)"
    r"(?P<unit>个百分点|个月|分钟|小时|万元|亿元|千米|厘米|毫米|"
    r"公里|千克|公斤|毫升|升|克|米|天|日|周|年|月|元|个|次|条|"
    r"项|步|章|节|轮|阶段|名|笔|人|份|位|页|行|字|字符|秒|%|％)?"
)
CHINESE_NUMERIC_CUE_RE = re.compile(
    r"(?:(?<!因)(?<!认)(?<!作)为|"
    r"(?<!可)(?<!但)(?<!只)(?<!还)(?<!就)是|"
    r"等于|共|约|(?<!表)(?<!传)(?<!转)达|(?<!甚)至|到|限|"
    r"最多|最少|至少|大于|小于|超过|少于|以上|以下)\s*$"
)
CONSISTENCY_GROUP_DIMENSIONS = {
    "field",
    "entity",
    "action",
    "metric",
    "premise_chain",
    "caliber_chain",
}
CONSISTENCY_DIMENSION_TERMS = {
    "field": ("field", "字段"),
    "entity": ("entity", "实体"),
    "action": ("action", "动作", "行为"),
    "metric": ("metric", "指标", "度量"),
    "premise_chain": ("premise_chain", "前提"),
    "caliber_chain": ("caliber_chain", "口径"),
}
PRIORITIES = {"P0", "P1", "P2", "P3"}
CONFIRM_RECOMMENDATION_MAX_ISSUES = 3
CONFIRMATION_STATUS_LABELS = {
    "pending": "未确认",
    "confirmed": "已确认",
    "needs_requirement_revision": "需修改需求",
    "deferred": "暂缓",
}
CONFIRMATION_STATUS_VALUES = {
    "未确认": "pending",
    "待确认": "pending",
    "pending": "pending",
    "已确认": "confirmed",
    "确认": "confirmed",
    "confirmed": "confirmed",
    "需修改需求": "needs_requirement_revision",
    "待修订": "needs_requirement_revision",
    "needs_requirement_revision": "needs_requirement_revision",
    "暂缓": "deferred",
    "defer": "deferred",
    "deferred": "deferred",
}
QUESTION_WORKBOOK_HEADERS = [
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
LEGACY_QUESTION_WORKBOOK_HEADERS = QUESTION_WORKBOOK_HEADERS[:10] + [
    "回答",
    "确认人",
    "确认时间",
    "备注",
]
QUESTION_WORKBOOK_WIDTHS = {
    "问题编号": 10,
    "问题类型": 12,
    "问题": 42,
    "原因": 30,
    "影响": 30,
    "关联规则": 20,
    "原文位置": 48,
    "原文证据": 56,
    "是否阻塞": 10,
    "问题指纹": 18,
    "推荐处理": 18,
    "建议确认方案": 36,
    "确认状态": 14,
    "确认方案": 42,
    "确认人": 16,
    "备注": 32,
}
QUESTION_WORKBOOK_INPUT_HEADERS = {
    "确认状态",
    "确认方案",
    "确认人",
    "备注",
}
NUMBER_RE = re.compile(
    r"(?<![\d.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d.])"
)
NUMERIC_RUN_RE = re.compile(
    rf"[0-9{CHINESE_NUMERIC_CHARS}]+"
    rf"(?:[.,点][0-9{CHINESE_NUMERIC_CHARS}]+)*"
)
NUMERIC_ADJACENT_CHARS = set(f"0123456789{CHINESE_NUMERIC_CHARS}")
NUMERIC_SEPARATOR_CHARS = set(".,点")
NUMERIC_VALUE_RE = re.compile(
    r"^\s*(?P<prefix>[¥￥$])?\s*"
    r"(?P<number>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"\s*(?P<unit>[A-Za-z\u4e00-\u9fff%¥￥℃°].*)?\s*$"
)
BACKTICK_RE = re.compile(r"`([^`]{1,120})`")
ERROR_CODE_RE = re.compile(
    r"\b(?:[A-Z]{1,8}[-_]?\d{3,}|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\b"
)
MARKDOWN_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
RELATION_KINDS = {"body_field", "db_row"}
BODY_OPS = {"eq", "ne", "in", "gte", "lte", "contains"}
DB_OPS = {"eq", "ne", "gte", "lte", "count_eq"}
RELATION_KEYS = {"$response", "$request", "$step"}
OP_ARITY = {
    "len": (1, 1),
    "sum": (1, 1),
    "avg": (1, 1),
    "min": (1, 1),
    "max": (1, 1),
    "count_distinct": (1, 1),
    "pluck": (2, 2),
    "add": (2, 16),
    "sub": (2, 2),
    "mul": (2, 16),
    "div": (2, 2),
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


_XLSX_ILLEGAL_XML_RE = re.compile(
    r"[\x00-\x08\x0B\x0C\x0E-\x1F]"
)


def _xlsx_column_name(index: int) -> str:
    name = ""
    value = index + 1
    while value:
        value, remainder = divmod(value - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _xlsx_column_index(reference: str) -> int:
    match = re.match(r"([A-Za-z]+)", str(reference or ""))
    if match is None:
        return 0
    value = 0
    for char in match.group(1).upper():
        value = value * 26 + ord(char) - 64
    return max(0, value - 1)


def _xlsx_xml_text(value: Any) -> str:
    text = _XLSX_ILLEGAL_XML_RE.sub("", str(value or ""))
    return html_lib.escape(text, quote=False)


def _write_xlsx_rows(
    path: Path,
    headers: list[str],
    rows: list[list[Any]],
    *,
    sheet_name: str = "待确认问题",
    column_widths: dict[str, float] | None = None,
    input_headers: set[str] | None = None,
    validation_lists: dict[str, list[str]] | None = None,
) -> None:
    input_headers = input_headers or set()
    column_widths = column_widths or {}
    validation_lists = validation_lists or {}
    column_count = max(1, len(headers))
    row_count = max(1, len(rows) + 1)
    columns_xml: list[str] = []
    for index, header in enumerate(headers, start=1):
        width = column_widths.get(header, 20)
        columns_xml.append(
            f'<col min="{index}" max="{index}" width="{width}" '
            'customWidth="1"/>'
        )

    def _cell_xml(
        row_index: int,
        column_index: int,
        value: Any,
        *,
        header: bool = False,
    ) -> str:
        reference = f"{_xlsx_column_name(column_index)}{row_index}"
        style = 1 if header else (
            3 if headers[column_index] in input_headers else 2
        )
        text = _xlsx_xml_text(value)
        if not text:
            return f'<c r="{reference}" s="{style}"/>'
        return (
            f'<c r="{reference}" s="{style}" t="inlineStr">'
            f'<is><t xml:space="preserve">{text}</t></is></c>'
        )

    row_xml: list[str] = []
    header_cells = "".join(
        _cell_xml(1, index, header, header=True)
        for index, header in enumerate(headers)
    )
    row_xml.append(
        f'<row r="1" ht="24" customHeight="1">{header_cells}</row>'
    )
    for row_number, row in enumerate(rows, start=2):
        cells = "".join(
            _cell_xml(
                row_number,
                column_index,
                row[column_index] if column_index < len(row) else "",
            )
            for column_index in range(column_count)
        )
        row_xml.append(f'<row r="{row_number}">{cells}</row>')

    last_column = _xlsx_column_name(column_count - 1)
    validation_xml: list[str] = []
    for header, raw_values in validation_lists.items():
        if header not in headers:
            continue
        values = list(
            dict.fromkeys(
                str(value).strip()
                for value in raw_values
                if str(value).strip()
            )
        )
        if not values:
            continue
        column = _xlsx_column_name(headers.index(header))
        last_row = max(2, row_count)
        formula = html_lib.escape(",".join(values), quote=False)
        validation_xml.append(
            '<dataValidation type="list" allowBlank="1" showDropDown="0" '
            'showErrorMessage="1" errorTitle="输入无效" '
            'error="请从下拉列表选择有效值" sqref="'
            f'{column}2:{column}{last_row}">'
            f'<formula1>"{formula}"</formula1>'
            "</dataValidation>"
        )
    data_validations = (
        f'<dataValidations count="{len(validation_xml)}">'
        f"{''.join(validation_xml)}</dataValidations>"
        if validation_xml
        else ""
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="A1:{last_column}{row_count}"/>'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        "</sheetView></sheetViews>"
        '<sheetFormatPr defaultRowHeight="15"/>'
        f"<cols>{''.join(columns_xml)}</cols>"
        f"<sheetData>{''.join(row_xml)}</sheetData>"
        f'<autoFilter ref="A1:{last_column}{row_count}"/>'
        f"{data_validations}"
        "</worksheet>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{html_lib.escape(sheet_name, quote=True)}" '
        'sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="4"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFD9EAF7"/>'
        '<bgColor indexed="64"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF2CC"/>'
        '<bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="4">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" '
        'applyFont="1" applyFill="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center" wrapText="1"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" '
        'applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
        '<xf numFmtId="49" fontId="0" fillId="3" borderId="0" xfId="0" '
        'applyFill="1" applyAlignment="1">'
        '<alignment vertical="top" wrapText="1"/></xf>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(
        buffer,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/styles.xml", styles_xml)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    path.write_bytes(buffer.getvalue())


def _xlsx_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xlsx_resolve_target(target: str) -> str:
    normalized = target.replace("\\", "/")
    if normalized.startswith("/"):
        return normalized.lstrip("/")
    return posixpath.normpath(posixpath.join("xl", normalized))


def _read_xlsx_rows(path: Path) -> list[list[str]]:
    with zipfile.ZipFile(path, "r") as archive:
        names = set(archive.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            shared_root = ET.fromstring(
                archive.read("xl/sharedStrings.xml")
            )
            for item in shared_root:
                if _xlsx_local_name(item.tag) != "si":
                    continue
                shared_strings.append(
                    "".join(
                        node.text or ""
                        for node in item.iter()
                        if _xlsx_local_name(node.tag) == "t"
                    )
                )

        sheet_path = ""
        if "xl/workbook.xml" in names:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            relation_id = ""
            for node in workbook.iter():
                if _xlsx_local_name(node.tag) != "sheet":
                    continue
                for key, value in node.attrib.items():
                    if _xlsx_local_name(key) == "id":
                        relation_id = value
                        break
                break
            rels_path = "xl/_rels/workbook.xml.rels"
            if relation_id and rels_path in names:
                rels = ET.fromstring(archive.read(rels_path))
                for node in rels:
                    if node.attrib.get("Id") != relation_id:
                        continue
                    candidate = _xlsx_resolve_target(
                        str(node.attrib.get("Target") or "")
                    )
                    if candidate in names:
                        sheet_path = candidate
                    break
        if not sheet_path:
            candidates = sorted(
                name
                for name in names
                if name.startswith("xl/worksheets/")
                and name.endswith(".xml")
            )
            if not candidates:
                raise ValueError("xlsx workbook has no worksheet")
            sheet_path = candidates[0]

        root = ET.fromstring(archive.read(sheet_path))
        rows: list[list[str]] = []
        for row_node in root.iter():
            if _xlsx_local_name(row_node.tag) != "row":
                continue
            values: dict[int, str] = {}
            next_column = 0
            for cell in row_node:
                if _xlsx_local_name(cell.tag) != "c":
                    continue
                reference = str(cell.attrib.get("r") or "")
                column = (
                    _xlsx_column_index(reference)
                    if reference
                    else next_column
                )
                next_column = column + 1
                cell_type = str(cell.attrib.get("t") or "")
                value = ""
                if cell_type == "inlineStr":
                    value = "".join(
                        node.text or ""
                        for node in cell.iter()
                        if _xlsx_local_name(node.tag) == "t"
                    )
                else:
                    raw_value = next(
                        (
                            node.text or ""
                            for node in cell.iter()
                            if _xlsx_local_name(node.tag) == "v"
                        ),
                        "",
                    )
                    if cell_type == "s":
                        try:
                            value = shared_strings[int(raw_value)]
                        except (ValueError, IndexError):
                            value = ""
                    elif cell_type == "b":
                        value = "true" if raw_value == "1" else "false"
                    else:
                        value = raw_value
                values[column] = value
            if not values or not any(value.strip() for value in values.values()):
                continue
            width = max(values) + 1
            rows.append([values.get(index, "") for index in range(width)])
        return rows


def _stable_analysis_id(source: str) -> str:
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]
    return f"rule_analysis-{digest}"


def _safe_requirement_name(value: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", value)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:80].rstrip(" .") or "requirement"


def _requirement_name_from_source(
    text: str,
    final_url: str,
    fallback: str,
) -> str:
    heading = re.search(r"^#{1,6}\s+(.+?)\s*$", text, flags=re.MULTILINE)
    candidate = heading.group(1) if heading else ""
    candidate = re.sub(r"[`*_]", "", candidate).strip()
    if not candidate:
        candidate = Path(urllib.parse.urlparse(final_url).path).stem
    if not candidate:
        candidate = Path(fallback).stem
    return _safe_requirement_name(candidate)


def _canonical_source_key(source: str) -> str:
    parsed = urllib.parse.urlparse(source)
    if parsed.scheme in {"http", "https"}:
        return urllib.parse.urlunparse(
            parsed._replace(fragment="")
        ).rstrip("/")
    if parsed.scheme == "file":
        return Path(urllib.request.url2pathname(parsed.path)).resolve().as_uri()
    if len(parsed.scheme) == 1 or not parsed.scheme:
        return Path(source).expanduser().resolve().as_uri()
    return source


def _expand_knowledge_base_sources(values: list[str]) -> list[str]:
    expanded: list[str] = []
    for raw_value in values:
        raw = str(raw_value or "").strip()
        if not raw:
            continue
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme in {"http", "https"}:
            expanded.append(raw)
            continue
        if parsed.scheme == "file":
            path = Path(urllib.request.url2pathname(parsed.path))
        elif parsed.scheme and len(parsed.scheme) != 1:
            raise ValueError(f"unsupported knowledge base scheme: {parsed.scheme}")
        else:
            path = Path(raw).expanduser().resolve()
        if path.is_dir():
            files = [
                item
                for item in sorted(path.rglob("*"))
                if item.is_file()
                and item.suffix.lower() in KNOWLEDGE_BASE_EXTENSIONS
            ]
            if not files:
                raise ValueError(
                    f"knowledge base directory contains no supported documents: {path}"
                )
            expanded.extend(str(item) for item in files)
        else:
            expanded.append(str(path))
    return expanded


def _read_knowledge_base_entries(values: list[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in _expand_knowledge_base_sources(values):
        _, normalized_text, final_url, _ = _read_normalized_source(raw)
        if len(normalized_text.encode("utf-8")) > MAX_RULE_ANALYSIS_BYTES:
            raise ValueError(
                f"knowledge base document exceeds {MAX_RULE_ANALYSIS_BYTES} bytes: {raw}"
            )
        source_key = _canonical_source_key(final_url)
        if source_key in seen:
            continue
        seen.add(source_key)
        content_sha256 = _canonical_content_hash(normalized_text)
        kb_id = "KB-DOC-" + hashlib.sha256(
            source_key.encode("utf-8")
        ).hexdigest()[:8].upper()
        entries.append(
            {
                "kb_id": kb_id,
                "source": raw,
                "source_key": source_key,
                "title": _requirement_name_from_source(
                    normalized_text,
                    final_url,
                    raw,
                ),
                "text": normalized_text,
                "content_sha256": content_sha256,
            }
        )
    return entries


def _knowledge_base_bundle_entries(
    entries: list[dict[str, Any]],
) -> list[dict[str, str]]:
    return [
        {
            "kb_id": str(item.get("kb_id") or ""),
            "source_key": str(item.get("source_key") or ""),
            "title": str(item.get("title") or ""),
            "content_sha256": str(item.get("content_sha256") or ""),
        }
        for item in entries
        if isinstance(item, dict)
    ]


def _canonical_content_hash(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    return hashlib.sha256((normalized + "\n").encode("utf-8")).hexdigest()


def _skill_contract_hash() -> str:
    # 说明文档的措辞变化不应让历史基线失效；只有此处列出的硬契约或
    # SKILL_CONTRACT_VERSION 变化才应产生新的 source_bundle_sha256。
    return _sha_json(
        {
            "skill": SKILL_NAME,
            "contract_version": SKILL_CONTRACT_VERSION,
            "schema_version": 1,
            "stages": list(STAGES),
            "start_modes": sorted(START_MODES),
            "baseline_analysis_modes": sorted(BASELINE_ANALYSIS_MODES),
            "rule_types": sorted(RULE_TYPES),
            "rule_operators": sorted(RULE_OPERATORS),
            "source_kinds": sorted(SOURCE_KINDS),
            "conflict_kinds": sorted(CONFLICT_KINDS),
            "conflict_severities": sorted(CONFLICT_SEVERITIES),
            "check_dimensions": sorted(CHECK_DIMENSIONS),
            "gap_kinds": sorted(GAP_KINDS),
            "relation_kinds": sorted(RELATION_KINDS),
            "priorities": sorted(PRIORITIES),
            "body_ops": sorted(BODY_OPS),
            "db_ops": sorted(DB_OPS),
            "relation_keys": sorted(RELATION_KEYS),
            "op_arity": {
                key: list(value)
                for key, value in sorted(OP_ARITY.items())
            },
            "limits": {
                "max_rules": MAX_RULES,
                "max_rule_text_chars": MAX_RULE_TEXT_CHARS,
                "max_rule_entities": MAX_RULE_ENTITIES,
                "max_rule_fields": MAX_RULE_FIELDS,
                "max_rule_constraints": MAX_RULE_CONSTRAINTS,
                "max_rule_relations": MAX_RULE_RELATIONS,
                "max_constraint_values": MAX_CONSTRAINT_VALUES,
            },
        }
    )


def _image_entries_bundle_hash(
    content_sha256: str,
    contract_sha256: str,
    images: list[dict[str, Any]],
    *,
    knowledge_base_entries: list[dict[str, Any]] | None = None,
) -> str:
    normalized_images = [
        {
            "index": index,
            "source_url": str(item.get("source_url") or ""),
            "alt_text": str(item.get("alt_text") or ""),
            "status": str(item.get("status") or ""),
            "sha256": str(item.get("sha256") or ""),
            "error": str(item.get("error") or ""),
        }
        for index, item in enumerate(images, start=1)
        if isinstance(item, dict)
    ]
    payload: dict[str, Any] = {
        "content_sha256": content_sha256,
        "contract_sha256": contract_sha256,
        "images": normalized_images,
    }
    if knowledge_base_entries:
        payload["knowledge_base"] = _knowledge_base_bundle_entries(
            knowledge_base_entries
        )
    return _sha_json(payload)


def _image_hash_entries_for_text(
    normalized_text: str,
    final_url: str,
) -> list[dict[str, Any]]:
    refs = [
        {"src": src, "alt": alt}
        for alt, src in MARKDOWN_IMAGE_RE.findall(normalized_text)
    ]
    allow_file_images = urllib.parse.urlparse(final_url).scheme == "file"
    entries: list[dict[str, Any]] = []
    for item in refs:
        source_url = urllib.parse.urljoin(final_url, item["src"])
        entry = {
            "source_url": source_url,
            "alt_text": item.get("alt") or "",
            "status": "failed",
            "sha256": "",
            "error": "",
        }
        try:
            image_bytes, image_mime = _download_image(
                source_url,
                allow_file=allow_file_images,
            )
            entry.update(
                {
                    "status": "fetched",
                    "sha256": hashlib.sha256(image_bytes).hexdigest(),
                    "_payload": image_bytes,
                    "_mime": image_mime,
                }
            )
        except (OSError, ValueError) as exc:
            entry["error"] = str(exc)
        entries.append(entry)
    return entries


def _source_bundle_hash(
    normalized_text: str,
    final_url: str,
    *,
    image_entries: list[dict[str, Any]] | None = None,
    knowledge_base_entries: list[dict[str, Any]] | None = None,
) -> str:
    content_hash = _canonical_content_hash(normalized_text)
    entries = (
        image_entries
        if image_entries is not None
        else _image_hash_entries_for_text(normalized_text, final_url)
    )
    return _image_entries_bundle_hash(
        content_hash,
        _skill_contract_hash(),
        entries,
        knowledge_base_entries=knowledge_base_entries,
    )


def _rule_content_fingerprint(rule: dict[str, Any]) -> str:
    payload = {
        "text": _normalize_text(rule.get("text")),
        "type": str(rule.get("type") or ""),
        "entities": sorted(
            str(item) for item in rule.get("entities") or []
        ),
        "fields": sorted(str(item) for item in rule.get("fields") or []),
        "constraints": rule.get("constraints") or [],
        "relations": [
            {
                key: value
                for key, value in relation.items()
                if key not in {"relation_id", "relation_key"}
            }
            for relation in rule.get("relations") or []
            if isinstance(relation, dict)
        ],
        "source": rule.get("source") or {},
        "authority": str(rule.get("authority") or ""),
        "image_id": str(rule.get("image_id") or ""),
    }
    return "RF-" + _sha_json(payload)[:12]


def _baseline_prompt_rule(rule: dict[str, Any]) -> dict[str, Any]:
    allowed_keys = (
        "rule_id",
        "text",
        "type",
        "entities",
        "fields",
        "constraints",
        "relations",
        "source",
        "authority",
        "impact",
        "priority",
        "reasoning",
    )
    result = {
        key: rule[key]
        for key in allowed_keys
        if key in rule
    }
    if "relations" in result:
        result["relations"] = [
            {
                key: value
                for key, value in relation.items()
                if key != "relation_key"
            }
            for relation in result["relations"]
            if isinstance(relation, dict)
        ]
    return json.loads(json.dumps(result, ensure_ascii=False))


def _next_numeric_id(items: list[dict[str, Any]], prefix: str) -> int:
    highest = 0
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    for item in items:
        for key in ("rule_id", "id", "issue_id"):
            match = pattern.match(str(item.get(key) or ""))
            if match:
                highest = max(highest, int(match.group(1)))
    return highest + 1


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def _compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _requirement_dir(project: Path, requirement_id: str) -> Path:
    return project / REQUIREMENTS_ROOT / requirement_id


def _load_requirement_metadata(requirement_dir: Path) -> dict[str, Any]:
    path = requirement_dir / "requirement.json"
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("requirement metadata must be a JSON object")
    return payload


def _save_requirement_metadata(
    requirement_dir: Path,
    metadata: dict[str, Any],
) -> None:
    _write_json(requirement_dir / "requirement.json", metadata)


def _rebuild_project_index(project: Path) -> dict[str, Any]:
    requirements: list[dict[str, Any]] = []
    requirements_root = project / REQUIREMENTS_ROOT
    if requirements_root.is_dir():
        for metadata_path in sorted(requirements_root.glob("*/requirement.json")):
            try:
                metadata = _load_requirement_metadata(metadata_path.parent)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            versions = [
                item
                for item in metadata.get("versions") or []
                if isinstance(item, dict)
            ]
            latest = versions[-1] if versions else {}
            requirements.append(
                {
                    "requirement_id": str(metadata.get("requirement_id") or ""),
                    "title": str(metadata.get("title") or ""),
                    "source": str(metadata.get("source") or ""),
                    "source_key": str(metadata.get("source_key") or ""),
                    "latest_version": str(
                        latest.get("version_label")
                        or metadata.get("latest_version")
                        or ""
                    ),
                    "package_status": str(
                        latest.get("package_status")
                        or metadata.get("package_status")
                        or "incomplete"
                    ),
                    "updated_at": str(
                        latest.get("updated_at")
                        or metadata.get("updated_at")
                        or ""
                    ),
                    "workspace": str(
                        latest.get("workspace")
                        or metadata.get("workspace")
                        or ""
                    ),
                    "version_count": len(versions),
                }
            )
    requirements.sort(key=lambda item: item["requirement_id"])
    index = {
        "schema_version": 1,
        "updated_at": _now(),
        "requirements": requirements,
    }
    _write_json(project / PROJECT_INDEX, index)
    return index


def _sync_requirement_records(
    workspace: Path,
    manifest: dict[str, Any],
) -> None:
    project_value = str(manifest.get("project") or "")
    requirement_id = str(manifest.get("requirement_id") or "")
    if not project_value or not requirement_id:
        return
    project = Path(project_value).expanduser().resolve()
    requirement_dir = _requirement_dir(project, requirement_id)
    try:
        metadata = _load_requirement_metadata(requirement_dir)
    except (OSError, ValueError, json.JSONDecodeError):
        metadata = {}
    now = _now()
    metadata.update(
        {
            "schema_version": 1,
            "requirement_id": requirement_id,
            "title": str(
                manifest.get("requirement_name")
                or metadata.get("title")
                or requirement_id
            ),
            "source": str(manifest.get("input") or metadata.get("source") or ""),
            "source_key": str(
                manifest.get("source_key") or metadata.get("source_key") or ""
            ),
            "updated_at": now,
        }
    )
    versions = [
        item
        for item in metadata.get("versions") or []
        if isinstance(item, dict)
    ]
    analysis_id = str(manifest.get("analysis_id") or "")
    version_entry = {
        "analysis_id": analysis_id,
        "version": int(manifest.get("version_number") or 0),
        "version_label": str(manifest.get("version_label") or analysis_id),
        "content_sha256": str(manifest.get("content_sha256") or ""),
        "source_bundle_sha256": str(
            manifest.get("source_bundle_sha256") or ""
        ),
        "baseline_sha256": str(
            manifest.get("current_baseline_sha256")
            or manifest.get("baseline_sha256")
            or ""
        ),
        "analysis_mode": str(manifest.get("analysis_mode") or "initial"),
        "workspace": workspace.relative_to(project).as_posix(),
        "package_status": str(manifest.get("package_status") or "incomplete"),
        "created_at": str(manifest.get("created_at") or now),
        "updated_at": now,
    }
    replaced = False
    for index, item in enumerate(versions):
        if item.get("analysis_id") == analysis_id:
            versions[index] = {**item, **version_entry}
            replaced = True
            break
    if not replaced:
        versions.append(version_entry)
    versions.sort(key=lambda item: int(item.get("version") or 0))
    metadata["versions"] = versions
    if versions:
        latest = versions[-1]
        metadata.update(
            {
                "latest_version": latest.get("version_label"),
                "package_status": latest.get("package_status"),
                "workspace": latest.get("workspace"),
            }
        )
    _save_requirement_metadata(requirement_dir, metadata)
    _rebuild_project_index(project)


def _baseline_storage_dir(workspace: Path, manifest: dict[str, Any]) -> Path:
    project_value = str(manifest.get("project") or "")
    requirement_id = str(manifest.get("requirement_id") or "")
    if project_value and requirement_id:
        return (
            _requirement_dir(
                Path(project_value).expanduser().resolve(),
                requirement_id,
            )
            / "baselines"
        )
    return workspace / "baselines"


def _baseline_body_hash(payload: dict[str, Any]) -> str:
    return _sha_json(
        {
            key: value
            for key, value in payload.items()
            if key != "baseline_sha256"
        }
    )


def _load_baseline_snapshot(manifest: dict[str, Any]) -> dict[str, Any]:
    path_value = str(manifest.get("baseline_snapshot") or "").strip()
    if not path_value:
        return {}
    path = Path(path_value).expanduser()
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("baseline snapshot must be a JSON object")
    expected = str(manifest.get("baseline_sha256") or "")
    actual = _baseline_body_hash(payload)
    if str(payload.get("baseline_sha256") or "") != actual:
        raise ValueError("baseline snapshot hash does not match its content")
    if expected and expected != actual:
        raise ValueError("baseline snapshot is stale for manifest")
    return payload


def _load_current_baseline_snapshot(
    manifest: dict[str, Any],
) -> dict[str, Any]:
    candidates = (
        (
            str(
                manifest.get("current_baseline_snapshot")
                or manifest.get("baseline_snapshot")
                or ""
            ),
            str(
                manifest.get("current_baseline_sha256")
                or manifest.get("baseline_sha256")
                or ""
            ),
        ),
    )
    for path_value, expected in candidates:
        if not path_value:
            continue
        path = Path(path_value).expanduser()
        if not path.is_file():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("current baseline snapshot must be a JSON object")
        actual = _baseline_body_hash(payload)
        if str(payload.get("baseline_sha256") or "") != actual:
            raise ValueError("current baseline snapshot hash is invalid")
        if expected and expected != actual:
            raise ValueError("current baseline snapshot is stale")
        return payload
    return {}


def _build_baseline_snapshot(
    workspace: Path,
    manifest: dict[str, Any],
    question_bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    draft_path = workspace / "rule-analysis.json"
    if not draft_path.is_file():
        return {}
    draft = _load_json(draft_path)
    if question_bundle is None:
        issues_path = workspace / "待确认问题清单.json"
        if issues_path.is_file():
            question_bundle = _load_json(issues_path)
        else:
            question_bundle = {
                "issues": _collect_question_issues(workspace, {})
            }
    try:
        consistency = _load_json(workspace / "consistency.scan.json")
    except (OSError, ValueError, json.JSONDecodeError):
        consistency = {}
    try:
        images = _load_json(workspace / "images.json")
    except (OSError, ValueError, json.JSONDecodeError):
        images = {}

    rules: list[dict[str, Any]] = []
    for raw_rule in draft.get("rules") or []:
        if not isinstance(raw_rule, dict):
            continue
        rule = json.loads(json.dumps(raw_rule, ensure_ascii=False))
        rule.setdefault("rule_fingerprint", _rule_content_fingerprint(rule))
        rules.append(rule)

    issues = [
        json.loads(json.dumps(item, ensure_ascii=False))
        for item in question_bundle.get("issues") or []
        if isinstance(item, dict)
    ]
    image_hashes = [
        {
            "image_id": str(item.get("image_id") or ""),
            "source_url": str(item.get("source_url") or ""),
            "alt_text": str(item.get("alt_text") or ""),
            "status": str(item.get("status") or ""),
            "sha256": str(item.get("sha256") or ""),
            "error": str(item.get("error") or ""),
        }
        for item in images.get("images") or []
        if isinstance(item, dict)
    ]
    body = {
        "schema_version": 1,
        "analysis_id": str(manifest.get("analysis_id") or ""),
        "requirement_id": str(manifest.get("requirement_id") or ""),
        "version_label": str(
            manifest.get("version_label")
            or manifest.get("analysis_id")
            or ""
        ),
        "source_bundle_sha256": str(
            manifest.get("source_bundle_sha256") or ""
        ),
        "content_sha256": str(manifest.get("content_sha256") or ""),
        "contract_sha256": str(
            manifest.get("contract_sha256") or _skill_contract_hash()
        ),
        "rules": rules,
        "issues": issues,
        "draft": {
            "schema_version": 1,
            "context_id": str(draft.get("context_id") or ""),
            "summary": str(draft.get("summary") or ""),
            "questions": draft.get("questions") or [],
            "gaps": draft.get("gaps") or [],
            "conflicts": draft.get("conflicts") or [],
        },
        "consistency": consistency,
        "image_hashes": image_hashes,
        "next_rule_seq": max(
            int(manifest.get("next_rule_seq") or 1),
            _next_numeric_id(rules, "BR"),
        ),
        "next_issue_seq": max(
            int(manifest.get("next_issue_seq") or 1),
            _next_numeric_id(issues, "Q"),
        ),
    }
    return {
        **body,
        "baseline_sha256": _baseline_body_hash(body),
    }


def _write_baseline_snapshot(
    workspace: Path,
    manifest: dict[str, Any],
    question_bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    snapshot = _build_baseline_snapshot(workspace, manifest, question_bundle)
    if not snapshot:
        return {}
    baseline_sha256 = str(snapshot["baseline_sha256"])
    storage_dir = _baseline_storage_dir(workspace, manifest)
    snapshot_path = storage_dir / f"{baseline_sha256[:16]}.json"
    if snapshot_path.is_file():
        existing = json.loads(snapshot_path.read_text(encoding="utf-8"))
        if not isinstance(existing, dict) or _baseline_body_hash(existing) != baseline_sha256:
            raise ValueError("existing baseline snapshot is corrupt")
    else:
        _write_json(snapshot_path, snapshot)
    manifest.setdefault(
        "baseline_snapshot",
        str(snapshot_path.resolve()),
    )
    manifest.setdefault("baseline_sha256", baseline_sha256)
    manifest.setdefault(
        "baseline_analysis_id",
        str(manifest.get("analysis_id") or ""),
    )
    manifest["current_baseline_snapshot"] = str(snapshot_path.resolve())
    manifest["current_baseline_sha256"] = baseline_sha256
    manifest["current_baseline_analysis_id"] = str(
        manifest.get("analysis_id") or ""
    )
    manifest["next_rule_seq"] = max(
        int(manifest.get("next_rule_seq") or 1),
        int(snapshot.get("next_rule_seq") or 1),
        _next_numeric_id(snapshot.get("rules") or [], "BR"),
    )
    manifest["next_issue_seq"] = max(
        int(manifest.get("next_issue_seq") or 1),
        int(snapshot.get("next_issue_seq") or 1),
        _next_numeric_id(snapshot.get("issues") or [], "Q"),
    )
    return snapshot


def _remove_files(root: Path, names: tuple[str, ...]) -> None:
    for name in names:
        (root / name).unlink(missing_ok=True)


def _print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _capture_handler(
    handler: Any,
    args: argparse.Namespace,
) -> tuple[int, dict[str, Any]]:
    output = io.StringIO()
    with redirect_stdout(output):
        code = int(handler(args))
    text = output.getvalue().strip()
    if not text:
        return code, {}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = {"output": text}
    return code, payload


def _auto_review_enabled(args: argparse.Namespace) -> bool:
    return bool(
        getattr(
            args,
            "auto_review",
            not getattr(args, "no_auto_review", False),
        )
    )


def _ignore_install(path: str, names: list[str]) -> set[str]:
    ignored = {
        "__pycache__",
        ".git",
        ".github",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "build",
        "dist",
    }
    if Path(path).resolve() == SKILL_ROOT:
        ignored.update({"tests", "pytest.ini"})
    return {name for name in names if name in ignored}


def cmd_install(args: argparse.Namespace) -> int:
    target_root = Path(args.target).expanduser().resolve()
    destination = target_root / SKILL_NAME
    if destination.exists():
        print(
            f"installation target already exists: {destination}",
            file=sys.stderr,
        )
        return 2

    target_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SKILL_ROOT, destination, ignore=_ignore_install)
    _write_json(
        destination / ".install-manifest.json",
        {
            "schema_version": 1,
            "name": SKILL_NAME,
            "agent": args.agent,
            "installed_at": _now(),
        },
    )
    _print(
        {
            "installed": True,
            "name": SKILL_NAME,
            "agent": args.agent,
            "path": str(destination),
        }
    )
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    source = str(args.input).strip()
    if not source:
        print("--input must not be empty", file=sys.stderr)
        return 2

    analysis_id = args.analysis_id or _stable_analysis_id(source)
    if not ANALYSIS_ID_RE.fullmatch(analysis_id):
        print(
            "analysis id must contain only letters, digits, dot, underscore, or dash",
            file=sys.stderr,
        )
        return 2

    project = Path(args.project).expanduser().resolve()
    analysis_dir = project / WORKSPACE_ROOT / analysis_id
    manifest_path = analysis_dir / "manifest.json"
    if manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        _print(
            {
                "created": False,
                "analysis_id": existing.get("analysis_id", analysis_id),
                "workspace": str(analysis_dir),
                "next_stage": _next_action_stage(existing),
            }
        )
        return 0

    now = _now()
    knowledge_base_inputs = [
        str(value or "").strip()
        for value in (getattr(args, "knowledge_base", None) or [])
        if str(value or "").strip()
    ]
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "analysis_id": analysis_id,
        "input": source,
        "knowledge_base_inputs": knowledge_base_inputs,
        "created_at": now,
        "updated_at": now,
        "package_status": "incomplete",
        "stages": {
            stage: {"status": "pending", "updated_at": None}
            for stage in STAGES
        },
    }
    _write_json(manifest_path, manifest)
    _print(
        {
            "created": True,
            "analysis_id": analysis_id,
            "workspace": str(analysis_dir),
            "next_stage": _next_stage(manifest),
        }
    )
    return 0


def _next_stage(manifest: dict[str, Any]) -> str | None:
    stages = manifest.get("stages") or {}
    for stage in STAGES:
        status = (stages.get(stage) or {}).get("status")
        if status != "complete":
            return stage
    return None


def _next_action_stage(
    manifest: dict[str, Any],
    review_recommendation: dict[str, Any] | None = None,
) -> str | None:
    if manifest.get("package_status") in {"complete", "archived"}:
        return None
    next_stage = _next_stage(manifest)
    stages = manifest.get("stages") or {}
    finalize_status = (stages.get("finalize") or {}).get("status")
    if next_stage != "finalize" or finalize_status != "incomplete":
        return next_stage
    recommendation = (
        review_recommendation
        if isinstance(review_recommendation, dict) and review_recommendation
        else manifest.get("review_recommendation") or {}
    )
    if _needs_requirement_revision(recommendation):
        return "collect"
    if recommendation.get("recommended_mode") == "confirm":
        return "confirm"
    if recommendation.get("recommended_mode") == "review_image":
        return "image_review"
    return next_stage


def _needs_requirement_revision(recommendation: dict[str, Any] | None) -> bool:
    if not isinstance(recommendation, dict):
        return False
    return bool(
        recommendation.get("needs_requirement_revision")
        or recommendation.get("recommended_mode") == "revise"
    )


def _requirement_revision_action() -> dict[str, str]:
    return {
        "stage": "collect",
        "kind": "requirement_revision",
        "description": (
            "修改原需求文档后，对同一需求重新运行 `start` 生成新版本；"
            "不要直接对旧工作区运行缓存命中的 `collect`。"
        ),
    }


def _load_manifest(workspace: str) -> tuple[Path, dict[str, Any]]:
    workspace_path = Path(workspace).expanduser().resolve()
    manifest_path = workspace_path / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"analysis manifest not found: {manifest_path}")
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("analysis manifest must be a JSON object")
    return manifest_path, payload


def _set_stage(
    manifest: dict[str, Any],
    stage: str,
    status: str,
) -> None:
    now = _now()
    stages = manifest.setdefault("stages", {})
    entry = stages.setdefault(stage, {})
    entry["status"] = status
    entry["updated_at"] = now
    manifest["updated_at"] = now


def _record_stage_artifacts(
    manifest: dict[str, Any],
    stage: str,
    workspace: Path,
    names: tuple[str, ...],
) -> None:
    entry = manifest.setdefault("stages", {}).setdefault(stage, {})
    artifacts = entry.setdefault("artifacts", {})
    for name in names:
        for path in sorted(workspace.glob(name)):
            if not path.is_file():
                continue
            relative = path.relative_to(workspace).as_posix()
            artifacts[relative] = hashlib.sha256(path.read_bytes()).hexdigest()


def _save_manifest(path: Path, manifest: dict[str, Any]) -> None:
    _write_json(path, manifest)
    try:
        _sync_requirement_records(path.parent, manifest)
    except (OSError, ValueError, json.JSONDecodeError):
        pass


def _invalidate_downstream(
    workspace: Path,
    manifest: dict[str, Any],
    *,
    stages: tuple[str, ...],
) -> None:
    _remove_files(
        workspace,
        (
            "rule-analysis.input.json",
            "rule-analysis.json",
            "rule-analysis.chunks.json",
            "确认记录.json",
            "confirmations.json",
            "confirmation-base.json",
            "confirmation-context.json",
            "schema/rule-analysis-patch.schema.json",
            "prompt/rule-analysis.full.md",
            "consistency.input.json",
            "consistency.scan.json",
            "consistency.final.input.json",
            "consistency.final.scan.json",
            "context.merged.json",
            "diagnostics.json",
            "evidence.json",
            "image-diagnostics.json",
            "image-evidence.json",
            "image-observations.json",
            "image-review.json",
            "image-review.template.json",
            "规则草稿.json",
            "规则草稿.md",
            "最终规则.json",
            "最终规则.md",
            "评审建议.json",
            "待确认问题清单.json",
            "待确认问题清单.md",
            "待确认问题清单.xlsx",
            "版本对比.json",
            "归档记录.json",
            "questions.json",
            "questions.md",
            "questions.xlsx",
            "questions.csv",
            "version-comparison.json",
            "archive.json",
            "rules.draft.json",
            "rules.draft.md",
            "rules.final.json",
            "rules.final.md",
            "review-recommendation.json",
        ),
    )
    manifest["package_status"] = "incomplete"
    manifest.pop("confirmation_patch", None)
    manifest.pop("confirmations", None)
    for stage in stages:
        _set_stage(manifest, stage, "pending")


def _invalidate_rule_results(
    workspace: Path,
    manifest: dict[str, Any],
    *,
    stages: tuple[str, ...],
    remove_rule_analysis_evidence: bool = False,
) -> None:
    names = [
        "consistency.input.json",
        "consistency.scan.json",
        "consistency.final.input.json",
        "consistency.final.scan.json",
        "context.merged.json",
        "image-evidence.json",
        "规则草稿.json",
        "规则草稿.md",
        "最终规则.json",
        "最终规则.md",
        "评审建议.json",
        "rules.draft.json",
        "rules.draft.md",
        "rules.final.json",
        "rules.final.md",
        "review-recommendation.json",
        "版本对比.json",
        "baseline-review.patch.json",
    ]
    if remove_rule_analysis_evidence:
        names.extend(("rule-analysis.json", "evidence.json"))
    _remove_files(workspace, tuple(names))
    manifest["package_status"] = "incomplete"
    for stage in stages:
        _set_stage(manifest, stage, "pending")


def _has_committed_baseline(manifest: dict[str, Any]) -> bool:
    return bool(
        manifest.get("current_baseline_sha256")
        or manifest.get("current_baseline_snapshot")
    )


def _committed_baseline_write_error(
    manifest: dict[str, Any],
    operation: str,
) -> str:
    if not _has_committed_baseline(manifest):
        return ""
    return (
        f"{operation} cannot overwrite a committed baseline in place; "
        "use `start --mode review` for patch-only review or "
        '`start --mode full --reason "..."` for recalculation'
    )


def _status_payload(
    workspace: str,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    workspace_path = Path(workspace).expanduser().resolve()
    review_recommendation: dict[str, Any] = {}
    recommendation_path = workspace_path / "评审建议.json"
    if not recommendation_path.is_file():
        recommendation_path = workspace_path / "review-recommendation.json"
    questions_path = workspace_path / "待确认问题清单.json"
    if not questions_path.is_file():
        questions_path = workspace_path / "questions.json"
    if recommendation_path.is_file():
        try:
            candidate = _load_json(recommendation_path)
            current_questions = (
                _load_json(questions_path) if questions_path.is_file() else {}
            )
            if (
                not current_questions
                or candidate.get("question_set_sha256")
                == current_questions.get("question_set_sha256")
            ):
                review_recommendation = candidate
        except (OSError, ValueError, json.JSONDecodeError):
            pass
    next_stage = _next_action_stage(manifest, review_recommendation)
    manifest_recommendation = manifest.get("review_recommendation") or {}
    effective_recommendation = (
        manifest_recommendation
        if _needs_requirement_revision(manifest_recommendation)
        else review_recommendation or manifest_recommendation
    )
    prompts = {
        "rule_analysis": "prompt/rule-analysis.md",
        "consistency": "prompt/consistency.md",
    }
    actions = {
        "collect": ("Run `start` or `collect` to snapshot the source.", "collect"),
        "images": (
            "Read context.images and submit image observations.",
            "images",
        ),
        "rule_analysis": ("Read the rule-analysis prompt and submit the rule-analysis JSON.", "rule_analysis"),
        "consistency": ("Read the consistency scan prompt and submit the scan JSON.", "consistency"),
        "image_review": (
            "Run `review` with a reviewer decision.",
            "review",
        ),
        "validate": ("Run `finish` after the consistency scan.", "finish"),
        "finalize": ("Run `finish` to render the review package.", "finish"),
        "confirm": (
            "Edit 待确认问题清单.xlsx and run `confirm` with the filled workbook.",
            "confirm",
        ),
    }
    action = None
    if next_stage:
        if next_stage == "collect" and _needs_requirement_revision(
            effective_recommendation
        ):
            action = _requirement_revision_action()
        else:
            description, kind = actions.get(
                next_stage,
                (f"Advance stage {next_stage}.", next_stage),
            )
            action = {
                "stage": next_stage,
                "kind": kind,
                "description": description,
            }
            prompt = prompts.get(next_stage)
            if prompt:
                action["prompt"] = prompt
            if (
                next_stage == "rule_analysis"
                and (manifest.get("confirmation_patch") or {}).get("available")
            ):
                action["kind"] = "rule_patch"
                action["description"] = (
                    "Read the confirmation patch prompt and submit a "
                    "RuleAnalysisPatch."
                )
            elif (
                next_stage == "rule_analysis"
                and str(manifest.get("analysis_mode") or "") == "review"
            ):
                action["kind"] = "baseline_review"
                action["description"] = (
                    "Read the baseline review prompt and submit a "
                    "BaselineReviewPatch."
                )
    return {
        "analysis_id": manifest.get("analysis_id"),
        "input": manifest.get("input"),
        "analysis_mode": str(manifest.get("analysis_mode") or "initial"),
        "baseline_sha256": str(manifest.get("baseline_sha256") or ""),
        "source_bundle_sha256": str(
            manifest.get("source_bundle_sha256") or ""
        ),
        "package_status": manifest.get("package_status"),
        "next_stage": next_stage,
        "next_action": action,
        "review_recommendation": effective_recommendation,
        "stages": manifest.get("stages") or {},
        "workspace": str(workspace_path),
    }


def _matching_requirement_records(
    project: Path,
    *,
    requirement_id: str = "",
    name: str = "",
    source: str = "",
) -> list[dict[str, Any]]:
    index = _rebuild_project_index(project)
    matches = list(index.get("requirements") or [])
    if requirement_id:
        matches = [
            item
            for item in matches
            if str(item.get("requirement_id") or "") == requirement_id
        ]
    if source:
        source_key = _canonical_source_key(source)
        matches = [
            item
            for item in matches
            if str(item.get("source_key") or "") == source_key
        ]
    if name:
        requested = name.casefold()
        exact = [
            item
            for item in matches
            if str(item.get("title") or "").casefold() == requested
        ]
        matches = exact or [
            item
            for item in matches
            if requested in str(item.get("title") or "").casefold()
        ]
    return matches


def _requirement_version_payload(
    project: Path,
    record: dict[str, Any],
    version_number: int | None,
) -> dict[str, Any]:
    requirement_id = str(record.get("requirement_id") or "")
    metadata = _load_requirement_metadata(_requirement_dir(project, requirement_id))
    versions = [
        item
        for item in metadata.get("versions") or []
        if isinstance(item, dict)
    ]
    if version_number is None:
        selected = versions[-1] if versions else {}
    else:
        selected = next(
            (
                item
                for item in versions
                if int(item.get("version") or 0) == version_number
            ),
            {},
        )
    if not selected:
        raise ValueError(
            f"requirement version not found: {requirement_id} v{version_number or 'latest'}"
        )
    workspace = (project / str(selected.get("workspace") or "")).resolve()
    _, manifest = _load_manifest(str(workspace))
    payload = _status_payload(str(workspace), manifest)
    payload.update(
        {
            "requirement_id": requirement_id,
            "requirement_name": str(metadata.get("title") or ""),
            "version": int(selected.get("version") or 0),
            "version_label": str(selected.get("version_label") or ""),
            "content_sha256": str(selected.get("content_sha256") or ""),
            "parent_analysis_id": str(manifest.get("parent_analysis_id") or ""),
        }
    )
    return payload


def _status_by_project(args: argparse.Namespace) -> int:
    project = Path(args.project or ".").expanduser().resolve()
    matches = _matching_requirement_records(
        project,
        requirement_id=str(args.requirement or ""),
        name=str(args.name or ""),
        source=str(args.source or ""),
    )
    if not (args.requirement or args.name or args.source):
        _print(
            {
                "project": str(project),
                "requirements": matches,
                "count": len(matches),
            }
        )
        return 0
    if not matches:
        print("no matching requirement found", file=sys.stderr)
        return 2
    if len(matches) > 1:
        _print(
            {
                "project": str(project),
                "ambiguous": True,
                "matches": matches,
            }
        )
        return 2
    try:
        payload = _requirement_version_payload(
            project,
            matches[0],
            args.version,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    _print(payload)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    if not args.workspace:
        return _status_by_project(args)
    try:
        _, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    _print(_status_payload(args.workspace, manifest))
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    now = _now()
    manifest["updated_at"] = now
    manifest["last_resumed_at"] = now
    _write_json(manifest_path, manifest)
    payload = _status_payload(args.workspace, manifest)
    payload["resumed"] = True
    _print(payload)
    return 0


def _read_normalized_source(source: str) -> tuple[str, str, str, str]:
    text, final_url, content_type = _read_source(source)
    is_html = content_type == "text/html" or bool(
        re.search(r"<html\b|<body\b", text[:1000], flags=re.IGNORECASE)
    )
    normalized_text = _html_document(text)[0] if is_html else text
    return text, normalized_text, final_url, content_type


def _latest_version(metadata: dict[str, Any]) -> dict[str, Any]:
    versions = [
        item
        for item in metadata.get("versions") or []
        if isinstance(item, dict)
    ]
    return versions[-1] if versions else {}


def _load_version_baseline(
    project: Path,
    latest: dict[str, Any],
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    if not latest:
        return Path(), {}, {}
    workspace = (project / str(latest.get("workspace") or "")).resolve()
    if not (workspace / "manifest.json").is_file():
        raise FileNotFoundError(
            f"indexed requirement version workspace is missing: {workspace}"
        )
    _, manifest = _load_manifest(str(workspace))
    snapshot = _load_current_baseline_snapshot(manifest)
    if not snapshot and (workspace / "rule-analysis.json").is_file():
        snapshot = _write_baseline_snapshot(workspace, manifest)
        _save_manifest(workspace / "manifest.json", manifest)
    return workspace, manifest, snapshot


def _reuse_parent_image_results(
    workspace: Path,
    parent_workspace: Path,
    manifest: dict[str, Any],
    parent_manifest: dict[str, Any],
) -> bool:
    if not parent_workspace.is_dir():
        return False
    try:
        current_context = _load_json(workspace / "context.json")
        parent_context = _load_json(parent_workspace / "context.json")
        current_images = _load_json(workspace / "images.json").get(
            "images"
        ) or []
        parent_images = _load_json(parent_workspace / "images.json").get(
            "images"
        ) or []
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    if (
        str(current_context.get("context_id") or "")
        != str(parent_context.get("context_id") or "")
    ):
        return False

    def _image_signature(items: list[Any]) -> list[tuple[str, ...]]:
        return [
            (
                str(item.get("source_url") or ""),
                str(item.get("alt_text") or ""),
                str(item.get("status") or ""),
                str(item.get("sha256") or ""),
                str(item.get("error") or ""),
            )
            for item in items
            if isinstance(item, dict)
        ]

    if _image_signature(current_images) != _image_signature(parent_images):
        return False
    reused = False
    for name in (
        "image-observations.json",
        "image-review.json",
        "image-review.template.json",
    ):
        source = parent_workspace / name
        if source.is_file():
            shutil.copy2(source, workspace / name)
            reused = True
    if not reused:
        return False
    if (workspace / "image-review.json").is_file():
        _record_stage_artifacts(
            manifest,
            "images",
            workspace,
            (
                "images.json",
                "image-observations.json",
                "image-review.template.json",
            ),
        )
        _record_stage_artifacts(
            manifest,
            "image_review",
            workspace,
            ("image-review.json",),
        )
        _set_stage(manifest, "images", "complete")
        _set_stage(manifest, "image_review", "complete")
    return True


def _start_versioned_requirement(args: argparse.Namespace) -> int:
    source = str(args.input).strip()
    if not source:
        print("--input must not be empty", file=sys.stderr)
        return 2
    project = Path(args.project or ".").expanduser().resolve()
    knowledge_base_inputs = [
        str(value or "").strip()
        for value in (getattr(args, "knowledge_base", None) or [])
        if str(value or "").strip()
    ]
    try:
        raw_text, normalized_text, final_url, content_type = (
            _read_normalized_source(source)
        )
        knowledge_base_entries = _read_knowledge_base_entries(
            knowledge_base_inputs
        )
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    content_hash = _canonical_content_hash(normalized_text)
    contract_sha256 = _skill_contract_hash()
    image_entries = _image_hash_entries_for_text(normalized_text, final_url)
    source_bundle_sha256 = _image_entries_bundle_hash(
        content_hash,
        contract_sha256,
        image_entries,
        knowledge_base_entries=knowledge_base_entries,
    )
    preflight = {
        "text": raw_text,
        "normalized_text": normalized_text,
        "final_url": final_url,
        "content_type": content_type,
        "images": image_entries,
        "knowledge_base_entries": knowledge_base_entries,
    }
    source_key = _canonical_source_key(final_url)
    derived_name = _requirement_name_from_source(
        normalized_text,
        final_url,
        source,
    )
    requirement_id = _safe_requirement_name(
        str(getattr(args, "requirement_id", None) or derived_name).strip()
    )
    requirement_dir = _requirement_dir(project, requirement_id)
    try:
        metadata = _load_requirement_metadata(requirement_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    title = str(
        getattr(args, "requirement_name", None)
        or metadata.get("title")
        or derived_name
    ).strip()
    latest = _latest_version(metadata)
    requested_mode = str(getattr(args, "mode", "auto") or "auto")
    reason = str(getattr(args, "reason", "") or "").strip()
    latest_bundle = str(latest.get("source_bundle_sha256") or "")
    if not latest_bundle and latest:
        try:
            latest_workspace = (
                project / str(latest.get("workspace") or "")
            ).resolve()
            _, latest_manifest = _load_manifest(str(latest_workspace))
            latest_bundle = str(
                latest_manifest.get("source_bundle_sha256") or ""
            )
        except (OSError, ValueError, json.JSONDecodeError):
            latest_bundle = ""
    same_bundle = bool(
        latest
        and latest.get("content_sha256") == content_hash
        and (not latest_bundle or latest_bundle == source_bundle_sha256)
    )
    if requested_mode not in START_MODES:
        print(f"unsupported analysis mode: {requested_mode}", file=sys.stderr)
        return 2
    if requested_mode == "review" and not same_bundle:
        print(
            "--mode review requires an existing version with the same "
            "source bundle hash",
            file=sys.stderr,
        )
        return 2
    if requested_mode == "full" and same_bundle and not reason:
        print(
            "--mode full on an existing baseline requires --reason",
            file=sys.stderr,
        )
        return 2

    if same_bundle and requested_mode == "auto":
        workspace = (project / str(latest.get("workspace") or "")).resolve()
        if not (workspace / "manifest.json").is_file():
            print("indexed requirement version workspace is missing", file=sys.stderr)
            return 2
        manifest_path, existing_manifest = _load_manifest(str(workspace))
        existing_manifest["contract_sha256"] = contract_sha256
        existing_manifest["source_bundle_sha256"] = source_bundle_sha256
        _save_manifest(manifest_path, existing_manifest)
        collect_code, collect_payload = _capture_handler(
            cmd_collect,
            argparse.Namespace(
                workspace=str(workspace),
                force=bool(args.force),
                preflight=preflight,
            ),
        )
        _, manifest = _load_manifest(str(workspace))
        status = _status_payload(str(workspace), manifest)
        _print(
            {
                "created": False,
                "reused": True,
                "requirements_versioned": True,
                "analysis_mode": str(
                    manifest.get("analysis_mode") or "initial"
                ),
                "requirement_id": requirement_id,
                "requirement_name": title,
                "analysis_id": manifest.get("analysis_id"),
                "version": manifest.get("version_number"),
                "version_label": manifest.get("version_label"),
                "source_bundle_sha256": source_bundle_sha256,
                "workspace": str(workspace),
                "collect": collect_payload,
                "package_status": status["package_status"],
                "next_stage": status["next_stage"],
                "next_action": status["next_action"],
            }
        )
        return collect_code

    versions = [
        item
        for item in metadata.get("versions") or []
        if isinstance(item, dict)
    ]
    version_number = max(
        (int(item.get("version") or 0) for item in versions),
        default=0,
    ) + 1
    version_label = f"v{version_number:03d}-{content_hash[:12]}"
    workspace = requirement_dir / "versions" / version_label
    analysis_id = f"{requirement_id}-{version_label}"
    now = _now()
    parent_workspace = ""
    parent_analysis_id = ""
    parent_manifest: dict[str, Any] = {}
    baseline: dict[str, Any] = {}
    if latest:
        try:
            latest_workspace, parent_manifest, baseline = (
                _load_version_baseline(project, latest)
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        parent_workspace = str(latest_workspace)
        parent_analysis_id = str(latest.get("analysis_id") or "")
    if requested_mode == "review" and not baseline:
        print(
            "--mode review requires an existing baseline snapshot",
            file=sys.stderr,
        )
        return 2
    if latest and baseline:
        analysis_mode = (
            "review"
            if same_bundle and requested_mode == "review"
            else "full_with_baseline"
        )
    else:
        if requested_mode == "review":
            print(
                "--mode review requires an existing baseline snapshot",
                file=sys.stderr,
            )
            return 2
        analysis_mode = "initial"
    baseline_parent_workspace = (
        (project / str(latest.get("workspace") or "")).resolve()
        if latest
        else Path()
    )
    manifest_path = workspace / "manifest.json"
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "analysis_id": analysis_id,
        "requirement_id": requirement_id,
        "requirement_name": title,
        "project": str(project),
        "input": source,
        "knowledge_base_inputs": knowledge_base_inputs,
        "source_key": source_key,
        "content_sha256": content_hash,
        "source_bundle_sha256": source_bundle_sha256,
        "contract_sha256": contract_sha256,
        "analysis_mode": analysis_mode,
        "reanalyze_reason": reason,
        "version_number": version_number,
        "version_label": version_label,
        "parent_analysis_id": parent_analysis_id,
        "parent_workspace": parent_workspace,
        "baseline_analysis_id": str(
            parent_manifest.get("analysis_id") or ""
        ),
        "baseline_snapshot": str(
            Path(
                str(
                    parent_manifest.get("current_baseline_snapshot")
                    or parent_manifest.get("baseline_snapshot")
                    or ""
                )
            )
            if (
                parent_manifest.get("current_baseline_snapshot")
                or parent_manifest.get("baseline_snapshot")
            )
            else ""
        ),
        "baseline_sha256": str(
            parent_manifest.get("current_baseline_sha256")
            or baseline.get("baseline_sha256")
            or ""
        ),
        "next_rule_seq": max(
            int(parent_manifest.get("next_rule_seq") or 1),
            int(baseline.get("next_rule_seq") or 1),
            _next_numeric_id(baseline.get("rules") or [], "BR"),
        ),
        "next_issue_seq": max(
            int(parent_manifest.get("next_issue_seq") or 1),
            int(baseline.get("next_issue_seq") or 1),
            _next_numeric_id(baseline.get("issues") or [], "Q"),
        ),
        "created_at": now,
        "updated_at": now,
        "package_status": "incomplete",
        "stages": {
            stage: {"status": "pending", "updated_at": None}
            for stage in STAGES
        },
    }
    _write_json(manifest_path, manifest)
    _sync_requirement_records(workspace, manifest)
    collect_code, collect_payload = _capture_handler(
        cmd_collect,
        argparse.Namespace(
            workspace=str(workspace),
            force=False,
            preflight=preflight,
            knowledge_base=getattr(args, "knowledge_base", None) or [],
        ),
    )
    _, manifest = _load_manifest(str(workspace))
    if (
        collect_code == 0
        and str(manifest.get("source_bundle_sha256") or "")
        != source_bundle_sha256
    ):
        print(
            "source bundle changed during collection; refusing to reuse "
            "the selected analysis mode",
            file=sys.stderr,
        )
        return 2
    if (
        collect_code == 0
        and analysis_mode == "review"
        and baseline_parent_workspace.is_dir()
    ):
        reused_images = _reuse_parent_image_results(
            workspace,
            baseline_parent_workspace,
            manifest,
            parent_manifest,
        )
        try:
            current_images = _load_json(workspace / "images.json").get(
                "images"
            ) or []
        except (OSError, ValueError, json.JSONDecodeError):
            current_images = []
        if current_images and not reused_images:
            print(
                "image bundle changed during review preparation; "
                "refusing to reuse parent image review",
                file=sys.stderr,
            )
            return 2
        if reused_images:
            _save_manifest(manifest_path, manifest)
    status = _status_payload(str(workspace), manifest)
    _print(
        {
            "created": True,
            "reused": False,
            "requirements_versioned": True,
            "analysis_mode": analysis_mode,
            "requirement_id": requirement_id,
            "requirement_name": title,
            "analysis_id": analysis_id,
            "version": version_number,
            "version_label": version_label,
            "parent_analysis_id": parent_analysis_id,
            "baseline_sha256": str(
                manifest.get("baseline_sha256") or ""
            ),
            "source_bundle_sha256": source_bundle_sha256,
            "workspace": str(workspace),
            "collect": collect_payload,
            "package_status": status["package_status"],
            "next_stage": status["next_stage"],
            "next_action": status["next_action"],
        }
    )
    return collect_code


def cmd_start(args: argparse.Namespace) -> int:
    args.project = str(args.project or ".")
    if not args.analysis_id:
        return _start_versioned_requirement(args)
    if str(getattr(args, "mode", "auto") or "auto") == "review":
        print(
            "baseline review requires versioned analysis; remove --analysis-id",
            file=sys.stderr,
        )
        return 2
    init_code, init_payload = _capture_handler(
        cmd_init,
        argparse.Namespace(
            project=args.project,
            input=args.input,
            analysis_id=args.analysis_id,
            knowledge_base=getattr(args, "knowledge_base", None) or [],
        ),
    )
    if init_code != 0:
        _print(init_payload)
        return init_code
    workspace = str(init_payload["workspace"])
    collect_code, collect_payload = _capture_handler(
        cmd_collect,
        argparse.Namespace(
            workspace=workspace,
            force=args.force,
            knowledge_base=getattr(args, "knowledge_base", None) or [],
        ),
    )
    _, manifest = _load_manifest(workspace)
    status = _status_payload(workspace, manifest)
    _print(
        {
            **init_payload,
            "collect": collect_payload,
            "package_status": status["package_status"],
            "next_stage": status["next_stage"],
            "next_action": status["next_action"],
        }
    )
    return collect_code


def _detect_submission_kind(payload: dict[str, Any]) -> str:
    if isinstance(payload.get("rule_changes"), list) and isinstance(
        payload.get("issue_changes"),
        list,
    ):
        return "baseline_review"
    if isinstance(payload.get("rule_analysis"), dict) and isinstance(
        payload.get("image_observations"),
        dict,
    ):
        return "combined"
    if "chunk_id" in payload:
        return "chunks"
    if isinstance(payload.get("images"), list):
        if any(
            isinstance(item, dict) and item.get("decision")
            for item in payload["images"]
        ):
            return "review"
        return "images"
    if "rule_updates" in payload or "rule_removals" in payload:
        return "rule_patch"
    if "groups" in payload:
        return "consistency"
    if isinstance(payload.get("rules"), list):
        return "rule_analysis"
    raise ValueError("cannot detect submission kind; pass --kind explicitly")


def cmd_submit(args: argparse.Namespace) -> int:
    paths = [Path(path).expanduser() for path in args.input]
    try:
        payloads = [_load_json(path) for path in paths]
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        kind = (
            args.kind
            if args.kind != "auto"
            else _detect_submission_kind(payloads[0])
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        _, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    analysis_mode = str(manifest.get("analysis_mode") or "initial")
    if analysis_mode == "review" and kind in {
        "combined",
        "rule_analysis",
        "chunks",
    }:
        print(
            "review mode accepts BaselineReviewPatch only; "
            "use `submit --kind baseline_review`",
            file=sys.stderr,
        )
        return 2
    if (
        analysis_mode in BASELINE_ANALYSIS_MODES
        and kind == "chunks"
    ):
        print(
            "baseline-aware analyses do not accept chunked submissions",
            file=sys.stderr,
        )
        return 2
    if kind == "baseline_review" and analysis_mode != "review":
        print(
            "BaselineReviewPatch requires `start --mode review`",
            file=sys.stderr,
        )
        return 2
    if kind == "combined":
        if len(paths) != 1:
            print("combined submission requires exactly one input", file=sys.stderr)
            return 2
        combined = payloads[0]
        if combined.get("schema_version") != 1:
            print("combined schema_version must be 1", file=sys.stderr)
            return 2
        try:
            context = _load_json(
                Path(args.workspace).expanduser().resolve() / "context.json"
            )
            workspace_images = _load_json(
                Path(args.workspace).expanduser().resolve() / "images.json"
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if combined.get("context_id") != context.get("context_id"):
            print("combined context_id does not match workspace", file=sys.stderr)
            return 2
        rule_analysis_payload = combined.get("rule_analysis")
        image_payload = combined.get("image_observations")
        if not isinstance(rule_analysis_payload, dict) or not isinstance(image_payload, dict):
            print(
                "combined submission requires object rule_analysis and image_observations",
                file=sys.stderr,
            )
            return 2
        workspace_path = Path(args.workspace).expanduser().resolve()
        image_temp = workspace_path / ".combined-image-observations.json"
        rule_analysis_temp = workspace_path / ".combined-rules.json"
        image_result: dict[str, Any] = {"ingested": False, "skipped": True}
        review_result: dict[str, Any] = {"reviewed": False, "skipped": True}
        rule_analysis_code = 2
        rule_analysis_result: dict[str, Any] = {}
        try:
            if workspace_images.get("images"):
                _write_json(image_temp, image_payload)
                image_code, image_result = _capture_handler(
                    cmd_ingest_images,
                    argparse.Namespace(
                        workspace=args.workspace,
                        input=str(image_temp),
                        auto_review=not args.no_auto_review,
                    ),
                )
                if image_code != 0:
                    _print(
                        {
                            "submitted": False,
                            "kind": "combined",
                            "result": {"images": image_result},
                        }
                    )
                    return image_code
            _write_json(rule_analysis_temp, rule_analysis_payload)
            rule_analysis_code, rule_analysis_result = _capture_handler(
                cmd_ingest_rule_analysis,
                argparse.Namespace(
                    workspace=args.workspace,
                    input=str(rule_analysis_temp),
                    auto_review=not args.no_auto_review,
                ),
            )
            if rule_analysis_code == 0:
                review_result = rule_analysis_result.get(
                    "auto_review",
                    review_result,
                )
        finally:
            _remove_files(
                workspace_path,
                (".combined-image-observations.json", ".combined-rules.json"),
            )
        _print(
            {
                "submitted": rule_analysis_code == 0,
                "kind": "combined",
                "result": {
                    "images": image_result,
                    "rule_analysis": rule_analysis_result,
                    "review": review_result,
                },
            }
        )
        return rule_analysis_code
    if kind == "chunks":
        handler = cmd_merge_rule_analysis_chunks
        handler_args = argparse.Namespace(
            workspace=args.workspace,
            input=[str(path) for path in paths],
        )
    else:
        if len(paths) != 1:
            print(f"{kind} submission requires exactly one input", file=sys.stderr)
            return 2
        input_path = str(paths[0])
        if kind == "rule_analysis":
            handler = cmd_ingest_rule_analysis
            handler_args = argparse.Namespace(
                workspace=args.workspace,
                input=input_path,
                auto_review=not args.no_auto_review,
            )
        elif kind == "images":
            handler = cmd_ingest_images
            handler_args = argparse.Namespace(
                workspace=args.workspace,
                input=input_path,
                auto_review=not args.no_auto_review,
            )
        elif kind == "consistency":
            handler = cmd_ingest_consistency
            handler_args = argparse.Namespace(
                workspace=args.workspace,
                input=input_path,
            )
        elif kind == "rule_patch":
            handler = cmd_ingest_rule_patch
            handler_args = argparse.Namespace(
                workspace=args.workspace,
                input=input_path,
            )
        elif kind == "baseline_review":
            handler = cmd_ingest_baseline_review
            handler_args = argparse.Namespace(
                workspace=args.workspace,
                input=input_path,
            )
        elif kind == "review":
            handler = cmd_review_images
            handler_args = argparse.Namespace(
                workspace=args.workspace,
                input=input_path,
                reviewer=None,
                decision=None,
                policy=None,
            )
        else:
            print(f"unsupported submission kind: {kind}", file=sys.stderr)
            return 2
    code, result = _capture_handler(handler, handler_args)
    _print({"submitted": code == 0, "kind": kind, "result": result})
    return code


def _normalize_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _read_source(source: str) -> tuple[str, str, str]:
    windows_path = Path(source).expanduser()
    parsed = urllib.parse.urlparse(source)
    if parsed.scheme in {"http", "https"}:
        request = urllib.request.Request(
            source,
            headers={
                "User-Agent": "requirement-refiner/1",
                "Accept": "text/markdown,text/plain;q=0.9,*/*;q=0.5",
            },
        )
        with urllib.request.urlopen(request, timeout=40) as response:
            raw = response.read()
            final_url = response.geturl()
            content_type = response.headers.get_content_type()
        return raw.decode("utf-8-sig"), final_url, content_type

    if parsed.scheme == "file":
        path = Path(urllib.request.url2pathname(parsed.path))
    elif len(parsed.scheme) == 1 or not parsed.scheme:
        path = windows_path
    else:
        raise ValueError(f"unsupported input scheme: {parsed.scheme}")

    if path.is_dir():
        candidates = sorted(
            child
            for child in path.iterdir()
            if child.is_file()
            and child.suffix.lower() in {".md", ".markdown", ".txt"}
        )
        if len(candidates) != 1:
            raise ValueError(
                "local directory must contain exactly one Markdown or text "
                f"document; found {len(candidates)}"
            )
        path = candidates[0]
    if not path.is_file():
        raise FileNotFoundError(f"input document not found: {path}")
    return path.read_text(encoding="utf-8-sig"), path.resolve().as_uri(), "text/markdown"


def _srcset_urls(value: str) -> list[str]:
    urls: list[str] = []
    for candidate in value.split(","):
        parts = candidate.strip().split()
        if parts:
            urls.append(parts[0])
    return urls


class _HTMLToMarkdown(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.images: list[dict[str, str]] = []
        self.skip_depth = 0
        self.pre_depth = 0
        self.inline_code_depth = 0
        self.table_depth = 0
        self.table_rows: list[list[str]] = []
        self.table_row: list[str] = []
        self.table_cell: list[str] = []
        self.in_table_cell = False

    def _add_image(self, src: str, alt: str) -> None:
        if src:
            self.images.append({"src": src, "alt": alt})
            self.parts.append(f"\n![{alt}]({src})\n")

    def _flush_table(self) -> None:
        if not self.table_rows:
            return
        width = max(len(row) for row in self.table_rows)
        rows = [
            [re.sub(r"\s+", " ", cell).strip().replace("|", r"\|") for cell in row]
            + [""] * (width - len(row))
            for row in self.table_rows
        ]
        header = "| " + " | ".join(rows[0]) + " |"
        separator = "| " + " | ".join("---" for _ in range(width)) + " |"
        body = ["| " + " | ".join(row) + " |" for row in rows[1:]]
        self.parts.append("\n\n" + "\n".join([header, separator, *body]) + "\n\n")
        self.table_rows = []
        self.table_row = []
        self.table_cell = []
        self.in_table_cell = False

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        values = {key: value or "" for key, value in attrs}
        if tag in {"script", "style"}:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag == "table":
            self.table_depth += 1
            if self.table_depth == 1:
                self.table_rows = []
            return
        if self.table_depth:
            if tag == "tr":
                self.table_row = []
            elif tag in {"td", "th"}:
                self.in_table_cell = True
                self.table_cell = []
            elif tag == "br" and self.in_table_cell:
                self.table_cell.append(" ")
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in {"p", "div", "section", "article", "tr"} or tag == "br":
            self.parts.append("\n")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag == "pre":
            self.pre_depth += 1
            self.parts.append("\n```\n")
        elif tag == "code":
            if not self.pre_depth:
                self.inline_code_depth += 1
                self.parts.append("`")
        elif tag == "img":
            alt = values.get("alt") or ""
            sources = [
                values.get("src") or "",
                values.get("data-src") or "",
                *_srcset_urls(values.get("srcset") or ""),
            ]
            for src in dict.fromkeys(source for source in sources if source):
                self._add_image(src, alt)
        elif tag == "source":
            alt = values.get("alt") or ""
            for src in _srcset_urls(values.get("srcset") or ""):
                self._add_image(src, alt)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        if self.table_depth:
            if tag in {"td", "th"} and self.in_table_cell:
                self.table_row.append("".join(self.table_cell))
                self.table_cell = []
                self.in_table_cell = False
            elif tag == "tr":
                if self.table_row:
                    self.table_rows.append(self.table_row)
                self.table_row = []
            elif tag == "table":
                self.table_depth = max(0, self.table_depth - 1)
                if self.table_depth == 0:
                    self._flush_table()
            return
        if tag == "pre":
            self.parts.append("\n```\n")
            self.pre_depth = max(0, self.pre_depth - 1)
            return
        if tag == "code":
            if not self.pre_depth and self.inline_code_depth:
                self.parts.append("`")
                self.inline_code_depth -= 1
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return
        if self.table_depth:
            if self.in_table_cell:
                self.table_cell.append(data)
            return
        self.parts.append(data)

    def markdown(self) -> str:
        if self.table_rows:
            self._flush_table()
        text = html_lib.unescape("".join(self.parts))
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip() + "\n"


def _html_document(text: str) -> tuple[str, list[dict[str, str]]]:
    parser = _HTMLToMarkdown()
    parser.feed(text)
    parser.close()
    return parser.markdown(), parser.images


def _download_image(url: str, *, allow_file: bool) -> tuple[bytes, str]:
    scheme = urllib.parse.urlparse(url).scheme.lower()
    if scheme not in {"http", "https", "file"}:
        raise ValueError(f"unsupported image URL scheme: {scheme or 'missing'}")
    if scheme == "file" and not allow_file:
        raise ValueError("unsupported image URL scheme: file")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "requirement-refiner/1"},
    )
    with urllib.request.urlopen(request, timeout=40) as response:
        mime = response.headers.get_content_type()
        payload = response.read(MAX_IMAGE_BYTES + 1)
    if len(payload) > MAX_IMAGE_BYTES:
        raise ValueError(
            f"image exceeds size limit: {MAX_IMAGE_BYTES} bytes"
        )
    if not mime.startswith("image/") and mime != "application/octet-stream":
        raise ValueError(f"unsupported image MIME type: {mime}")
    return payload, mime


def _image_schema() -> dict[str, Any]:
    return {
        "title": "ImageObservations",
        "type": "object",
        "additionalProperties": False,
        "required": ["schema_version", "context_id", "images"],
        "properties": {
            "schema_version": {"type": "integer", "const": 1},
            "context_id": {"type": "string"},
            "images": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "image_id",
                        "sha256",
                        "content_kind",
                        "relevance",
                        "confidence",
                        "observations_zh",
                        "candidate_rules",
                        "complete",
                        "uncertainty",
                    ],
                    "properties": {
                        "image_id": {"type": "string"},
                        "sha256": {"type": "string"},
                        "content_kind": {"type": "string"},
                        "relevance": {
                            "type": "string",
                            "enum": sorted(IMAGE_RELEVANCE),
                        },
                        "confidence": {
                            "type": "number",
                            "minimum": 0,
                            "maximum": 1,
                        },
                        "observations_zh": {"type": "string"},
                        "candidate_rules": {"type": "array"},
                        "complete": {"type": "boolean"},
                        "uncertainty": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                },
            },
        },
    }


def _auto_ignore_image(
    observation: dict[str, Any],
) -> tuple[bool, str]:
    relevance = str(observation.get("relevance") or "rule_bearing")
    confidence = float(observation.get("confidence") or 0)
    candidate_rules = observation.get("candidate_rules") or []
    uncertainty = [
        str(value)
        for value in observation.get("uncertainty") or []
        if str(value).strip()
    ]
    if relevance not in {"contextual", "decorative"}:
        return False, "image may contain business rules"
    if candidate_rules:
        return False, "image produced rule candidates"
    if not observation.get("complete"):
        return False, "image observation is incomplete"
    if uncertainty:
        return False, "image observation has uncertainty"
    if confidence < AUTO_IGNORE_CONFIDENCE:
        return False, "image relevance confidence is too low"
    return (
        True,
        (
            f"{relevance} image with no rule candidates and "
            f"confidence {confidence:.2f}"
        ),
    )


def _automatic_image_decision(
    observation: dict[str, Any],
) -> dict[str, Any]:
    auto_ignore, reason = _auto_ignore_image(observation)
    confidence = float(observation.get("confidence") or 0)
    uncertainty = [
        str(value)
        for value in observation.get("uncertainty") or []
        if str(value).strip()
    ]
    if auto_ignore:
        return {
            "decision": "ignore",
            "confirmed_transcript_zh": "",
            "decided_by": "system:image-triage",
            "reason": reason,
        }
    if (
        observation.get("complete")
        and not uncertainty
        and confidence >= AUTO_IGNORE_CONFIDENCE
    ):
        return {
            "decision": "accept",
            "confirmed_transcript_zh": str(
                observation.get("observations_zh") or ""
            ),
            "decided_by": "system:image-auto-review",
            "reason": (
                "complete high-confidence image: "
                f"relevance={observation.get('relevance')}, "
                f"confidence={confidence:.2f}"
            ),
        }
    reasons = [
        reason
        for reason in (
            "" if observation.get("complete") else "observation is incomplete",
            (
                "observation has uncertainty"
                if uncertainty
                else ""
            ),
            (
                "confidence is too low"
                if confidence < AUTO_IGNORE_CONFIDENCE
                else ""
            ),
        )
        if reason
    ]
    return {
        "decision": "defer",
        "confirmed_transcript_zh": "",
        "decided_by": "system:image-auto-review",
        "reason": "\uff1b".join(reasons) or "automatic review could not decide",
    }


def _strip_frontmatter(text: str) -> str:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for index in range(1, len(lines)):
        if lines[index].strip() in {"---", "..."}:
            return "\n".join(lines[index + 1 :])
    return text


def _split_sections(text: str, doc: str) -> list[dict[str, Any]]:
    body = _strip_frontmatter(text)
    sections: list[dict[str, Any]] = []
    headings: list[tuple[int, str]] = []
    current_path = Path(doc).name
    current_number: str | None = None
    current_title = ""
    current_level: int | None = None
    buffer: list[str] = []

    def flush(next_level: int | None = None) -> None:
        content = "\n".join(buffer).strip()
        if not content:
            has_child = (
                next_level is not None
                and current_level is not None
                and next_level > current_level
            )
            if current_title and not has_child:
                sections.append(
                    {
                        "path": current_path,
                        "number": current_number,
                        "text": "",
                        "quote": current_title,
                        "include": True,
                        "empty_section": True,
                    }
                )
            return
        sections.append(
            {
                "path": current_path,
                "number": current_number,
                "text": content,
                "include": True,
            }
        )

    for line in body.splitlines():
        match = HEADING_RE.match(line)
        if match is None:
            buffer.append(line)
            continue
        level = len(match.group(1))
        flush(level)
        buffer = []
        title = re.sub(r"\s*#+$", "", match.group(2)).strip()
        while headings and headings[-1][0] >= level:
            headings.pop()
        headings.append((level, title))
        current_path = " > ".join(item[1] for item in headings)
        current_title = title
        current_level = level
        number = re.match(r"^(\d+(?:\.\d+)*)[\s.、\uff0e]", title)
        current_number = number.group(1) if number else None
    flush()
    return sections


def _declared_pages(sections: list[dict[str, Any]]) -> set[str]:
    scope_text = ""
    for section in sections:
        path = str(section.get("path") or "")
        if any(hint in path for hint in DECLARED_SCOPE_PATH_HINTS):
            scope_text += "\n" + str(section.get("text") or "")
    if not scope_text and sections:
        raw = str(sections[0].get("text") or "")
        match = re.search(r"覆盖页面[：:]\s*(.{0,300})", raw)
        if match:
            scope_text = match.group(1)
    return {match.group(0) for match in PAGE_ID_RE.finditer(scope_text)}


def _detailed_pages(sections: list[dict[str, Any]]) -> set[str]:
    pages: set[str] = set()
    for section in sections:
        path = str(section.get("path") or "")
        text = str(section.get("text") or "")
        if len(text) < DETAIL_MIN_CHARS:
            continue
        if any(hint in path for hint in SCOPE_PATH_HINTS):
            continue
        pages.update(match.group(0) for match in PAGE_ID_RE.finditer(path))
    return pages


def _document_structure_warnings(
    doc: str,
    sections: list[dict[str, Any]],
) -> list[str]:
    warnings: list[str] = []
    if not sections:
        return warnings
    for section in sections:
        if section.get("empty_section"):
            warnings.append(f"empty_section:{doc}#{section.get('path')}")
    path_counts: dict[str, int] = {}
    for section in sections:
        path = str(section.get("path") or "")
        path_counts[path] = path_counts.get(path, 0) + 1
    for path in sorted(path for path, count in path_counts.items() if count > 1):
        warnings.append(f"duplicate_section_path:{doc}#{path}")

    total_chars = sum(
        len(str(section.get("text") or "")) for section in sections
    )
    paths = [str(section.get("path") or "") for section in sections]
    if len(sections) == 1 and total_chars >= STRUCTURE_MIN_CHARS:
        warnings.append(f"sections_collapsed:{doc}")
    if total_chars >= STRUCTURE_MIN_CHARS and not any(
        " > " in path for path in paths
    ):
        warnings.append(f"section_path_flat:{doc}")
    declared = _declared_pages(sections)
    missing = sorted(declared - _detailed_pages(sections))
    if missing:
        warnings.append(
            f"declared_scope_uncovered:{doc}:{','.join(missing)}"
        )
    return warnings


def _empty_section_gap_errors(
    context: dict[str, Any],
    gaps: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    document_gaps = [
        gap
        for gap in gaps
        if isinstance(gap, dict)
        and str(gap.get("kind") or "") == "document_structure"
    ]
    for document in context.get("documents") or []:
        if not isinstance(document, dict):
            continue
        doc = str(document.get("doc") or "")
        for section in document.get("sections") or []:
            if not isinstance(section, dict) or not section.get("empty_section"):
                continue
            path = str(section.get("path") or "")
            title = str(section.get("quote") or "")
            covered = False
            for gap in document_gaps:
                text = "\n".join(
                    str(gap.get(key) or "")
                    for key in ("desc", "reason", "suggested_resolution")
                )
                if (path and path in text) or (title and title in text):
                    covered = True
                    break
            if not covered:
                errors.append(
                    f"empty section requires document_structure gap: {doc}#{path}"
                )
    return errors


def _rule_analysis_schema() -> dict[str, Any]:
    return {
        "title": "RuleDraft",
        "type": "object",
        "additionalProperties": False,
        "required": ["schema_version", "context_id", "rules"],
        "properties": {
            "schema_version": {"type": "integer", "const": 1},
            "context_id": {"type": "string"},
            "summary": {"type": "string"},
            "removed_rules": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["rule_id", "change_reason"],
                    "properties": {
                        "rule_id": {"type": "string"},
                        "change_reason": {
                            "type": "string",
                            "minLength": 1,
                        },
                    },
                },
            },
            "resolved_issues": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["fingerprint", "change_reason"],
                    "properties": {
                        "fingerprint": {"type": "string"},
                        "change_reason": {
                            "type": "string",
                            "minLength": 1,
                        },
                    },
                },
            },
            "rules": {
                "type": "array",
                "maxItems": MAX_RULES,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["text", "source"],
                    "properties": {
                        "rule_id": {"type": ["string", "null"]},
                        "text": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": MAX_RULE_TEXT_CHARS,
                        },
                        "type": {
                            "type": "string",
                            "enum": sorted(RULE_TYPES),
                        },
                        "entities": {
                            "type": "array",
                            "maxItems": MAX_RULE_ENTITIES,
                            "items": {"type": "string"},
                        },
                        "fields": {
                            "type": "array",
                            "maxItems": MAX_RULE_FIELDS,
                            "items": {"type": "string"},
                        },
                        "constraints": {
                            "type": "array",
                            "maxItems": MAX_RULE_CONSTRAINTS,
                            "items": {
                                "type": "object",
                                "required": ["field", "operator"],
                                "properties": {
                                    "field": {"type": "string"},
                                    "operator": {
                                        "type": "string",
                                        "enum": sorted(RULE_OPERATORS),
                                    },
                                    "values": {
                                        "type": "array",
                                        "maxItems": MAX_CONSTRAINT_VALUES,
                                        "items": {"type": ["string", "number"]},
                                    },
                                    "condition": {"type": "string"},
                                    "error_code": {"type": "string"},
                                    "exhaustive": {"type": ["boolean", "null"]},
                                },
                            },
                        },
                        "relations": {
                            "type": "array",
                            "maxItems": MAX_RULE_RELATIONS,
                            "items": {
                                "type": "object",
                                "required": [
                                    "target",
                                    "op",
                                    "description",
                                    "evidence",
                                ],
                                "properties": {
                                    "relation_id": {"type": "string"},
                                    "assertion_kind": {
                                        "type": "string",
                                        "enum": ["body_field", "db_row"],
                                    },
                                    "target": {"type": "string"},
                                    "op": {"type": "string"},
                                    "expect": {},
                                    "where": {"type": "object"},
                                    "wait_ms": {
                                        "type": "integer",
                                        "minimum": 0,
                                        "maximum": 60000,
                                    },
                                    "description": {"type": "string"},
                                    "evidence": {"type": "string"},
                                },
                            },
                        },
                        "source": {
                            "type": "object",
                            "required": ["quote"],
                            "properties": {
                                "doc": {"type": "string"},
                                "section": {"type": ["string", "null"]},
                                "number": {"type": ["string", "null"]},
                                "quote": {"type": "string"},
                                "kind": {
                                    "type": "string",
                                    "enum": sorted(SOURCE_KINDS),
                                },
                                "quote_zh": {"type": "string"},
                                "question_id": {"type": "string"},
                                "fingerprint": {"type": "string"},
                                "based_on": {
                                    "type": "object",
                                    "required": ["quote"],
                                    "properties": {
                                        "doc": {"type": "string"},
                                        "section": {"type": ["string", "null"]},
                                        "number": {"type": ["string", "null"]},
                                        "quote": {"type": "string"},
                                        "quote_zh": {"type": "string"},
                                    },
                                },
                            },
                        },
                        "authority": {"type": "string", "enum": ["A", "B"]},
                        "impact": {"type": "string"},
                        "priority": {"type": "string"},
                        "reasoning": {"type": "string"},
                        "supersedes_rule_id": {
                            "type": ["string", "null"],
                        },
                        "change_reason": {"type": "string"},
                    },
                },
            },
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["text", "suggested_resolution"],
                    "properties": {
                        "id": {"type": "string"},
                        "text": {"type": "string", "minLength": 1},
                        "reason": {"type": "string"},
                        "impact": {"type": "string"},
                        "source": {"type": "string"},
                        "suggested_resolution": {
                            "type": "string",
                            "minLength": 1,
                        },
                        "related_rule_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "blocking": {"type": "boolean"},
                        "supersedes_fingerprint": {"type": "string"},
                        "change_reason": {"type": "string"},
                    },
                },
            },
            "gaps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["desc", "reason", "suggested_resolution"],
                    "properties": {
                        "kind": {
                            "type": "string",
                            "enum": sorted(GAP_KINDS),
                        },
                        "desc": {"type": "string", "minLength": 1},
                        "reason": {"type": "string", "minLength": 1},
                        "blocking": {"type": "boolean"},
                        "suggested_resolution": {
                            "type": "string",
                            "minLength": 1,
                        },
                        "related_interfaces": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "check_dimension": {
                            "type": ["string", "null"],
                            "enum": [*sorted(CHECK_DIMENSIONS), None],
                        },
                        "affected_rule_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "supersedes_fingerprint": {"type": "string"},
                        "change_reason": {"type": "string"},
                    },
                },
            },
            "conflicts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["topic", "kind", "suggested_resolution"],
                    "properties": {
                        "topic": {"type": "string"},
                        "kind": {
                            "type": "string",
                            "enum": sorted(CONFLICT_KINDS),
                        },
                        "severity": {
                            "type": ["string", "null"],
                            "enum": [*sorted(CONFLICT_SEVERITIES), None],
                        },
                        "rule_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "rule_keys": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "docs": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "decision": {"type": "string"},
                        "suggested_resolution": {
                            "type": "string",
                            "minLength": 1,
                        },
                        "supersedes_fingerprint": {"type": "string"},
                        "change_reason": {"type": "string"},
                    },
                },
            },
        },
    }


def _baseline_review_schema() -> dict[str, Any]:
    rule_item_schema = _rule_analysis_schema()["properties"]["rules"]["items"]
    return {
        "title": "BaselineReviewPatch",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "schema_version",
            "context_id",
            "baseline_sha256",
            "summary",
            "rule_changes",
            "issue_changes",
        ],
        "properties": {
            "schema_version": {"type": "integer", "const": 1},
            "context_id": {"type": "string"},
            "baseline_sha256": {"type": "string", "minLength": 1},
            "summary": {"type": "string"},
            "rule_changes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["action", "change_reason"],
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["add", "modify", "remove"],
                        },
                        "rule_id": {"type": ["string", "null"]},
                        "rule": rule_item_schema,
                        "change_reason": {
                            "type": "string",
                            "minLength": 1,
                        },
                    },
                },
            },
            "issue_changes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "action",
                        "kind",
                        "change_reason",
                    ],
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["add", "modify", "resolve"],
                        },
                        "kind": {
                            "type": "string",
                            "enum": ["question", "gap", "conflict"],
                        },
                        "fingerprint": {"type": ["string", "null"]},
                        "issue": {"type": "object"},
                        "change_reason": {
                            "type": "string",
                            "minLength": 1,
                        },
                    },
                },
            },
        },
    }


def _combined_schema(
    rule_schema: dict[str, Any],
    image_schema: dict[str, Any],
) -> dict[str, Any]:
    return {
        "title": "CombinedAnalysis",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "schema_version",
            "context_id",
            "rule_analysis",
            "image_observations",
        ],
        "properties": {
            "schema_version": {"type": "integer", "const": 1},
            "context_id": {"type": "string"},
            "rule_analysis": rule_schema,
            "image_observations": image_schema,
        },
    }


def _prompt_markdown(
    context: dict[str, Any],
    schema: dict[str, Any],
    image_schema: dict[str, Any],
    confirmations: dict[str, Any] | None = None,
    baseline: dict[str, Any] | None = None,
) -> str:
    reference = SKILL_ROOT / "references" / "rule-analysis-core.md"
    full_reference = SKILL_ROOT / "references" / "rule-analysis.md"
    adapter = SKILL_ROOT / "references" / "skill-rule-analysis-adapter.md"
    instructions = (
        reference.read_text(encoding="utf-8")
        + "\n\n"
        + adapter.read_text(encoding="utf-8")
    )
    has_images = bool(context.get("images") or [])
    if has_images:
        output_title = "CombinedAnalysis"
        output_schema = _combined_schema(schema, image_schema)
        output_instructions = (
            "推荐一次同时分析正文和图片，只输出一个组合 JSON object，然后直接"
            "使用 `submit`。正文规则放在 `rule_analysis`，逐图观察放在 "
            "`image_observations`；如分两次提交，两个字段的节点本身分别就是"
            "对应提交对象，结构仍以上述 schema 为准。\n\n"
            "若 context 中列出了图片，宿主 Agent 必须使用自身视觉能力逐张查看"
            "本地图片；Skill 不执行 OCR 或视觉推理。`context.images` 只列成功"
            "抓取的图片，失败图片不要提交观察。"
        )
    else:
        output_title = "RuleDraft"
        output_schema = schema
        output_instructions = (
            "当前文档没有图片，直接输出一个 `RuleDraft` JSON object，然后使用 "
            "`submit`；不要包在 `rule_analysis` 外层对象里。"
        )
    output_schema_json = _compact_json(output_schema)
    context_json = _compact_json(context)
    prompt = (
        f"{instructions}\n\n"
        "## 深入参考\n\n"
        "完整参考较长：不要默认通读，先用标题或关键词检索命中小节并只读取所需"
        "片段。仅在跨章节链、复杂状态机、资金/权益/结算公式、大量规则或局部片段"
        "仍不足以判断时扩大读取范围："
        f"`{full_reference.as_posix()}`。\n\n"
        f"## 输出格式（{output_title}）\n\n"
        f"{output_instructions}\n\n"
        "若上下文提供 `knowledge_base`，它仅用于理解业务术语、实体、流程和"
        "跨服务语义，不得作为规则证据，不得覆盖需求原文，也不得写入 "
        "`source.doc`。知识库与需求原文不一致时，必须提出待确认问题。\n\n"
        "生成本地候选 JSON 后，先运行 `rules_skill.py validate --workspace "
        "<workspace> --input <candidate.json>`；只有 `valid=true` 再执行 "
        "`submit`。\n\n"
        "```json\n"
        f"{output_schema_json}\n"
        "```\n\n"
        "## 本次输入上下文\n\n"
        "```json\n"
        f"{context_json}\n"
        "```\n"
    )
    confirmed_answers = _confirmed_answers(confirmations)
    if confirmed_answers:
        prompt += (
            "\n## 已确认决策\n\n"
            "以下仅包含确认状态为“已确认”的业务确认记录，与需求原文共同构成规则证据。"
            "需要确认答案才能成立的规则，`source.kind` 必须填写 `confirmed`，"
            "`source.doc` 填写 `确认记录.json`，`source.section` 填写问题编号，"
            "`source.quote` 必须是该确认答案中的逐字片段；"
            "如果规则还依赖需求原文，可在 `source.based_on` 中保留原文出处与逐字引用。"
            "已被确认的问题不得再次原样输出为待确认问题。\n\n"
            "```json\n"
            f"{_compact_json({'answers': confirmed_answers})}\n"
            "```\n"
        )
    if baseline:
        baseline_view = {
            "baseline_sha256": str(
                baseline.get("baseline_sha256") or ""
            ),
            "source_bundle_sha256": str(
                baseline.get("source_bundle_sha256") or ""
            ),
            "rules": [
                _baseline_prompt_rule(item)
                for item in baseline.get("rules") or []
                if isinstance(item, dict)
            ],
            "rule_fingerprints": {
                str(item.get("rule_id") or ""): str(
                    item.get("rule_fingerprint")
                    or _rule_content_fingerprint(item)
                )
                for item in baseline.get("rules") or []
                if isinstance(item, dict) and item.get("rule_id")
            },
            "issues": [
                {
                    "id": str(item.get("id") or ""),
                    "fingerprint": str(item.get("fingerprint") or ""),
                    "kind": str(item.get("kind") or ""),
                    "text": str(item.get("text") or ""),
                    "related_rule_ids": item.get("related_rule_ids") or [],
                }
                for item in baseline.get("issues") or []
                if isinstance(item, dict)
            ],
        }
        prompt += (
            "\n## 既有基线（强制对照）\n\n"
            "本次属于 `full_with_baseline`。不得把基线当成无历史分析："
            "未修改规则必须沿用原 `rule_id`；修改规则也必须保留原 `rule_id` 并填写 "
            "`change_reason`；新规则省略 `rule_id` 并填写 `change_reason`；"
            "删除基线规则必须写入顶层 `removed_rules` 并填写原因。"
            "问题沿用基线指纹；新增问题填写 `change_reason`；修改问题填写 "
            "`supersedes_fingerprint` 与 `change_reason`；消失的基线问题写入 "
            "`resolved_issues`。没有明确证据变化不得新增问题。\n\n"
            "```json\n"
            f"{_compact_json(baseline_view)}\n"
            "```\n"
        )
    return prompt


def _write_rule_analysis_prompt(
    workspace: Path,
    context: dict[str, Any],
    confirmations: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
    baseline: dict[str, Any] | None = None,
) -> None:
    if manifest and str(manifest.get("analysis_mode") or "") == "review":
        _write_baseline_review_prompt(
            workspace,
            context,
            manifest,
            baseline or {},
        )
        return
    schema = _rule_analysis_schema()
    image_schema = _image_schema()
    _write_json(workspace / "schema" / "rule-draft.schema.json", schema)
    _write_json(
        workspace / "schema" / "combined-analysis.schema.json",
        _combined_schema(schema, image_schema),
    )
    _write_text(
        workspace / "prompt" / "rule-analysis.md",
        _prompt_markdown(
            context,
            schema,
            image_schema,
            confirmations,
            baseline,
        ),
    )


def _write_baseline_review_prompt(
    workspace: Path,
    context: dict[str, Any],
    manifest: dict[str, Any],
    baseline: dict[str, Any],
) -> None:
    schema = _baseline_review_schema()
    _write_json(
        workspace / "schema" / "baseline-review.schema.json",
        schema,
    )
    reference = SKILL_ROOT / "references" / "rule-analysis-core.md"
    full_reference = SKILL_ROOT / "references" / "rule-analysis.md"
    adapter = SKILL_ROOT / "references" / "skill-rule-analysis-adapter.md"
    baseline_view = {
        "baseline_sha256": str(baseline.get("baseline_sha256") or ""),
        "source_bundle_sha256": str(
            baseline.get("source_bundle_sha256") or ""
        ),
        "rules": [
            _baseline_prompt_rule(item)
            for item in baseline.get("rules") or []
            if isinstance(item, dict)
        ],
        "rule_fingerprints": {
            str(item.get("rule_id") or ""): str(
                item.get("rule_fingerprint")
                or _rule_content_fingerprint(item)
            )
            for item in baseline.get("rules") or []
            if isinstance(item, dict) and item.get("rule_id")
        },
        "issues": baseline.get("issues") or [],
    }
    prompt = (
        reference.read_text(encoding="utf-8")
        + "\n\n"
        + adapter.read_text(encoding="utf-8")
        + "\n\n## 基线复核模式（Patch Only）\n\n"
        + "当前需求与基线使用相同的 `source_bundle_sha256`。"
        + "不得重新全量抽取规则，只输出 `BaselineReviewPatch`："
        + "未变化规则、未变化问题不要重复输出；"
        + "修改规则保留原 `rule_id`，删除规则填写 `rule_id`，新增规则 `rule_id=null`；"
        + "每项规则变化必须填写 `change_reason`。"
        + "问题修改必须提供原 `fingerprint`，解决必须提供 `fingerprint`，"
        + "新增问题填写完整 issue 对象；每项问题变化必须填写 `change_reason`。"
        + "没有可复现证据变化时保持原基线不变。\n\n"
        + "上下文中的 `knowledge_base` 仅用于理解业务语义，不能作为规则证据，"
        + "不能覆盖需求原文；冲突时只提出有原文依据的复核问题。\n\n"
        + "## 输出 Schema（BaselineReviewPatch）\n\n```json\n"
        + _compact_json(schema)
        + "\n```\n\n"
        + "## 既有基线\n\n```json\n"
        + _compact_json(baseline_view)
        + "\n```\n\n"
        + "## 当前文档上下文\n\n```json\n"
        + _compact_json(context)
        + "\n```\n\n"
        + "完整参考仅在局部判断不足时检索："
        + f"`{full_reference.as_posix()}`。\n"
    )
    _write_text(workspace / "prompt" / "rule-analysis.md", prompt)


def _rule_patch_schema() -> dict[str, Any]:
    analysis_schema = _rule_analysis_schema()
    properties = analysis_schema["properties"]
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "RuleAnalysisPatch",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "schema_version",
            "context_id",
            "rule_updates",
            "rule_removals",
        ],
        "properties": {
            "schema_version": {"type": "integer", "const": 1},
            "context_id": {"type": "string", "minLength": 1},
            "summary": {"type": "string"},
            "rule_updates": {
                "type": "array",
                "maxItems": MAX_RULES,
                "items": properties["rules"]["items"],
            },
            "rule_removals": {
                "type": "array",
                "items": {
                    "type": "string",
                    "pattern": r"^BR-\d{2,}$",
                },
            },
            "questions": properties["questions"],
            "gaps": properties["gaps"],
            "conflicts": properties["conflicts"],
        },
    }


def _write_confirmation_patch_prompt(workspace: Path) -> None:
    core = (
        SKILL_ROOT / "references" / "rule-analysis-core.md"
    ).read_text(encoding="utf-8")
    patch_reference = (
        SKILL_ROOT / "references" / "rule-confirmation-patch.md"
    ).read_text(encoding="utf-8")
    adapter = (
        SKILL_ROOT / "references" / "skill-rule-analysis-adapter.md"
    ).read_text(encoding="utf-8")
    full_reference = (
        SKILL_ROOT / "references" / "rule-analysis.md"
    ).as_posix()
    schema = _rule_patch_schema()
    _write_json(
        workspace / "schema" / "rule-analysis-patch.schema.json",
        schema,
    )
    compact_schema = json.dumps(
        schema,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    base_path = workspace / "confirmation-base.json"
    context_path = workspace / "confirmation-context.json"
    confirmations_path = workspace / "确认记录.json"
    questions_path = workspace / "待确认问题清单.json"
    full_prompt_path = workspace / "prompt" / "rule-analysis.full.md"
    prompt = (
        f"{core}\n\n"
        f"{patch_reference}\n\n"
        f"{adapter}\n\n"
        "## 本次确认任务\n\n"
        f"- 当前有效规则基线：`{base_path.as_posix()}`\n"
        f"- 确认用上下文（已含图片转写、不再要求看原图）：`{context_path.as_posix()}`\n"
        f"- 需求问题清单：`{questions_path.as_posix()}`\n"
        f"- 确认结果：`{confirmations_path.as_posix()}`\n"
        f"- 输出 schema：`{(workspace / 'schema' / 'rule-analysis-patch.schema.json').as_posix()}`\n"
        f"- 完整分析兜底 Prompt：`{full_prompt_path.as_posix()}`\n"
        f"- 完整规则参考：`{full_reference}`\n\n"
        "只输出一个符合 `RuleAnalysisPatch` 的 JSON object，不要输出 Markdown 围栏或解释文字。"
        "未修改规则会自动从基线复用，不要复制进 `rule_updates`。"
        "图片派生规则（基线中带 `image_id`）由图片评审维护，不要在补丁中修改或删除；"
        "如确认结果确实必须改变图片派生规则，改用完整分析兜底 Prompt 并提交完整规则分析。"
        "只使用 `确认记录.json` 中 `confirmation_status=\"confirmed\"` 的条目；"
        "`未确认`、`暂缓`、`需修改需求` 都不是确认结论。"
        "上下文中的知识库仅用于理解业务语义，不得作为规则或确认结论的证据；"
        "确认结果必须通过 `source.kind=confirmed` 进入规则；"
        "已确认的问题不要继续留在 `questions` 中。\n\n"
        "生成本地补丁后，先运行 `rules_skill.py validate --workspace "
        "<workspace> --input <patch.json> --kind rule_patch`；通过后再 `submit`。\n\n"
        "## 补丁 Schema\n\n"
        "```json\n"
        f"{compact_schema}\n"
        "```\n"
    )
    _write_text(workspace / "prompt" / "rule-analysis.md", prompt)


def cmd_collect(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.force:
        message = _committed_baseline_write_error(manifest, "collect --force")
        if message:
            print(message, file=sys.stderr)
            return 2

    workspace = Path(args.workspace).expanduser().resolve()
    collected = (
        ((manifest.get("stages") or {}).get("collect") or {}).get("status")
        == "complete"
    )
    cache_ready = (
        collected
        and (workspace / "source" / "metadata.json").is_file()
        and (workspace / "source" / "document.md").is_file()
        and (workspace / "context.json").is_file()
    )
    if cache_ready and not args.force:
        next_stage = _next_action_stage(manifest)
        cached_payload = {
            "collected": True,
            "cached": True,
            "analysis_id": manifest.get("analysis_id"),
            "context_id": manifest.get("context_id"),
            "next_stage": next_stage,
        }
        if next_stage == "collect" and _needs_requirement_revision(
            manifest.get("review_recommendation")
        ):
            cached_payload["next_action"] = _requirement_revision_action()
        _print(cached_payload)
        return 0
    _invalidate_downstream(
        workspace,
        manifest,
        stages=("images", "rule_analysis", "consistency", "image_review", "validate", "finalize"),
    )
    preflight = getattr(args, "preflight", None)
    preflight_images: list[dict[str, Any]] = []
    if isinstance(preflight, dict):
        text = str(preflight.get("text") or "")
        final_url = str(preflight.get("final_url") or "")
        content_type = str(preflight.get("content_type") or "")
        preflight_images = [
            item
            for item in preflight.get("images") or []
            if isinstance(item, dict)
        ]
    else:
        try:
            text, final_url, content_type = _read_source(
                str(manifest.get("input") or "")
            )
        except (OSError, ValueError) as exc:
            _set_stage(manifest, "collect", "failed")
            _save_manifest(manifest_path, manifest)
            print(str(exc), file=sys.stderr)
            return 2

    knowledge_base_entries: list[dict[str, Any]]
    if isinstance(preflight, dict) and isinstance(
        preflight.get("knowledge_base_entries"), list
    ):
        knowledge_base_entries = [
            item
            for item in preflight.get("knowledge_base_entries") or []
            if isinstance(item, dict)
        ]
    else:
        knowledge_base_values = [
            str(value or "").strip()
            for value in (
                getattr(args, "knowledge_base", None)
                or manifest.get("knowledge_base_inputs")
                or []
            )
            if str(value or "").strip()
        ]
        try:
            knowledge_base_entries = _read_knowledge_base_entries(
                knowledge_base_values
            )
        except (OSError, ValueError) as exc:
            _set_stage(manifest, "collect", "failed")
            _save_manifest(manifest_path, manifest)
            print(str(exc), file=sys.stderr)
            return 2

    is_html = content_type == "text/html" or bool(
        re.search(r"<html\b|<body\b", text[:1000], flags=re.IGNORECASE)
    )
    image_refs: list[dict[str, str]] = []
    if isinstance(preflight, dict) and preflight.get("normalized_text") is not None:
        normalized_text = str(preflight.get("normalized_text") or "")
    elif is_html:
        normalized_text, html_images = _html_document(text)
        image_refs.extend(html_images)
    else:
        normalized_text = text
    for alt, src in MARKDOWN_IMAGE_RE.findall(normalized_text):
        candidate = {"src": src, "alt": alt}
        if candidate not in image_refs:
            image_refs.append(candidate)

    content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    canonical_content_hash = _canonical_content_hash(normalized_text)
    sections = _split_sections(normalized_text, final_url)
    if not sections:
        print("document contains no non-empty sections", file=sys.stderr)
        return 2

    image_entries: list[dict[str, Any]] = []
    allow_file_images = urllib.parse.urlparse(final_url).scheme == "file"
    for index, item in enumerate(image_refs, start=1):
        source_url = urllib.parse.urljoin(final_url, item["src"])
        image_id = f"IMG-{index:03d}"
        suffix = Path(urllib.parse.urlparse(source_url).path).suffix or ".bin"
        relative_path = Path("source") / "images" / f"{image_id}{suffix}"
        entry: dict[str, Any] = {
            "image_id": image_id,
            "source_url": source_url,
            "alt_text": item.get("alt") or "",
            "local_path": relative_path.as_posix(),
            "status": "pending",
            "mime": "",
            "sha256": "",
            "error": "",
        }
        cached = (
            preflight_images[index - 1]
            if index - 1 < len(preflight_images)
            else None
        )
        if cached:
            entry["source_url"] = str(
                cached.get("source_url") or source_url
            )
            entry["alt_text"] = str(
                cached.get("alt_text") or entry["alt_text"]
            )
            if (
                cached.get("status") == "fetched"
                and isinstance(cached.get("_payload"), bytes)
            ):
                try:
                    image_bytes = cached["_payload"]
                    destination = workspace / relative_path
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(image_bytes)
                    entry.update(
                        {
                            "status": "fetched",
                            "mime": str(cached.get("_mime") or ""),
                            "sha256": hashlib.sha256(image_bytes).hexdigest(),
                        }
                    )
                except OSError as exc:
                    entry.update(
                        {"status": "failed", "error": str(exc)}
                    )
            else:
                entry.update(
                    {
                        "status": "failed",
                        "error": str(
                            cached.get("error") or "preflight image failed"
                        ),
                    }
                )
        else:
            try:
                image_bytes, image_mime = _download_image(
                    source_url,
                    allow_file=allow_file_images,
                )
                destination = workspace / relative_path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(image_bytes)
                entry.update(
                    {
                        "status": "fetched",
                        "mime": image_mime,
                        "sha256": hashlib.sha256(image_bytes).hexdigest(),
                    }
                )
            except (OSError, ValueError) as exc:
                entry.update({"status": "failed", "error": str(exc)})
        image_entries.append(entry)

    contract_sha256 = _skill_contract_hash()
    source_bundle_sha256 = _image_entries_bundle_hash(
        canonical_content_hash,
        contract_sha256,
        image_entries,
        knowledge_base_entries=knowledge_base_entries,
    )
    context_id_source = f"{final_url}\0{content_hash}"
    if image_entries or knowledge_base_entries:
        context_id_source += f"\0{source_bundle_sha256}"
    context_id = hashlib.sha256(
        context_id_source.encode()
    ).hexdigest()[:24]
    structure_warnings = _document_structure_warnings(final_url, sections)
    context = {
        "context_id": context_id,
        "documents": [
            {
                "doc": final_url,
                "version": content_hash,
                "sections": sections,
            }
        ],
        "contract_model": {"operations": [], "gaps": []},
        "warnings": structure_warnings,
        "images": [
            {
                "image_id": item["image_id"],
                "local_path": item["local_path"],
                "alt_text": item["alt_text"],
                "status": item["status"],
            }
            for item in image_entries
            if item["status"] == "fetched"
        ],
        "knowledge_base": {
            "usage": (
                "仅用于理解业务术语、实体、流程和跨服务语义；"
                "不得作为规则证据，不得覆盖需求原文或制造业务规则。"
            ),
            "documents": [
                {
                    "kb_id": item["kb_id"],
                    "doc": item["source"],
                    "version": item["content_sha256"],
                    "title": item["title"],
                    "text": item["text"],
                }
                for item in knowledge_base_entries
            ],
        },
        "notes": [
            "本 Skill 只生成需求业务规则\uff1b不解析或验证接口契约。"
        ],
    }
    schema = _rule_analysis_schema()
    image_schema = _image_schema()
    metadata = {
        "input": manifest.get("input"),
        "final_url": final_url,
        "fetched_at": _now(),
        "content_type": content_type,
        "sha256": content_hash,
        "canonical_sha256": canonical_content_hash,
        "section_count": len(sections),
        "knowledge_base_document_count": len(knowledge_base_entries),
    }

    raw_name = "raw.html" if is_html else "raw.md"
    _write_text(workspace / "source" / raw_name, text)
    _write_text(workspace / "source" / "document.md", normalized_text)
    _write_json(workspace / "source" / "metadata.json", metadata)
    knowledge_base_metadata: list[dict[str, Any]] = []
    for item in knowledge_base_entries:
        relative_path = (
            Path("source")
            / "knowledge-base"
            / f"{item['kb_id']}.md"
        )
        _write_text(workspace / relative_path, item["text"])
        knowledge_base_metadata.append(
            {
                "kb_id": item["kb_id"],
                "source": item["source"],
                "source_key": item["source_key"],
                "title": item["title"],
                "content_sha256": item["content_sha256"],
                "local_path": relative_path.as_posix(),
            }
        )
    if knowledge_base_metadata:
        _write_json(
            workspace / "source" / "knowledge-base" / "metadata.json",
            {
                "schema_version": 1,
                "documents": knowledge_base_metadata,
            },
        )
    _write_json(workspace / "context.json", context)
    _write_json(
        workspace / "images.json",
        {
            "schema_version": 1,
            "context_id": context_id,
            "images": image_entries,
        },
    )
    _write_json(workspace / "schema" / "rule-draft.schema.json", schema)
    _write_json(
        workspace / "schema" / "image-observations.schema.json",
        image_schema,
    )
    _write_json(
        workspace / "schema" / "combined-analysis.schema.json",
        _combined_schema(schema, image_schema),
    )
    baseline = (
        _load_baseline_snapshot(manifest)
        if str(manifest.get("analysis_mode") or "initial")
        in BASELINE_ANALYSIS_MODES
        else {}
    )
    _write_rule_analysis_prompt(
        workspace,
        context,
        manifest=manifest,
        baseline=baseline,
    )
    manifest["context_id"] = context_id
    manifest["content_sha256"] = canonical_content_hash
    manifest["raw_content_sha256"] = content_hash
    manifest["contract_sha256"] = contract_sha256
    manifest["source_bundle_sha256"] = source_bundle_sha256
    collect_artifacts = [
        "source/document.md",
        "source/metadata.json",
        f"source/{raw_name}",
        "context.json",
        "images.json",
        "prompt/rule-analysis.md",
        "schema/rule-draft.schema.json",
        "schema/image-observations.schema.json",
        "schema/combined-analysis.schema.json",
    ]
    if knowledge_base_metadata:
        collect_artifacts.extend(
            [
                "source/knowledge-base/metadata.json",
                "source/knowledge-base/*.md",
            ]
        )
    _record_stage_artifacts(
        manifest,
        "collect",
        workspace,
        tuple(collect_artifacts),
    )
    _set_stage(manifest, "collect", "complete")
    if any(item["status"] == "failed" for item in image_entries):
        _set_stage(manifest, "images", "failed")
    elif not image_entries:
        _record_stage_artifacts(
            manifest,
            "images",
            workspace,
            ("images.json",),
        )
        _set_stage(manifest, "images", "complete")
        _set_stage(manifest, "image_review", "complete")
    _save_manifest(manifest_path, manifest)
    _print(
        {
            "collected": True,
            "analysis_id": manifest.get("analysis_id"),
            "context_id": context_id,
            "sections": len(sections),
            "knowledge_base_documents": len(knowledge_base_entries),
            "next_stage": _next_stage(manifest),
        }
    )
    return 0


def _split_text_to_limit(text: str, limit: int) -> list[str]:
    if limit <= 0:
        return [text]
    pieces: list[str] = []
    remaining = text
    separators = (
        "\n\n",
        "\n",
        "\u3002",
        "\uff1b",
        "\uff01",
        "\uff1f",
        " ",
    )
    while len(remaining) > limit:
        window = remaining[:limit]
        cut = 0
        for separator in separators:
            position = window.rfind(separator)
            if position >= 0:
                candidate = position + len(separator)
                if candidate >= limit // 2:
                    cut = max(cut, candidate)
        if cut <= 0:
            cut = limit
        pieces.append(remaining[:cut])
        remaining = remaining[cut:]
    if remaining:
        pieces.append(remaining)
    return pieces or [""]


def cmd_plan_rule_analysis_chunks(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if str(manifest.get("analysis_mode") or "initial") in BASELINE_ANALYSIS_MODES:
        print(
            "baseline-aware analyses must submit one RuleDraft; "
            "chunked analysis is disabled to preserve stable rule IDs",
            file=sys.stderr,
        )
        return 2
    message = _committed_baseline_write_error(
        manifest,
        "plan-rule-chunks",
    )
    if message:
        print(message, file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    try:
        context = _load_json(workspace / "context.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    max_chars = max(50, int(args.max_chars))
    plan_path = workspace / "rule-analysis.chunks.json"
    if plan_path.is_file() and not args.force:
        existing_plan = _load_json(plan_path)
        if existing_plan.get("max_chars") == max_chars:
            _print(
                {
                    "planned": True,
                    "cached": True,
                    "chunks": len(existing_plan.get("chunks") or []),
                    "sections": existing_plan.get("total_sections"),
                }
            )
            return 0
    _remove_files(workspace, ("rule-analysis.chunks.json",))
    _invalidate_rule_results(
        workspace,
        manifest,
        stages=("rule_analysis", "consistency", "image_review", "validate", "finalize"),
        remove_rule_analysis_evidence=True,
    )
    units: list[dict[str, Any]] = []
    documents = context.get("documents") or []
    for document_index, document in enumerate(documents):
        for section in document.get("sections") or []:
            path = str(section.get("path") or "")
            available = max(1, max_chars - len(path) - 1)
            for part_index, text in enumerate(
                _split_text_to_limit(str(section.get("text") or ""), available),
                start=1,
            ):
                units.append(
                    {
                        "document_index": document_index,
                        "section": {
                            **section,
                            "text": text,
                            "part": part_index,
                        },
                    }
                )

    chunk_groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_chars = 0
    for unit in units:
        section = unit["section"]
        size = len(str(section.get("path") or "")) + len(
            str(section.get("text") or "")
        )
        if current and current_chars + size > max_chars:
            chunk_groups.append(current)
            current = []
            current_chars = 0
        current.append(unit)
        current_chars += size
    if current:
        chunk_groups.append(current)

    chunks: list[dict[str, Any]] = []
    for index, group in enumerate(chunk_groups):
        chunk_id = f"CHUNK-{index + 1:02d}"
        characters = sum(
            len(str(unit["section"].get("path") or ""))
            + len(str(unit["section"].get("text") or ""))
            for unit in group
        )
        chunks.append(
            {
                "chunk_id": chunk_id,
                "section_paths": [
                    str(unit["section"].get("path") or "") for unit in group
                ],
                "characters": characters,
                "oversized": characters > max_chars,
            }
        )

    for chunk, group in zip(chunks, chunk_groups):
        chunk_documents: list[dict[str, Any]] = []
        for document_index, document in enumerate(documents):
            selected = [
                unit["section"]
                for unit in group
                if unit["document_index"] == document_index
            ]
            if selected:
                chunk_documents.append(
                    {
                        "doc": document.get("doc"),
                        "version": document.get("version"),
                        "sections": selected,
                    }
                )
        chunk_context = {
            "chunk_id": chunk["chunk_id"],
            "context_id": context.get("context_id"),
            "documents": chunk_documents,
            "knowledge_base": context.get("knowledge_base") or {
                "documents": [],
            },
            "contract_model": context.get("contract_model") or {
                "operations": [],
                "gaps": [],
            },
            "images": context.get("images") or [],
            "warnings": context.get("warnings") or [],
        }
        reference = (
            SKILL_ROOT / "references" / "rule-analysis-core.md"
        ).read_text(encoding="utf-8")
        adapter = (
            SKILL_ROOT / "references" / "skill-rule-analysis-adapter.md"
        ).read_text(encoding="utf-8")
        full_reference = (
            SKILL_ROOT / "references" / "rule-analysis.md"
        ).as_posix()
        compact_schema = _compact_json(_rule_analysis_schema())
        _write_text(
            workspace / "prompt" / "chunks" / f"{chunk['chunk_id']}.md",
            reference
            + "\n\n"
            + adapter
            + "\n\n## 深入参考\n\n"
            + "完整参考较长，优先用标题或关键词定位相关小节；"
            + "遇到复杂状态机、公式或跨章节约束且局部片段不足时再扩大读取："
            + f"`{full_reference}`。\n\n"
            + "生成本地候选 JSON 后，先运行 `rules_skill.py validate --workspace "
            + "<workspace> --input <candidate.json>`，通过后再 `submit`。\n\n"
            + "`knowledge_base` 只用于理解业务术语、实体和跨服务语义，"
            + "不得作为规则证据或覆盖需求原文，也不得写入 `source.doc`。\n\n"
            + "## RuleDraft Schema\n\n```json\n"
            + compact_schema
            + "\n```\n\n"
            + "## 分块输入\n\n```json\n"
            + _compact_json(chunk_context)
            + "\n```\n\n"
            + '输出 rule-analysis JSON 时\uff0c顶层必须包含 "chunk_id": '
            + f"\"{chunk['chunk_id']}\"。\n",
        )

    plan = {
        "schema_version": 1,
        "context_id": context.get("context_id"),
        "max_chars": max_chars,
        "total_sections": sum(
            len(document.get("sections") or []) for document in documents
        ),
        "chunks": chunks,
    }
    _write_json(workspace / "rule-analysis.chunks.json", plan)
    _record_stage_artifacts(
        manifest,
        "rule_analysis",
        workspace,
        ("rule-analysis.chunks.json", "prompt/chunks/*.md"),
    )
    manifest["chunks"] = {
        "planned": len(chunks),
        "merged": 0,
        "max_chars": max_chars,
    }
    _save_manifest(manifest_path, manifest)
    _print(
        {
            "planned": True,
            "chunks": len(chunks),
            "sections": sum(
                len(document.get("sections") or []) for document in documents
            ),
        }
    )
    return 0


def _merge_chunk_drafts(
    drafts: list[dict[str, Any]],
    context: dict[str, Any],
    planned_chunk_ids: set[str],
) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    rules: list[dict[str, Any]] = []
    seen_rules: dict[tuple[str, str], str] = {}
    questions: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    submitted_chunk_ids: set[str] = set()

    for index, draft in enumerate(drafts):
        chunk_id = str(draft.get("chunk_id") or "")
        if not chunk_id:
            errors.append(f"chunk[{index}] is missing chunk_id")
        elif chunk_id not in planned_chunk_ids:
            errors.append(f"chunk[{index}] has unknown chunk_id: {chunk_id}")
        elif chunk_id in submitted_chunk_ids:
            errors.append(f"chunk[{index}] duplicates chunk_id: {chunk_id}")
        else:
            submitted_chunk_ids.add(chunk_id)
        if draft.get("context_id") != context.get("context_id"):
            errors.append("chunk context_id does not match collected context")
            continue
        local_map: dict[str, str] = {}
        for raw in draft.get("rules") or []:
            if not isinstance(raw, dict):
                errors.append("chunk rule must be an object")
                continue
            source = raw.get("source") or {}
            key = (
                str(source.get("doc") or ""),
                _normalize_text(raw.get("text")),
            )
            if key in seen_rules:
                if raw.get("rule_id"):
                    local_map[str(raw["rule_id"])] = seen_rules[key]
                continue
            new_id = f"BR-{len(rules) + 1:02d}"
            cloned = json.loads(json.dumps(raw, ensure_ascii=False))
            cloned["rule_id"] = new_id
            rules.append(cloned)
            seen_rules[key] = new_id
            if raw.get("rule_id"):
                local_map[str(raw["rule_id"])] = new_id

        raw_questions = draft.get("questions") or []
        if not isinstance(raw_questions, list):
            errors.append(f"chunk[{index}].questions must be an array")
            raw_questions = []
        for question_index, item in enumerate(raw_questions):
            if not isinstance(item, dict):
                errors.append(
                    f"chunk[{index}].questions[{question_index}] must be an object"
                )
                continue
            cloned = json.loads(json.dumps(item, ensure_ascii=False))
            raw_related = item.get("related_rule_ids") or []
            if not isinstance(raw_related, list):
                errors.append(
                    f"chunk[{index}].questions[{question_index}].related_rule_ids "
                    "must be an array"
                )
                raw_related = []
            mapped_related: list[str] = []
            for value in raw_related:
                local_id = str(value)
                if local_id not in local_map:
                    errors.append(
                        f"chunk[{index}].questions[{question_index}] references "
                        f"unknown local rule id: {local_id}"
                    )
                    continue
                mapped_related.append(local_map[local_id])
            cloned["related_rule_ids"] = mapped_related
            questions.append(cloned)

        raw_gaps = draft.get("gaps") or []
        if not isinstance(raw_gaps, list):
            errors.append(f"chunk[{index}].gaps must be an array")
            raw_gaps = []
        for gap_index, item in enumerate(raw_gaps):
            if not isinstance(item, dict):
                errors.append(
                    f"chunk[{index}].gaps[{gap_index}] must be an object"
                )
                continue
            cloned = json.loads(json.dumps(item, ensure_ascii=False))
            raw_affected = item.get("affected_rule_ids") or []
            if not isinstance(raw_affected, list):
                errors.append(
                    f"chunk[{index}].gaps[{gap_index}].affected_rule_ids "
                    "must be an array"
                )
                raw_affected = []
            mapped_affected: list[str] = []
            for value in raw_affected:
                local_id = str(value)
                if local_id not in local_map:
                    errors.append(
                        f"chunk[{index}].gaps[{gap_index}] references unknown "
                        f"local rule id: {local_id}"
                    )
                    continue
                mapped_affected.append(local_map[local_id])
            cloned["affected_rule_ids"] = mapped_affected
            gaps.append(cloned)

        raw_conflicts = draft.get("conflicts") or []
        if not isinstance(raw_conflicts, list):
            errors.append(f"chunk[{index}].conflicts must be an array")
            raw_conflicts = []
        for conflict_index, item in enumerate(raw_conflicts):
            if not isinstance(item, dict):
                errors.append(
                    f"chunk[{index}].conflicts[{conflict_index}] must be an object"
                )
                continue
            cloned = json.loads(json.dumps(item, ensure_ascii=False))
            raw_ids = item.get("rule_ids") or []
            if not isinstance(raw_ids, list):
                errors.append(
                    f"chunk[{index}].conflicts[{conflict_index}].rule_ids "
                    "must be an array"
                )
                raw_ids = []
            mapped_ids: list[str] = []
            for value in raw_ids:
                local_id = str(value)
                if local_id not in local_map:
                    errors.append(
                        f"chunk[{index}].conflicts[{conflict_index}] references "
                        f"unknown local rule id: {local_id}"
                    )
                    continue
                mapped_ids.append(local_map[local_id])
            cloned["rule_ids"] = mapped_ids
            conflicts.append(cloned)
    missing_chunk_ids = sorted(planned_chunk_ids - submitted_chunk_ids)
    if missing_chunk_ids:
        errors.append(
            "missing planned chunk results: " + ", ".join(missing_chunk_ids)
        )
    merged = {
        "schema_version": 1,
        "context_id": str(context.get("context_id") or ""),
        "summary": "\uff1b".join(
            str(draft.get("summary") or "").strip()
            for draft in drafts
            if str(draft.get("summary") or "").strip()
        )[:8000],
        "rules": rules,
        "questions": questions,
        "gaps": gaps,
        "conflicts": conflicts,
    }
    return merged, errors


def cmd_merge_rule_analysis_chunks(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    message = _committed_baseline_write_error(
        manifest,
        "merge-rule-chunks",
    )
    if message:
        print(message, file=sys.stderr)
        return 2
    if str(manifest.get("analysis_mode") or "initial") in BASELINE_ANALYSIS_MODES:
        print(
            "baseline-aware analyses do not accept chunked submissions",
            file=sys.stderr,
        )
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    try:
        context = _load_json(workspace / "context.json")
        chunk_plan = _load_json(workspace / "rule-analysis.chunks.json")
        drafts = [_load_json(Path(path).expanduser()) for path in args.input]
        confirmations = _load_confirmations(workspace)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    planned_chunk_ids = {
        str(chunk.get("chunk_id") or "")
        for chunk in chunk_plan.get("chunks") or []
        if chunk.get("chunk_id")
    }
    merged, errors = _merge_chunk_drafts(
        drafts,
        context,
        planned_chunk_ids,
    )
    normalized, evidence, normalize_errors, warnings = _normalize_rule_analysis(
        merged,
        context,
        confirmations,
    )
    errors.extend(normalize_errors)
    if errors:
        _invalidate_rule_results(
            workspace,
            manifest,
            stages=("consistency", "validate", "finalize"),
            remove_rule_analysis_evidence=True,
        )
        _set_stage(manifest, "rule_analysis", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"merged": False, "errors": errors})
        return 2
    _write_json(workspace / "rule-analysis.input.json", merged)
    _write_json(workspace / "rule-analysis.json", normalized)
    _write_json(workspace / "evidence.json", evidence)
    _write_json(
        workspace / "diagnostics.json",
        {
            "valid": True,
            "errors": [],
            "warnings": warnings,
            "stage": "rule_analysis-chunks",
        },
    )
    _record_stage_artifacts(
        manifest,
        "rule_analysis",
        workspace,
        (
            "rule-analysis.chunks.json",
            "rule-analysis.input.json",
            "rule-analysis.json",
            "evidence.json",
            "diagnostics.json",
            "prompt/chunks/*.md",
        ),
    )
    manifest["chunks"] = {
        **(manifest.get("chunks") or {}),
        "merged": len(drafts),
    }
    _invalidate_rule_results(
        workspace,
        manifest,
        stages=("consistency", "validate", "finalize"),
    )
    _set_stage(manifest, "rule_analysis", "complete")
    consistency_input_prepared, consistency_prepare_errors = (
        _maybe_prepare_consistency_input(workspace, manifest, context)
    )
    _save_manifest(manifest_path, manifest)
    _print(
        {
            "merged": True,
            "chunks": len(drafts),
            "rules": len(normalized.get("rules") or []),
            "consistency_input_prepared": consistency_input_prepared,
            "consistency_prepare_errors": consistency_prepare_errors,
        }
    )
    return 0


def _find_section(
    context: dict[str, Any],
    doc: str,
    section_ref: str,
    *,
    quote: str | None = None,
) -> dict[str, Any] | None:
    matches: list[dict[str, Any]] = []
    for document in context.get("documents") or []:
        if str(document.get("doc")) != doc:
            continue
        for section in document.get("sections") or []:
            if section_ref in {
                str(section.get("path") or ""),
                str(section.get("number") or ""),
            }:
                matches.append(section)
    if not matches:
        return None
    normalized_quote = _normalize_text(quote)
    if normalized_quote:
        for section in matches:
            if normalized_quote in _normalize_text(section.get("text")):
                return section
    return matches[0]


def _resolve_context_doc(
    context: dict[str, Any],
    requested_doc: Any,
    *,
    error_prefix: str,
) -> tuple[str, str]:
    explicit = str(requested_doc or "").strip()
    if explicit:
        return explicit, ""
    documents: list[str] = []
    for document in context.get("documents") or []:
        if not isinstance(document, dict):
            continue
        doc = str(document.get("doc") or "").strip()
        if doc and doc not in documents:
            documents.append(doc)
    if len(documents) == 1:
        return documents[0], ""
    if not documents:
        return "", (
            f"{error_prefix}.doc is required because context has no documents"
        )
    return "", (
        f"{error_prefix}.doc is required when context has multiple documents"
    )


def _sha_json(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _rule_key(doc: str, section: str, text: str) -> str:
    return "RK-" + _sha_json(
        {
            "doc": doc,
            "section": section,
            "text": _normalize_text(text),
        }
    )[:12]


def _text_tokens(text: Any) -> list[str]:
    value = str(text or "")
    chinese_numbers: list[str] = []
    for match in CHINESE_NUMBER_RE.finditer(value):
        token = match.group(0)
        prefix = match.group("prefix") or ""
        body = match.group("body") or ""
        unit = match.group("unit") or ""
        if prefix == "每":
            continue
        before_text = value[: match.start()]
        has_cue = bool(CHINESE_NUMERIC_CUE_RE.search(before_text))
        if prefix == "百分之":
            chinese_numbers.append(token)
            continue
        if prefix == "第":
            if unit or (
                len(body) > 1
                and any(char in body for char in "十百千万亿")
            ):
                chinese_numbers.append(token)
            continue
        ambiguous_word = not unit and body in {"万一", "千万"}
        if has_cue or unit or (
            len(body) > 1 and not ambiguous_word
        ):
            chinese_numbers.append(token)
    return [
        *BACKTICK_RE.findall(value),
        *NUMBER_RE.findall(value),
        *chinese_numbers,
        *ERROR_CODE_RE.findall(value),
    ]


def _token_occurs_in_text(token: str, text: str) -> bool:
    if not token or token not in text:
        return False
    numeric_spans = list(NUMERIC_RUN_RE.finditer(token))
    if not numeric_spans:
        return True
    search_from = 0
    while True:
        position = text.find(token, search_from)
        if position < 0:
            return False
        valid = True
        for span in numeric_spans:
            start = position + span.start()
            end = position + span.end()
            before = text[start - 1] if start > 0 else ""
            after = text[end] if end < len(text) else ""
            blocked = (
                before in NUMERIC_ADJACENT_CHARS
                or after in NUMERIC_ADJACENT_CHARS
            )
            if (
                not blocked
                and before in NUMERIC_SEPARATOR_CHARS
                and start >= 2
                and text[start - 2] in NUMERIC_ADJACENT_CHARS
            ):
                blocked = True
            if (
                not blocked
                and after in NUMERIC_SEPARATOR_CHARS
                and end + 1 < len(text)
                and text[end + 1] in NUMERIC_ADJACENT_CHARS
            ):
                blocked = True
            if blocked:
                valid = False
                break
        if valid:
            return True
        search_from = position + 1


def _relation_dynamic_kind(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    keys = set(value)
    if keys == {"$response"}:
        return "response"
    if keys == {"$request"}:
        return "request"
    if keys == {"$step"}:
        return "step"
    if keys == {"$op", "args"}:
        return "op"
    if keys & RELATION_KEYS:
        return "invalid"
    return None


def _iter_relation_nodes(
    value: Any,
    *,
    location: str = "value",
) -> list[tuple[dict[str, Any], str]]:
    nodes: list[tuple[dict[str, Any], str]] = []
    stack: list[tuple[Any, str, int]] = [(value, location, 0)]
    while stack:
        node, where, depth = stack.pop()
        if depth > 16 or len(nodes) > 128:
            raise ValueError("relation expression is too complex")
        kind = _relation_dynamic_kind(node)
        if kind is not None:
            nodes.append((node, where))
            if kind == "op" and isinstance(node.get("args"), list):
                for index, item in reversed(list(enumerate(node["args"]))):
                    stack.append((item, f"{where}.args[{index}]", depth + 1))
            continue
        if isinstance(node, dict):
            for key, item in reversed(list(node.items())):
                stack.append((item, f"{where}.{key}", depth + 1))
        elif isinstance(node, list):
            for index, item in enumerate(reversed(node)):
                stack.append((item, f"{where}[{index}]", depth + 1))
    return nodes


def _valid_path(value: str) -> bool:
    if not value or len(value) > 256:
        return False
    parts = value.split(".")
    return len(parts) <= 8 and all(
        re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part) for part in parts
    )


def _relation_literal_tokens(value: Any) -> list[str]:
    kind = _relation_dynamic_kind(value)
    if kind in {"response", "request", "step"}:
        return []
    if kind == "op":
        result: list[str] = []
        for item in value.get("args") or []:
            result.extend(_relation_literal_tokens(item))
        return result
    if kind == "invalid":
        return []
    if isinstance(value, dict):
        result: list[str] = []
        for item in value.values():
            result.extend(_relation_literal_tokens(item))
        return result
    if isinstance(value, list):
        result: list[str] = []
        for item in value:
            result.extend(_relation_literal_tokens(item))
        return result
    if value is None or isinstance(value, bool):
        return []
    return [str(value)]


def _validate_relation(
    relation: dict[str, Any],
    *,
    quote: str,
    where: str,
) -> list[str]:
    errors: list[str] = []
    kind = str(relation.get("assertion_kind") or "body_field")
    target = str(relation.get("target") or "")
    op = str(relation.get("op") or "")
    if kind not in RELATION_KINDS:
        errors.append(f"{where}.assertion_kind must be body_field or db_row")
        return errors
    if op not in (BODY_OPS if kind == "body_field" else DB_OPS):
        errors.append(f"{where}.op is invalid for {kind}")
    if kind == "body_field":
        if not _valid_path(target) or "." in target:
            errors.append(f"{where}.target must be a top-level response field")
        if relation.get("where"):
            errors.append(f"{where}.where is not allowed for body_field")
        if relation.get("wait_ms"):
            errors.append(f"{where}.wait_ms is not allowed for body_field")
    elif not re.fullmatch(
        r"[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*",
        target,
    ):
        errors.append(f"{where}.target must be table.column for db_row")
    evidence = _normalize_text(relation.get("evidence"))
    if not evidence or evidence not in quote:
        errors.append(f"{where}.evidence must occur inside source.quote")
    try:
        nodes = _iter_relation_nodes(relation.get("expect"), location=f"{where}.expect")
        nodes += _iter_relation_nodes(relation.get("where"), location=f"{where}.where")
    except ValueError as exc:
        errors.append(f"{where}: {exc}")
        return errors
    if not any(_relation_dynamic_kind(node) in {"response", "request", "step"} for node, _ in nodes):
        errors.append(f"{where} must reference $response, $request, or $step")
    for node, location in nodes:
        node_kind = _relation_dynamic_kind(node)
        if node_kind in {"response", "request"}:
            path = node.get(f"${node_kind}")
            if not isinstance(path, str) or not _valid_path(path):
                errors.append(f"{location}.${node_kind} is not a valid field path")
        elif node_kind == "step":
            ref = node.get("$step")
            if not isinstance(ref, str) or "." not in ref:
                errors.append(f"{location}.$step must be <alias>.<field>")
        elif node_kind == "op":
            expression = node.get("$op")
            args = node.get("args")
            if expression not in OP_ARITY or not isinstance(args, list):
                errors.append(f"{location} has an invalid $op expression")
                continue
            low, high = OP_ARITY[expression]
            if not low <= len(args) <= high:
                errors.append(f"{location}.{expression} has an invalid argument count")
        elif node_kind == "invalid":
            errors.append(f"{location} has an invalid relation expression shape")
    return errors


def _confirmation_index(
    confirmations: dict[str, Any] | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_fingerprint: dict[str, dict[str, Any]] = {}
    by_question_id: dict[str, dict[str, Any]] = {}
    for item in _confirmed_answers(confirmations):
        answer = _normalize_text(item.get("answer"))
        normalized = {**item, "answer": answer}
        fingerprint = str(item.get("fingerprint") or "")
        question_id = str(
            item.get("question_id") or item.get("id") or ""
        )
        if fingerprint:
            by_fingerprint[fingerprint] = normalized
        if question_id:
            by_question_id[question_id] = normalized
    return by_fingerprint, by_question_id


def _normalize_rules(
    raw_rules: list[Any],
    context: dict[str, Any],
    confirmations: dict[str, Any] | None = None,
    *,
    enforce_sequential_ids: bool = True,
    baseline_rule_ids: set[str] | None = None,
    baseline_rule_fingerprints: dict[str, str] | None = None,
    id_state: dict[str, int] | None = None,
    reassign_unlisted_rule_ids: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str]]:
    rules: list[dict[str, Any]] = []
    evidence_rules: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    seen_rule_signatures: dict[tuple[str, str], str] = {}
    rule_id_by_key: dict[str, str] = {}
    seen_requested_ids: set[str] = set()
    baseline_ids = set(baseline_rule_ids or set())
    fingerprint_to_baseline_id = dict(baseline_rule_fingerprints or {})
    baseline_mode = baseline_rule_ids is not None
    confirmations_by_fingerprint, confirmations_by_id = _confirmation_index(
        confirmations
    )

    for index, raw in enumerate(raw_rules):
        where = f"rules[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{where} must be an object")
            continue
        source = raw.get("source")
        if not isinstance(source, dict):
            errors.append(f"{where}.source is required")
            continue
        source_kind = str(source.get("kind") or "explicit")
        if source_kind in {"implied", "derived"}:
            warnings.append(
                f"{where}: source.kind={source_kind!r} normalized to inferred"
            )
            source_kind = "inferred"
        if source_kind not in SOURCE_KINDS:
            errors.append(f"{where}.source.kind is unsupported: {source_kind!r}")
            continue

        confirmation_record: dict[str, Any] = {}
        based_on_record: dict[str, Any] = {}
        if source_kind == "confirmed":
            requested_fingerprint = str(source.get("fingerprint") or "")
            requested_question_id = str(source.get("question_id") or "")
            section_reference = str(
                source.get("section") or source.get("number") or ""
            )
            if (
                not requested_fingerprint
                and not requested_question_id
                and section_reference
            ):
                if section_reference in confirmations_by_fingerprint:
                    requested_fingerprint = section_reference
                else:
                    requested_question_id = section_reference

            fingerprint_record = (
                confirmations_by_fingerprint.get(requested_fingerprint)
                if requested_fingerprint
                else None
            )
            id_record = (
                confirmations_by_id.get(requested_question_id)
                if requested_question_id
                else None
            )
            if requested_fingerprint and fingerprint_record is None:
                errors.append(
                    f"{where}.source.fingerprint is not a confirmed answer: "
                    f"{requested_fingerprint}"
                )
            if requested_question_id and id_record is None:
                errors.append(
                    f"{where}.source.question_id is not a confirmed answer: "
                    f"{requested_question_id}"
                )
            if (
                fingerprint_record is not None
                and id_record is not None
                and fingerprint_record.get("fingerprint")
                != id_record.get("fingerprint")
            ):
                errors.append(
                    f"{where}.source fingerprint and question_id refer to "
                    "different confirmations"
                )
            confirmation_record = (
                fingerprint_record or id_record or {}
            )
            if not confirmation_record:
                if not requested_fingerprint and not requested_question_id:
                    errors.append(
                        f"{where}.source.kind='confirmed' requires "
                        "question_id or fingerprint"
                    )
                continue

            doc = "确认记录.json"
            section_ref = str(
                confirmation_record.get("question_id")
                or requested_question_id
                or requested_fingerprint
            )
            quote = _normalize_text(source.get("quote"))
            section_text = _normalize_text(confirmation_record.get("answer"))
            if not quote or quote not in section_text:
                errors.append(
                    f"{where}.source.quote does not occur in confirmed answer"
                )
                continue
            grounding_quotes = [quote]
            grounding_texts = [section_text]
            raw_based_on = source.get("based_on")
            if raw_based_on is not None:
                if not isinstance(raw_based_on, dict):
                    errors.append(f"{where}.source.based_on must be an object")
                    continue
                based_doc, based_doc_error = _resolve_context_doc(
                    context,
                    raw_based_on.get("doc"),
                    error_prefix=f"{where}.source.based_on",
                )
                if based_doc_error:
                    errors.append(based_doc_error)
                    continue
                based_section_ref = str(
                    raw_based_on.get("section")
                    or raw_based_on.get("number")
                    or ""
                )
                based_section = _find_section(
                    context,
                    based_doc,
                    based_section_ref,
                    quote=str(raw_based_on.get("quote") or ""),
                )
                if based_section is None:
                    errors.append(
                        f"{where}.source.based_on references unknown section: "
                        f"{based_doc}#{based_section_ref}"
                    )
                    continue
                based_quote = _normalize_text(raw_based_on.get("quote"))
                based_section_text = _normalize_text(based_section.get("text"))
                if not based_quote or based_quote not in based_section_text:
                    errors.append(
                        f"{where}.source.based_on.quote does not occur in section"
                    )
                    continue
                based_on_record = {
                    "doc": based_doc,
                    "section": based_section_ref,
                    "number": str(based_section.get("number") or "") or None,
                    "quote": str(raw_based_on.get("quote") or ""),
                    "quote_zh": str(
                        raw_based_on.get("quote_zh")
                        or raw_based_on.get("quote")
                        or ""
                    ),
                }
                grounding_quotes.append(based_quote)
                grounding_texts.append(based_section_text)
            section_number = None
            section_path = section_ref
            relation_quote = " ".join(grounding_quotes)
        else:
            doc, doc_error = _resolve_context_doc(
                context,
                source.get("doc"),
                error_prefix=f"{where}.source",
            )
            if doc_error:
                errors.append(doc_error)
                continue
            section_ref = str(source.get("section") or source.get("number") or "")
            section = _find_section(
                context,
                doc,
                section_ref,
                quote=str(source.get("quote") or ""),
            )
            if section is None:
                errors.append(
                    f"{where} references unknown section: {doc}#{section_ref}"
                )
                continue
            quote = _normalize_text(source.get("quote"))
            section_text = _normalize_text(section.get("text"))
            if not quote or quote not in section_text:
                errors.append(f"{where}.source.quote does not occur in section")
                continue
            grounding_quotes = [quote]
            grounding_texts = [section_text]
            section_number = str(section.get("number") or "") or None
            section_path = str(section.get("path") or section_ref)
            relation_quote = quote

        rule_type = str(raw.get("type") or "business_constraint")
        if rule_type in TYPE_ALIASES:
            mapped = TYPE_ALIASES[rule_type]
            warnings.append(
                f"{where}: type={rule_type!r} normalized to {mapped!r}"
            )
            rule_type = mapped
        if rule_type not in RULE_TYPES:
            errors.append(f"{where}.type is unsupported: {rule_type!r}")
            continue

        default_authority = "A" if source_kind == "confirmed" else "B"
        authority = str(raw.get("authority") or default_authority)
        if authority not in {"A", "B"}:
            warnings.append(f"{where}: authority={authority!r} downgraded to B")
            authority = "B"
        priority = str(raw.get("priority") or "P1")
        if priority not in PRIORITIES:
            warnings.append(f"{where}: priority={priority!r} normalized to P1")
            priority = "P1"

        raw_entities = raw.get("entities") or []
        if not isinstance(raw_entities, list):
            errors.append(f"{where}.entities must be an array")
            raw_entities = []
        elif len(raw_entities) > MAX_RULE_ENTITIES:
            errors.append(
                f"{where}.entities exceeds limit: "
                f"{len(raw_entities)} > {MAX_RULE_ENTITIES}"
            )
        raw_fields = raw.get("fields") or []
        if not isinstance(raw_fields, list):
            errors.append(f"{where}.fields must be an array")
            raw_fields = []
        elif len(raw_fields) > MAX_RULE_FIELDS:
            errors.append(
                f"{where}.fields exceeds limit: "
                f"{len(raw_fields)} > {MAX_RULE_FIELDS}"
            )

        raw_constraints = raw.get("constraints") or []
        if not isinstance(raw_constraints, list):
            errors.append(f"{where}.constraints must be an array")
            raw_constraints = []
        elif len(raw_constraints) > MAX_RULE_CONSTRAINTS:
            errors.append(
                f"{where}.constraints exceeds limit: "
                f"{len(raw_constraints)} > {MAX_RULE_CONSTRAINTS}"
            )
        constraints: list[dict[str, Any]] = []
        seen_constraint_keys: set[tuple[Any, ...]] = set()
        for constraint_index, raw_constraint in enumerate(raw_constraints):
            if not isinstance(raw_constraint, dict):
                errors.append(
                    f"{where}.constraints[{constraint_index}] must be an object"
                )
                continue
            operator = str(raw_constraint.get("operator") or "other")
            if operator in OPERATOR_ALIASES:
                mapped = OPERATOR_ALIASES[operator]
                warnings.append(
                    f"{where}.constraints[{constraint_index}]: "
                    f"operator={operator!r} normalized to {mapped!r}"
                )
                operator = mapped
            if operator not in RULE_OPERATORS:
                errors.append(
                    f"{where}.constraints[{constraint_index}].operator "
                    f"is unsupported: {operator!r}"
                )
                continue
            raw_values = raw_constraint.get("values")
            if raw_values is None:
                values = []
            elif not isinstance(raw_values, list):
                errors.append(
                    f"{where}.constraints[{constraint_index}].values "
                    "must be an array"
                )
                values = [raw_values]
            else:
                values = raw_values
            values = [str(value) for value in values]
            field = str(raw_constraint.get("field") or "").strip()
            exhaustive = raw_constraint.get("exhaustive")
            constraint_where = f"{where}.constraints[{constraint_index}]"
            if not field:
                errors.append(f"{constraint_where}.field is required")
            if len(values) > MAX_CONSTRAINT_VALUES:
                errors.append(
                    f"{constraint_where}.values exceeds limit: "
                    f"{len(values)} > {MAX_CONSTRAINT_VALUES}"
                )
            if operator in {"between", "transition"} and len(values) != 2:
                errors.append(
                    f"{constraint_where} {operator} requires exactly 2 values"
                )
            elif operator in {"eq", "ne", "min", "max", "pattern"} and len(values) != 1:
                errors.append(
                    f"{constraint_where} {operator} requires exactly 1 value"
                )
            elif operator in {"in", "not_in"}:
                if not values:
                    errors.append(
                        f"{constraint_where} {operator} requires at least 1 value"
                    )
                if not isinstance(exhaustive, bool):
                    errors.append(
                        f"{constraint_where} {operator} requires boolean exhaustive"
                    )
            elif operator in {"required", "forbidden", "other"} and values:
                errors.append(
                    f"{constraint_where} must not contain values when "
                    f"operator={operator}"
                )
            if operator not in {"in", "not_in"} and exhaustive is not None:
                errors.append(
                    f"{constraint_where}.exhaustive is only allowed for in/not_in"
                )
            constraint_record = {
                "field": field,
                "operator": operator,
                "values": values,
                "condition": str(raw_constraint.get("condition") or ""),
                "error_code": str(raw_constraint.get("error_code") or ""),
                "exhaustive": exhaustive,
            }
            constraint_key = (
                constraint_record["field"],
                constraint_record["operator"],
                tuple(constraint_record["values"]),
                constraint_record["condition"],
                constraint_record["error_code"],
                constraint_record["exhaustive"],
            )
            if constraint_key in seen_constraint_keys:
                warnings.append(
                    f"{constraint_where}: duplicate constraint collapsed"
                )
                continue
            seen_constraint_keys.add(constraint_key)
            constraints.append(constraint_record)

        raw_relations = raw.get("relations") or []
        if not isinstance(raw_relations, list):
            errors.append(f"{where}.relations must be an array")
            raw_relations = []
        elif len(raw_relations) > MAX_RULE_RELATIONS:
            errors.append(
                f"{where}.relations exceeds limit: "
                f"{len(raw_relations)} > {MAX_RULE_RELATIONS}"
            )
        relations: list[dict[str, Any]] = []
        for relation_index, raw_relation in enumerate(raw_relations):
            if not isinstance(raw_relation, dict):
                errors.append(
                    f"{where}.relations[{relation_index}] must be an object"
                )
                continue
            relation_where = f"{where}.relations[{relation_index}]"
            errors.extend(
                _validate_relation(
                    raw_relation,
                    quote=relation_quote,
                    where=relation_where,
                )
            )
            relation = {
                "relation_id": str(
                    raw_relation.get("relation_id")
                    or f"RR-{relation_index + 1:02d}"
                ),
                "relation_key": "",
                "assertion_kind": str(
                    raw_relation.get("assertion_kind") or "body_field"
                ),
                "target": str(raw_relation.get("target") or ""),
                "op": str(raw_relation.get("op") or ""),
                "expect": raw_relation.get("expect"),
                "where": raw_relation.get("where") or {},
                "wait_ms": int(raw_relation.get("wait_ms") or 0),
                "description": str(raw_relation.get("description") or ""),
                "evidence": str(raw_relation.get("evidence") or ""),
            }
            relations.append(relation)

        text = _normalize_text(raw.get("text"))
        if not text:
            errors.append(f"{where}.text is required")
            continue
        if len(text) > MAX_RULE_TEXT_CHARS:
            errors.append(
                f"{where}.text exceeds limit: "
                f"{len(text)} > {MAX_RULE_TEXT_CHARS}"
            )
        tokens = [
            *_text_tokens(text),
            *(
                token
                for constraint in constraints
                for token in (
                    _text_tokens(constraint["condition"])
                    + constraint["values"]
                    + ([constraint["error_code"]] if constraint["error_code"] else [])
                )
            ),
            *(
                token
                for relation in relations
                for token in (
                    _text_tokens(relation["description"])
                    + _text_tokens(relation["evidence"])
                    + _relation_literal_tokens(relation["expect"])
                    + _relation_literal_tokens(relation["where"])
                )
            ),
        ]
        for token in dict.fromkeys(tokens):
            if any(
                _token_occurs_in_text(token, grounding_quote)
                for grounding_quote in grounding_quotes
            ):
                continue
            if any(
                _token_occurs_in_text(token, grounding_text)
                for grounding_text in grounding_texts
            ):
                errors.append(f"{where}: token {token!r} is not grounded in quote")
            else:
                errors.append(f"{where}: token {token!r} appears fabricated")

        if (
            authority == "A"
            and source_kind != "confirmed"
            and not (tokens or constraints or relations)
        ):
            warnings.append(
                f"{where}: authority=A downgraded to B because the rule "
                "contains no grounded concrete token, constraint, or relation"
            )
            authority = "B"

        key = _rule_key(doc, section_path, text)
        source_payload = {
            "doc": doc,
            "section": section_ref,
            "number": section_number,
            "quote": str(source.get("quote") or ""),
            "kind": source_kind,
        }
        if confirmation_record:
            source_payload.update(
                {
                    "question_id": str(
                        confirmation_record.get("question_id") or ""
                    ),
                    "fingerprint": str(
                        confirmation_record.get("fingerprint") or ""
                    ),
                    "confirmed_by": str(
                        confirmation_record.get("confirmed_by") or ""
                    ),
                    "confirmed_at": str(
                        confirmation_record.get("confirmed_at") or ""
                    ),
                }
            )
            if based_on_record:
                source_payload["based_on"] = based_on_record
        signature = _sha_json(
            {
                "rule_key": key,
                "type": rule_type,
                "entities": sorted(
                    str(item) for item in raw_entities
                ),
                "fields": sorted(str(item) for item in raw_fields),
                "constraints": constraints,
                "relations": [
                    {
                        name: value
                        for name, value in relation.items()
                        if name != "relation_id"
                    }
                    for relation in relations
                ],
                "source": source_payload,
            }
        )
        rule_fingerprint = "RF-" + signature[:12]
        baseline_match_id = fingerprint_to_baseline_id.get(rule_fingerprint, "")
        existing_rule_id = seen_rule_signatures.get((key, signature))
        if existing_rule_id:
            if authority == "A":
                for existing_rule in rules:
                    if existing_rule.get("rule_id") == existing_rule_id:
                        if existing_rule.get("authority") != "A":
                            existing_rule["authority"] = "A"
                            for item in evidence_rules:
                                if item.get("rule_id") == existing_rule_id:
                                    item["authority"] = "A"
                        break
            warnings.append(
                f"{where}: duplicate rule collapsed into {existing_rule_id}"
            )
            continue
        if key in rule_id_by_key:
            warnings.append(
                f"{where}: rule_key {key} repeats {rule_id_by_key[key]} "
                "with different structured content"
            )

        requested_id = str(raw.get("rule_id") or "").strip()
        requested_valid = bool(
            requested_id and re.fullmatch(r"BR-\d{2,}", requested_id)
        )
        if baseline_mode and baseline_match_id:
            if requested_id and requested_id != baseline_match_id:
                warnings.append(
                    f"{where}.rule_id={requested_id!r} restored to baseline "
                    f"{baseline_match_id}"
                )
            if baseline_match_id in seen_requested_ids:
                errors.append(
                    f"{where}.rule_id duplicates baseline rule "
                    f"{baseline_match_id}"
                )
                continue
            seen_requested_ids.add(baseline_match_id)
            rule_id = baseline_match_id
        elif enforce_sequential_ids:
            expected_id = f"BR-{len(rules) + 1:02d}"
            if requested_id and not requested_valid:
                warnings.append(
                    f"{where}.rule_id={requested_id!r} normalized to "
                    f"{expected_id}"
                )
            elif requested_id:
                if requested_id in seen_requested_ids:
                    errors.append(
                        f"{where}.rule_id is duplicated: {requested_id}"
                    )
                    continue
                seen_requested_ids.add(requested_id)
                if requested_id != expected_id:
                    errors.append(
                        f"{where}.rule_id breaks sequential numbering: "
                        f"{requested_id} (expected {expected_id})"
                    )
            rule_id = expected_id
        elif baseline_mode:
            if (
                requested_id
                and requested_valid
                and requested_id in baseline_ids
            ):
                if requested_id in seen_requested_ids:
                    errors.append(
                        f"{where}.rule_id is duplicated: {requested_id}"
                    )
                    continue
                seen_requested_ids.add(requested_id)
                rule_id = requested_id
            else:
                if requested_id and not reassign_unlisted_rule_ids:
                    errors.append(
                        f"{where}.rule_id is not in the active baseline: "
                        f"{requested_id}; omit rule_id for a new rule"
                    )
                    continue
                if requested_id:
                    warnings.append(
                        f"{where}.rule_id={requested_id!r} reassigned; "
                        "the script owns new baseline IDs"
                    )
                if id_state is None:
                    id_state = {"next_rule_seq": 1}
                candidate = max(1, int(id_state.get("next_rule_seq") or 1))
                while (
                    f"BR-{candidate:02d}" in seen_requested_ids
                    or f"BR-{candidate:02d}" in baseline_ids
                ):
                    candidate += 1
                rule_id = f"BR-{candidate:02d}"
                id_state["next_rule_seq"] = candidate + 1
                seen_requested_ids.add(rule_id)
        elif requested_valid:
            if requested_id in seen_requested_ids:
                errors.append(
                    f"{where}.rule_id is duplicated: {requested_id}"
                )
                continue
            seen_requested_ids.add(requested_id)
            rule_id = requested_id
        else:
            candidate = 1
            while f"BR-{candidate:02d}" in seen_requested_ids:
                candidate += 1
            rule_id = f"BR-{candidate:02d}"
            if requested_id:
                warnings.append(
                    f"{where}.rule_id={requested_id!r} normalized to {rule_id}"
                )
            seen_requested_ids.add(rule_id)
        seen_rule_signatures[(key, signature)] = rule_id
        rule_id_by_key.setdefault(key, rule_id)
        rule = {
            "rule_id": rule_id,
            "rule_fingerprint": rule_fingerprint,
            "text": text,
            "type": rule_type,
            "entities": [str(item) for item in raw_entities],
            "fields": [str(item) for item in raw_fields],
            "constraints": constraints,
            "relations": relations,
            "source": source_payload,
            "authority": authority,
            "impact": str(raw.get("impact") or ""),
            "priority": priority,
            "reasoning": str(raw.get("reasoning") or ""),
        }
        if raw.get("image_id"):
            rule["image_id"] = str(raw.get("image_id"))
        if str(raw.get("change_reason") or "").strip():
            rule["change_reason"] = str(raw.get("change_reason")).strip()
        if str(raw.get("supersedes_rule_id") or "").strip():
            rule["supersedes_rule_id"] = str(
                raw.get("supersedes_rule_id")
            ).strip()
        for relation in relations:
            relation["relation_key"] = "RR-" + _sha_json(
                {"rule_key": key, **relation}
            )[:12]
        rules.append(rule)
        evidence_item = {
            "rule_id": rule_id,
            "rule_key": key,
            "image_id": str(raw.get("image_id") or ""),
            "source_doc": doc,
            "source_section": section_ref,
            "quote_original": str(source.get("quote") or ""),
            "quote_zh": str(
                source.get("quote_zh") or source.get("quote") or ""
            ),
            "authority": authority,
        }
        if confirmation_record:
            evidence_item.update(
                {
                    "source_kind": "confirmed",
                    "question_id": str(
                        confirmation_record.get("question_id") or ""
                    ),
                    "confirmation_fingerprint": str(
                        confirmation_record.get("fingerprint") or ""
                    ),
                    "confirmed_by": str(
                        confirmation_record.get("confirmed_by") or ""
                    ),
                    "confirmed_at": str(
                        confirmation_record.get("confirmed_at") or ""
                    ),
                }
            )
            if based_on_record:
                evidence_item["based_on"] = based_on_record
        evidence_rules.append(evidence_item)
    return rules, evidence_rules, errors, warnings


def _parse_measurement_value(
    value: Any,
) -> tuple[Decimal, str] | None:
    text = str(value or "").strip()
    if not text:
        return None
    match = NUMERIC_VALUE_RE.match(text)
    if match is None:
        return None
    try:
        number = Decimal(str(match.group("number")).replace(",", ""))
    except InvalidOperation:
        return None
    prefix = str(match.group("prefix") or "").strip()
    suffix = str(match.group("unit") or "").strip()
    unit = f"{prefix}{suffix}".replace("￥", "¥").replace(" ", "").casefold()
    return number, unit


def _framework_conflicts(
    rules: list[dict[str, Any]],
    evidence_rules: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    key_by_id = {item["rule_id"]: item["rule_key"] for item in evidence_rules}
    groups: dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for rule in rules:
        for constraint in rule.get("constraints") or []:
            field = str(constraint.get("field") or "").strip()
            if not field:
                continue
            condition = str(constraint.get("condition") or "").strip()
            groups.setdefault((field, condition), []).append((rule, constraint))

    conflicts: list[dict[str, Any]] = []
    warnings: set[str] = set()
    for (field, condition), facts in sorted(groups.items()):
        reasons: list[str] = []
        rule_ids: set[str] = set()
        for left_index, (left_rule, left) in enumerate(facts):
            for right_rule, right in facts[left_index + 1 :]:
                left_op = left.get("operator")
                right_op = right.get("operator")
                left_values = left.get("values") or []
                right_values = right.get("values") or []
                left_error_code = str(left.get("error_code") or "").strip()
                right_error_code = str(right.get("error_code") or "").strip()
                pair_reasons: list[str] = []
                if (
                    left_error_code
                    and right_error_code
                    and left_error_code != right_error_code
                ):
                    pair_reasons.append(
                        f"conflicting error codes: "
                        f"{left_error_code!r} != {right_error_code!r}"
                    )
                if (
                    {left_op, right_op} == {"min", "max"}
                    and left_values
                    and right_values
                ):
                    left_measurement = _parse_measurement_value(
                        left_values[0]
                    )
                    right_measurement = _parse_measurement_value(
                        right_values[0]
                    )
                    if (
                        left_measurement is None
                        or right_measurement is None
                    ):
                        warnings.add(
                            f"constraint conflict check skipped for "
                            f"{field}: non-numeric min/max values "
                            f"{left_values[0]!r} / {right_values[0]!r}"
                        )
                    else:
                        left_number, left_unit = left_measurement
                        right_number, right_unit = right_measurement
                        if (
                            left_unit
                            and right_unit
                            and left_unit != right_unit
                        ):
                            warnings.add(
                                f"constraint conflict check skipped for "
                                f"{field}: incompatible units "
                                f"{left_unit!r} / {right_unit!r}"
                            )
                        elif (
                            left_op == "min"
                            and left_number > right_number
                        ):
                            pair_reasons.append(
                                f"min > max: {left_values[0]} > "
                                f"{right_values[0]}"
                            )
                        elif (
                            left_op == "max"
                            and left_number < right_number
                        ):
                            pair_reasons.append(
                                f"max < min: {left_values[0]} < "
                                f"{right_values[0]}"
                            )
                if left_op == "between" or right_op == "between":
                    between = (
                        left if left_op == "between" else right
                    )
                    bound = (
                        right if left_op == "between" else left
                    )
                    between_values = between.get("values") or []
                    bound_values = bound.get("values") or []
                    bound_op = bound.get("operator")
                    if (
                        len(between_values) == 2
                        and bound_values
                        and bound_op in {"min", "max"}
                    ):
                        low_measurement = _parse_measurement_value(
                            between_values[0]
                        )
                        high_measurement = _parse_measurement_value(
                            between_values[1]
                        )
                        bound_measurement = _parse_measurement_value(
                            bound_values[0]
                        )
                        if (
                            low_measurement is None
                            or high_measurement is None
                            or bound_measurement is None
                        ):
                            warnings.add(
                                f"constraint conflict check skipped for "
                                f"{field}: non-numeric between/min/max values"
                            )
                        else:
                            low_number, low_unit = low_measurement
                            high_number, high_unit = high_measurement
                            bound_number, bound_unit = bound_measurement
                            units = {
                                unit
                                for unit in (low_unit, high_unit, bound_unit)
                                if unit
                            }
                            if len(units) > 1:
                                warnings.add(
                                    f"constraint conflict check skipped for "
                                    f"{field}: incompatible units "
                                    f"{sorted(units)!r}"
                                )
                            elif (
                                bound_op == "min"
                                and high_number < bound_number
                            ):
                                pair_reasons.append(
                                    f"between {between_values} is below "
                                    f"min {bound_values[0]}"
                                )
                            elif (
                                bound_op == "max"
                                and low_number > bound_number
                            ):
                                pair_reasons.append(
                                    f"between {between_values} is above "
                                    f"max {bound_values[0]}"
                                )

                if left_op == "eq" or right_op == "eq":
                    eq_values = (
                        left_values if left_op == "eq" else right_values
                    )
                    other_op = right_op if left_op == "eq" else left_op
                    other_values = (
                        right_values if left_op == "eq" else left_values
                    )
                    if eq_values:
                        eq_value = eq_values[0]
                        if (
                            other_op == "eq"
                            and other_values
                            and eq_value != other_values[0]
                        ):
                            pair_reasons.append(
                                f"eq values differ: {eq_value!r} / "
                                f"{other_values[0]!r}"
                            )
                        elif (
                            other_op == "ne"
                            and other_values
                            and eq_value == other_values[0]
                        ):
                            pair_reasons.append(
                                f"eq {eq_value!r} is excluded by ne"
                            )
                        elif (
                            other_op == "in"
                            and other_values
                            and eq_value not in other_values
                        ):
                            pair_reasons.append(
                                f"eq {eq_value!r} is outside IN values"
                            )
                        elif (
                            other_op == "not_in"
                            and other_values
                            and eq_value in other_values
                        ):
                            pair_reasons.append(
                                f"eq {eq_value!r} is forbidden by not_in"
                            )

                if left_op == "in" and right_op == "in":
                    if set(left_values).isdisjoint(right_values):
                        pair_reasons.append("IN sets do not overlap")
                elif {left_op, right_op} == {"in", "not_in"}:
                    in_constraint = left if left_op == "in" else right
                    not_in_constraint = (
                        right if left_op == "in" else left
                    )
                    in_values = set(in_constraint.get("values") or [])
                    not_in_values = set(
                        not_in_constraint.get("values") or []
                    )
                    if (
                        in_constraint.get("exhaustive") is True
                        and in_values
                        and in_values.issubset(not_in_values)
                    ):
                        pair_reasons.append(
                            "exhaustive IN has no value left after not_in"
                        )

                if pair_reasons:
                    rule_ids.update({left_rule["rule_id"], right_rule["rule_id"]})
                    reasons.extend(pair_reasons)
        if reasons:
            topic = f"constraint:{field}"
            if condition:
                topic += f"@{condition}"
            conflicts.append(
                {
                    "topic": topic[:200],
                    "kind": "value",
                    "severity": None,
                    "rule_keys": sorted(key_by_id[item] for item in rule_ids),
                    "docs": [],
                    "origin": "framework",
                    "reason": "; ".join(dict.fromkeys(reasons))[:2000],
                }
            )
    return conflicts, sorted(warnings)


def _normalize_rule_analysis(
    draft: dict[str, Any],
    context: dict[str, Any],
    confirmations: dict[str, Any] | None = None,
    *,
    enforce_sequential_ids: bool = True,
    baseline: dict[str, Any] | None = None,
    id_state: dict[str, int] | None = None,
    reassign_unlisted_rule_ids: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if draft.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if str(draft.get("context_id") or "") != str(context.get("context_id") or ""):
        errors.append("context_id does not match collected context")
    raw_rules = draft.get("rules")
    if not isinstance(raw_rules, list):
        errors.append("rules must be an array")
        raw_rules = []
    if len(raw_rules) > MAX_RULES:
        errors.append(f"rules exceeds limit: {len(raw_rules)} > {MAX_RULES}")
    raw_conflicts = draft.get("conflicts") or []
    if not isinstance(raw_conflicts, list):
        errors.append("conflicts must be an array")
        raw_conflicts = []
    raw_questions = draft.get("questions") or []
    if not isinstance(raw_questions, list):
        errors.append("questions must be an array")
        raw_questions = []
    raw_gaps = draft.get("gaps") or []
    if not isinstance(raw_gaps, list):
        errors.append("gaps must be an array")
        raw_gaps = []

    baseline_rule_ids: set[str] | None = None
    baseline_rule_fingerprints: dict[str, str] | None = None
    if baseline is not None:
        baseline_rules = [
            item
            for item in baseline.get("rules") or []
            if isinstance(item, dict)
        ]
        baseline_rule_ids = {
            str(item.get("rule_id") or "")
            for item in baseline_rules
            if str(item.get("rule_id") or "")
        }
        baseline_rule_fingerprints = {
            str(
                item.get("rule_fingerprint")
                or _rule_content_fingerprint(item)
            ): str(item.get("rule_id") or "")
            for item in baseline_rules
            if str(item.get("rule_id") or "")
        }
    rules, evidence_rules, rule_errors, rule_warnings = _normalize_rules(
        raw_rules,
        context,
        confirmations,
        enforce_sequential_ids=enforce_sequential_ids,
        baseline_rule_ids=baseline_rule_ids,
        baseline_rule_fingerprints=baseline_rule_fingerprints,
        id_state=id_state,
        reassign_unlisted_rule_ids=reassign_unlisted_rule_ids,
    )
    errors.extend(rule_errors)
    warnings.extend(rule_warnings)
    key_by_id = {item["rule_id"]: item["rule_key"] for item in evidence_rules}

    normalized_conflicts: list[dict[str, Any]] = []
    for index, item in enumerate(raw_conflicts):
        if not isinstance(item, dict):
            errors.append(f"conflicts[{index}] must be an object")
            continue
        kind = str(item.get("kind") or "other")
        if kind not in CONFLICT_KINDS:
            errors.append(f"conflicts[{index}].kind is unsupported: {kind!r}")
            continue
        severity = item.get("severity")
        if severity not in CONFLICT_SEVERITIES and severity is not None:
            warnings.append(
                f"conflicts[{index}].severity={severity!r} cleared"
            )
            severity = None
        raw_ids = item.get("rule_ids") or []
        if not isinstance(raw_ids, list):
            errors.append(f"conflicts[{index}].rule_ids must be an array")
            raw_ids = []
        ids = [str(value) for value in raw_ids]
        unknown = [value for value in ids if value not in key_by_id]
        if unknown:
            errors.append(
                f"conflicts[{index}].rule_ids references unknown rules: {unknown}"
            )
        normalized_conflict = {
            "topic": str(item.get("topic") or f"冲突 {index + 1}"),
            "kind": kind,
            "severity": severity,
            "rule_ids": ids,
            "rule_keys": [
                key_by_id[value] for value in ids if value in key_by_id
            ],
            "docs": [str(value) for value in item.get("docs") or []],
            "decision": str(item.get("decision") or ""),
            "suggested_resolution": str(
                item.get("suggested_resolution") or ""
            ),
        }
        for optional_key in ("change_reason", "supersedes_fingerprint"):
            optional_value = str(item.get(optional_key) or "").strip()
            if optional_value:
                normalized_conflict[optional_key] = optional_value
        normalized_conflicts.append(normalized_conflict)

    questions: list[dict[str, Any]] = []
    used_question_ids: set[str] = set()
    for index, item in enumerate(raw_questions):
        if not isinstance(item, dict):
            errors.append(f"questions[{index}] must be an object")
            continue
        requested_id = str(item.get("id") or "").strip()
        question_id = requested_id
        if not question_id:
            candidate = index + 1
            question_id = f"Q-{candidate:02d}"
            while question_id in used_question_ids:
                candidate += 1
                question_id = f"Q-{candidate:02d}"
        if question_id in used_question_ids:
            errors.append(
                f"questions[{index}].id is duplicated: {question_id}"
            )
        used_question_ids.add(question_id)
        text = _normalize_text(item.get("text"))
        if not text:
            errors.append(f"questions[{index}].text is required")
        raw_related = item.get("related_rule_ids") or []
        if not isinstance(raw_related, list):
            errors.append(
                f"questions[{index}].related_rule_ids must be an array"
            )
            raw_related = []
        related = [str(value) for value in raw_related]
        unknown_related = [
            value for value in related if value not in key_by_id
        ]
        if unknown_related:
            errors.append(
                f"questions[{index}].related_rule_ids references unknown "
                f"rules: {unknown_related}"
            )
        raw_blocking = item.get("blocking")
        if isinstance(raw_blocking, bool):
            blocking = raw_blocking
        else:
            if raw_blocking is not None:
                warnings.append(
                    f"questions[{index}].blocking={raw_blocking!r} is not "
                    "boolean; defaulted to true"
                )
            blocking = True
        normalized_question = {
            "id": question_id,
            "text": text,
            "reason": str(item.get("reason") or ""),
            "impact": str(item.get("impact") or ""),
            "source": str(item.get("source") or ""),
            "suggested_resolution": str(
                item.get("suggested_resolution") or ""
            ),
            "related_rule_ids": related,
            "blocking": blocking,
        }
        for optional_key in ("change_reason", "supersedes_fingerprint"):
            optional_value = str(item.get(optional_key) or "").strip()
            if optional_value:
                normalized_question[optional_key] = optional_value
        questions.append(normalized_question)

    gaps: list[dict[str, Any]] = []
    for index, item in enumerate(raw_gaps):
        if not isinstance(item, dict):
            errors.append(f"gaps[{index}] must be an object")
            continue
        raw_dimension = item.get("check_dimension")
        dimension = str(raw_dimension).strip() if raw_dimension else None
        if dimension is not None and dimension not in CHECK_DIMENSIONS:
            errors.append(
                f"gaps[{index}].check_dimension is unsupported: {dimension!r}"
            )
        gap_kind = str(item.get("kind") or "implicit").strip() or "implicit"
        if gap_kind not in GAP_KINDS:
            errors.append(
                f"gaps[{index}].kind is unsupported: {gap_kind!r}"
            )
        if gap_kind in {"implicit", "missing"} and not dimension:
            errors.append(
                f"gaps[{index}].check_dimension is required when "
                f"kind={gap_kind}"
            )
        desc = _normalize_text(item.get("desc"))
        if not desc:
            errors.append(f"gaps[{index}].desc is required")
        reason = _normalize_text(item.get("reason"))
        if not reason:
            errors.append(f"gaps[{index}].reason is required")
        raw_interfaces = item.get("related_interfaces") or []
        if not isinstance(raw_interfaces, list):
            errors.append(
                f"gaps[{index}].related_interfaces must be an array"
            )
            raw_interfaces = []
        raw_affected = item.get("affected_rule_ids") or []
        if not isinstance(raw_affected, list):
            errors.append(
                f"gaps[{index}].affected_rule_ids must be an array"
            )
            raw_affected = []
        affected_rule_ids = [str(value) for value in raw_affected]
        unknown_affected = [
            value for value in affected_rule_ids if value not in key_by_id
        ]
        if unknown_affected:
            errors.append(
                f"gaps[{index}].affected_rule_ids references unknown "
                f"rules: {unknown_affected}"
            )
        raw_blocking = item.get("blocking")
        if isinstance(raw_blocking, bool):
            blocking = raw_blocking
        else:
            if raw_blocking is not None:
                warnings.append(
                    f"gaps[{index}].blocking={raw_blocking!r} is not boolean; "
                    "derived from gap kind and check_dimension"
                )
            blocking = gap_kind == "document_structure" or (
                gap_kind == "missing"
                and dimension in BLOCKING_GAP_DIMENSIONS
            )
        normalized_gap = {
            "kind": gap_kind,
            "desc": desc,
            "reason": reason,
            "blocking": blocking,
            "suggested_resolution": str(
                item.get("suggested_resolution") or ""
            ),
            "related_interfaces": [str(value) for value in raw_interfaces],
            "check_dimension": dimension,
            "affected_rule_ids": affected_rule_ids,
        }
        for optional_key in ("change_reason", "supersedes_fingerprint"):
            optional_value = str(item.get(optional_key) or "").strip()
            if optional_value:
                normalized_gap[optional_key] = optional_value
        gaps.append(normalized_gap)

    errors.extend(_empty_section_gap_errors(context, gaps))

    normalized = {
        "schema_version": 1,
        "context_id": str(context.get("context_id") or ""),
        "summary": str(draft.get("summary") or ""),
        "rules": rules,
        "questions": questions,
        "gaps": gaps,
        "conflicts": normalized_conflicts,
    }
    framework_conflicts, framework_warnings = _framework_conflicts(
        rules,
        evidence_rules,
    )
    warnings.extend(framework_warnings)
    evidence = {
        "schema_version": 1,
        "context_id": str(context.get("context_id") or ""),
        "rules": evidence_rules,
        "conflicts": framework_conflicts,
    }
    return normalized, evidence, errors, warnings


def _draft_issue_fingerprints(
    draft: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    fingerprints: dict[str, dict[str, Any]] = {}
    for item in draft.get("questions") or []:
        if not isinstance(item, dict):
            continue
        text = _normalize_text(item.get("text"))
        if not text:
            continue
        related = [
            str(value) for value in item.get("related_rule_ids") or []
        ]
        source = str(item.get("source") or "rule_analysis")
        fingerprint = _issue_fingerprint(
            "question",
            text,
            related,
            source,
        )
        fingerprints[fingerprint] = {
            "item": item,
            "kind": "question",
        }
    for item in draft.get("conflicts") or []:
        if not isinstance(item, dict):
            continue
        topic = _normalize_text(item.get("topic"))
        if not topic:
            continue
        related = [str(value) for value in item.get("rule_ids") or []]
        fingerprint = _issue_fingerprint(
            "conflict",
            topic,
            related,
            "rule_analysis",
        )
        fingerprints[fingerprint] = {
            "item": item,
            "kind": "conflict",
        }
    for item in draft.get("gaps") or []:
        if not isinstance(item, dict):
            continue
        desc = _normalize_text(item.get("desc"))
        if not desc:
            continue
        related = [
            str(value) for value in item.get("affected_rule_ids") or []
        ]
        source = str(item.get("check_dimension") or "").strip() or "gap"
        fingerprint = _issue_fingerprint(
            "gap",
            desc,
            related,
            source,
        )
        fingerprints[fingerprint] = {
            "item": item,
            "kind": "gap",
        }
    return fingerprints


def _validate_baseline_analysis(
    draft: dict[str, Any],
    normalized: dict[str, Any],
    baseline: dict[str, Any],
    *,
    check_issues: bool = True,
) -> list[str]:
    errors: list[str] = []
    baseline_rules = {
        str(item.get("rule_id") or ""): item
        for item in baseline.get("rules") or []
        if isinstance(item, dict) and item.get("rule_id")
    }
    baseline_rule_fingerprints = {
        rule_id: str(
            item.get("rule_fingerprint")
            or _rule_content_fingerprint(item)
        )
        for rule_id, item in baseline_rules.items()
    }
    current_rule_fingerprints = {
        str(item.get("rule_id") or ""): str(
            item.get("rule_fingerprint")
            or _rule_content_fingerprint(item)
        )
        for item in normalized.get("rules") or []
        if isinstance(item, dict) and item.get("rule_id")
    }

    for rule in normalized.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        rule_id = str(rule.get("rule_id") or "")
        fingerprint = str(
            rule.get("rule_fingerprint")
            or _rule_content_fingerprint(rule)
        )
        baseline_fingerprint = baseline_rule_fingerprints.get(rule_id)
        changed = (
            baseline_fingerprint is None
            or baseline_fingerprint != fingerprint
        )
        if changed and not str(rule.get("change_reason") or "").strip():
            action = "added" if baseline_fingerprint is None else "modified"
            errors.append(
                f"{action} rule {rule_id} requires change_reason in "
                "baseline-aware analysis"
            )

    removed_entries = draft.get("removed_rules") or []
    if not isinstance(removed_entries, list):
        errors.append("removed_rules must be an array when provided")
        removed_entries = []
    supplied_removals: dict[str, str] = {}
    for index, entry in enumerate(removed_entries):
        if not isinstance(entry, dict):
            errors.append(f"removed_rules[{index}] must be an object")
            continue
        rule_id = str(entry.get("rule_id") or "").strip()
        reason = str(entry.get("change_reason") or "").strip()
        if not rule_id or rule_id not in baseline_rules:
            errors.append(
                f"removed_rules[{index}] references unknown baseline rule: "
                f"{rule_id or '(empty)'}"
            )
            continue
        if not reason:
            errors.append(
                f"removed_rules[{index}].change_reason is required"
            )
            continue
        supplied_removals[rule_id] = reason

    actual_removed = sorted(
        set(baseline_rules) - set(current_rule_fingerprints)
    )
    missing_removal_reasons = [
        rule_id
        for rule_id in actual_removed
        if rule_id not in supplied_removals
    ]
    if missing_removal_reasons:
        errors.append(
            "removed baseline rules require an entry in removed_rules: "
            + ", ".join(missing_removal_reasons)
        )
    for rule_id in supplied_removals:
        if rule_id in current_rule_fingerprints:
            errors.append(
                f"removed_rules lists a rule that still exists: {rule_id}"
            )

    baseline_issues = {
        str(item.get("fingerprint") or ""): item
        for item in baseline.get("issues") or []
        if isinstance(item, dict) and item.get("fingerprint")
    }
    current_issues = _draft_issue_fingerprints(normalized)
    resolved_entries = draft.get("resolved_issues") or []
    if not isinstance(resolved_entries, list):
        errors.append("resolved_issues must be an array when provided")
        resolved_entries = []
    resolved_reasons: dict[str, str] = {}
    for index, entry in enumerate(resolved_entries):
        if not isinstance(entry, dict):
            errors.append(f"resolved_issues[{index}] must be an object")
            continue
        fingerprint = str(entry.get("fingerprint") or "").strip()
        reason = str(entry.get("change_reason") or "").strip()
        if fingerprint not in baseline_issues:
            errors.append(
                f"resolved_issues[{index}] references unknown baseline issue: "
                f"{fingerprint or '(empty)'}"
            )
            continue
        if not reason:
            errors.append(
                f"resolved_issues[{index}].change_reason is required"
            )
            continue
        resolved_reasons[fingerprint] = reason

    superseded = {
        str(record["item"].get("supersedes_fingerprint") or "").strip()
        for record in current_issues.values()
        if str(record["item"].get("supersedes_fingerprint") or "").strip()
    }
    if check_issues:
        for fingerprint in sorted(set(baseline_issues) - set(current_issues)):
            if (
                fingerprint not in superseded
                and fingerprint not in resolved_reasons
            ):
                errors.append(
                    "removed baseline issue requires resolved_issues or a "
                    f"superseding issue: {fingerprint}"
                )
    for fingerprint, record in current_issues.items():
        if fingerprint in baseline_issues:
            continue
        item = record["item"]
        supersedes = str(item.get("supersedes_fingerprint") or "").strip()
        if supersedes and supersedes not in baseline_issues:
            errors.append(
                f"issue supersedes unknown baseline fingerprint: {supersedes}"
            )
        if not supersedes and not str(item.get("change_reason") or "").strip():
            errors.append(
                f"new issue {fingerprint} requires change_reason in "
                "baseline-aware analysis"
            )
        if supersedes and not str(item.get("change_reason") or "").strip():
            errors.append(
                f"modified issue {fingerprint} requires change_reason"
            )
    return errors


def _changed_rule_ids(
    baseline: dict[str, Any],
    normalized: dict[str, Any],
) -> list[str]:
    baseline_rules = {
        str(item.get("rule_id") or ""): str(
            item.get("rule_fingerprint")
            or _rule_content_fingerprint(item)
        )
        for item in baseline.get("rules") or []
        if isinstance(item, dict) and item.get("rule_id")
    }
    return sorted(
        str(item.get("rule_id") or "")
        for item in normalized.get("rules") or []
        if isinstance(item, dict)
        and item.get("rule_id")
        and baseline_rules.get(str(item.get("rule_id") or ""))
        != str(
            item.get("rule_fingerprint")
            or _rule_content_fingerprint(item)
        )
    )


def _baseline_image_changes(
    workspace: Path,
    baseline: dict[str, Any],
) -> dict[str, str]:
    baseline_images = {
        str(item.get("image_id") or ""): {
            "source_url": str(item.get("source_url") or ""),
            "sha256": str(item.get("sha256") or ""),
            "status": str(item.get("status") or ""),
        }
        for item in baseline.get("image_hashes") or []
        if isinstance(item, dict) and item.get("image_id")
    }
    try:
        current_items = _load_json(workspace / "images.json").get(
            "images"
        ) or []
    except (OSError, ValueError, json.JSONDecodeError):
        current_items = []
    changes: dict[str, str] = {}
    for item in current_items:
        if not isinstance(item, dict):
            continue
        image_id = str(item.get("image_id") or "")
        if not image_id:
            continue
        current = {
            "source_url": str(item.get("source_url") or ""),
            "sha256": str(item.get("sha256") or ""),
            "status": str(item.get("status") or ""),
        }
        previous = baseline_images.get(image_id)
        if previous is None:
            changes[image_id] = "新增图片进入评审"
        elif previous != current:
            changes[image_id] = "图片内容或获取状态发生变化"
    return changes


def _build_version_diff(
    manifest: dict[str, Any],
    baseline: dict[str, Any],
    normalized: dict[str, Any],
    issues: list[dict[str, Any]],
    raw_draft: dict[str, Any] | None = None,
    image_changes: dict[str, str] | None = None,
) -> dict[str, Any]:
    baseline_rules = {
        str(item.get("rule_id") or ""): item
        for item in baseline.get("rules") or []
        if isinstance(item, dict) and item.get("rule_id")
    }
    current_rules = {
        str(item.get("rule_id") or ""): item
        for item in normalized.get("rules") or []
        if isinstance(item, dict) and item.get("rule_id")
    }
    removed_reasons = {
        str(item.get("rule_id") or ""): str(
            item.get("change_reason") or ""
        )
        for item in (raw_draft or {}).get("removed_rules") or []
        if isinstance(item, dict) and item.get("rule_id")
    }
    resolved_issue_reasons = {
        str(key): str(value)
        for key, value in (
            manifest.get("resolved_issue_reasons") or {}
        ).items()
        if str(key).strip()
    }
    resolved_issue_reasons.update({
        str(item.get("fingerprint") or ""): str(
            item.get("change_reason") or ""
        )
        for item in (raw_draft or {}).get("resolved_issues") or []
        if isinstance(item, dict) and item.get("fingerprint")
    })
    unchanged_rule_ids: list[str] = []
    modified_rules: list[dict[str, Any]] = []
    for rule_id, current in current_rules.items():
        before = baseline_rules.get(rule_id)
        before_fingerprint = (
            str(
                before.get("rule_fingerprint")
                or _rule_content_fingerprint(before)
            )
            if before
            else ""
        )
        after_fingerprint = str(
            current.get("rule_fingerprint")
            or _rule_content_fingerprint(current)
        )
        if before and before_fingerprint == after_fingerprint:
            unchanged_rule_ids.append(rule_id)
        else:
            modified_rules.append(
                {
                    "rule_id": rule_id,
                    "before_fingerprint": before_fingerprint or None,
                    "after_fingerprint": after_fingerprint,
                    "change_reason": str(
                        current.get("change_reason") or ""
                    ),
                }
            )
    added_rules = [
        item for item in modified_rules if not item["before_fingerprint"]
    ]
    modified_rules = [
        item for item in modified_rules if item["before_fingerprint"]
    ]
    removed_rules = [
        {
            "rule_id": rule_id,
            "rule_fingerprint": str(
                rule.get("rule_fingerprint")
                or _rule_content_fingerprint(rule)
            ),
            "change_reason": removed_reasons.get(rule_id, ""),
        }
        for rule_id, rule in baseline_rules.items()
        if rule_id not in current_rules
    ]

    baseline_issues = {
        str(item.get("fingerprint") or ""): item
        for item in baseline.get("issues") or []
        if isinstance(item, dict) and item.get("fingerprint")
    }
    current_issues = {
        str(item.get("fingerprint") or ""): item
        for item in issues
        if isinstance(item, dict) and item.get("fingerprint")
    }
    superseded = {
        str(item.get("supersedes_fingerprint") or "")
        for item in issues
        if isinstance(item, dict) and item.get("supersedes_fingerprint")
    }
    unchanged_issues: list[dict[str, Any]] = []
    added_issues: list[dict[str, Any]] = []
    modified_issues: list[dict[str, Any]] = []
    for fingerprint, item in current_issues.items():
        if fingerprint in baseline_issues:
            unchanged_issues.append(
                {
                    "id": str(item.get("id") or ""),
                    "fingerprint": fingerprint,
                }
            )
            continue
        previous_fingerprint = str(
            item.get("supersedes_fingerprint") or ""
        )
        if previous_fingerprint in baseline_issues:
            modified_issues.append(
                {
                    "id": str(item.get("id") or ""),
                    "before_fingerprint": previous_fingerprint,
                    "after_fingerprint": fingerprint,
                    "change_reason": str(
                        item.get("change_reason") or ""
                    ),
                }
            )
        else:
            added_issues.append(
                {
                    "id": str(item.get("id") or ""),
                    "fingerprint": fingerprint,
                    "change_reason": str(
                        item.get("change_reason") or ""
                    ),
                }
            )
    removed_issues = [
        {
            "id": str(item.get("id") or ""),
            "fingerprint": fingerprint,
            "change_reason": resolved_issue_reasons.get(
                fingerprint,
                (
                    (image_changes or {}).get(
                        str(item.get("source") or "")
                    )
                    or str(item.get("change_reason") or "")
                    if item.get("kind") == "image"
                    else str(item.get("change_reason") or "")
                ),
            ),
        }
        for fingerprint, item in baseline_issues.items()
        if fingerprint not in current_issues
        and fingerprint not in superseded
    ]
    return {
        "schema_version": 2,
        "mode": str(manifest.get("analysis_mode") or "initial"),
        "parent_analysis_id": str(
            baseline.get("analysis_id") or ""
        ),
        "current_analysis_id": str(
            manifest.get("analysis_id") or ""
        ),
        "baseline_sha256": str(
            baseline.get("baseline_sha256") or ""
        ),
        "rules": {
            "unchanged": sorted(unchanged_rule_ids),
            "added": sorted(added_rules, key=lambda item: item["rule_id"]),
            "removed": sorted(
                removed_rules,
                key=lambda item: item["rule_id"],
            ),
            "modified": sorted(
                modified_rules,
                key=lambda item: item["rule_id"],
            ),
        },
        "issues": {
            "unchanged": sorted(
                unchanged_issues,
                key=lambda item: (
                    item["id"],
                    item["fingerprint"],
                ),
            ),
            "added": sorted(
                added_issues,
                key=lambda item: item["fingerprint"],
            ),
            "removed": sorted(
                removed_issues,
                key=lambda item: item["fingerprint"],
            ),
            "modified": sorted(
                modified_issues,
                key=lambda item: item["after_fingerprint"],
            ),
        },
    }


def _validate_baseline_issue_diff(
    manifest: dict[str, Any],
    baseline: dict[str, Any],
    normalized: dict[str, Any],
    issues: list[dict[str, Any]],
    image_changes: dict[str, str] | None = None,
) -> list[str]:
    errors: list[str] = []
    baseline_issues = {
        str(item.get("fingerprint") or ""): item
        for item in baseline.get("issues") or []
        if isinstance(item, dict) and item.get("fingerprint")
    }
    current_issues = {
        str(item.get("fingerprint") or ""): item
        for item in issues
        if isinstance(item, dict) and item.get("fingerprint")
    }
    changed_rule_ids = set(_changed_rule_ids(baseline, normalized))
    resolved = {
        str(value)
        for value in manifest.get("resolved_issue_fingerprints") or []
        if str(value).strip()
    }
    superseded = {
        str(item.get("supersedes_fingerprint") or "")
        for item in current_issues.values()
        if item.get("supersedes_fingerprint")
    }
    for fingerprint, item in current_issues.items():
        if fingerprint in baseline_issues:
            continue
        previous = str(item.get("supersedes_fingerprint") or "")
        reason = str(item.get("change_reason") or "").strip()
        related = {
            str(value) for value in item.get("related_rule_ids") or []
        }
        if previous:
            if previous not in baseline_issues:
                errors.append(
                    "issue supersedes unknown baseline fingerprint: "
                    f"{previous}"
                )
            if not reason:
                errors.append(
                    f"modified issue {fingerprint} requires change_reason"
                )
        elif reason or related & changed_rule_ids:
            continue
        else:
            errors.append(
                f"new issue {fingerprint} requires change_reason or a "
                "relation to a changed rule"
            )
    for fingerprint in sorted(set(baseline_issues) - set(current_issues)):
        if fingerprint in resolved or fingerprint in superseded:
            continue
        baseline_item = baseline_issues[fingerprint]
        if (
            baseline_item.get("kind") == "image"
            and str(baseline_item.get("source") or "")
            in (image_changes or {})
        ):
            continue
        errors.append(
            f"removed baseline issue {fingerprint} requires explicit "
            "resolved_issues or supersedes_fingerprint"
        )
    return errors


def _load_json(path: Path) -> dict[str, Any]:
    if path.stat().st_size > MAX_RULE_ANALYSIS_BYTES:
        raise ValueError(f"JSON file is too large: {path}")
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON file must contain an object: {path}")
    return payload


def _load_confirmations(workspace: Path) -> dict[str, Any]:
    path = workspace / "确认记录.json"
    if not path.is_file():
        path = workspace / "confirmations.json"
    if not path.is_file():
        return {}
    payload = _load_json(path)
    if payload.get("schema_version") != 1:
        raise ValueError("确认记录.json schema_version must be 1")
    if not isinstance(payload.get("answers"), list):
        raise ValueError("确认记录.json answers must be an array")
    return payload


def cmd_ingest_rule_analysis(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if str(manifest.get("analysis_mode") or "initial") == "review":
        print(
            "review mode accepts BaselineReviewPatch only; "
            "use `submit --kind baseline_review`",
            file=sys.stderr,
        )
        return 2
    message = _committed_baseline_write_error(
        manifest,
        "ingest-rules",
    )
    if message:
        print(message, file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    _remove_files(
        workspace,
        (
            "rule-analysis.json",
            "evidence.json",
            "规则草稿.json",
            "规则草稿.md",
            "最终规则.json",
            "最终规则.md",
            "评审建议.json",
            "rules.draft.json",
            "rules.draft.md",
            "rules.final.json",
            "rules.final.md",
            "review-recommendation.json",
        ),
    )
    try:
        context = _load_json(workspace / "context.json")
        draft = _load_json(Path(args.input).expanduser())
        confirmations = _load_confirmations(workspace)
        baseline = (
            _load_baseline_snapshot(manifest)
            if str(manifest.get("analysis_mode") or "initial")
            in BASELINE_ANALYSIS_MODES
            else {}
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if (
        str(manifest.get("analysis_mode") or "initial")
        in BASELINE_ANALYSIS_MODES
        and not baseline
    ):
        print("active baseline snapshot is required for analysis_mode", file=sys.stderr)
        return 2

    id_state: dict[str, int] | None = None
    if baseline:
        id_state = {
            "next_rule_seq": max(
                int(manifest.get("next_rule_seq") or 1),
                _next_numeric_id(baseline.get("rules") or [], "BR"),
            )
        }
    normalized, evidence, errors, warnings = _normalize_rule_analysis(
        draft,
        context,
        confirmations,
        enforce_sequential_ids=baseline is None,
        baseline=baseline or None,
        id_state=id_state,
    )
    if baseline and not errors:
        errors.extend(
            _validate_baseline_analysis(
                draft,
                normalized,
                baseline,
                check_issues=False,
            )
        )
    stored_draft = json.loads(json.dumps(draft, ensure_ascii=False))
    if baseline:
        stored_draft["rules"] = normalized["rules"]
    _write_json(workspace / "rule-analysis.input.json", stored_draft)
    _write_json(
        workspace / "diagnostics.json",
        {
            "valid": not errors,
            "errors": errors,
            "warnings": warnings,
            "stage": "rule_analysis",
        },
    )
    if errors:
        _invalidate_rule_results(
            workspace,
            manifest,
            stages=("consistency", "validate", "finalize"),
            remove_rule_analysis_evidence=True,
        )
        _set_stage(manifest, "rule_analysis", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"ingested": False, "errors": errors})
        return 2

    _write_json(workspace / "rule-analysis.json", normalized)
    _write_json(workspace / "evidence.json", evidence)
    _record_stage_artifacts(
        manifest,
        "rule_analysis",
        workspace,
        (
            "rule-analysis.input.json",
            "rule-analysis.json",
            "evidence.json",
            "diagnostics.json",
        ),
    )
    _invalidate_rule_results(
        workspace,
        manifest,
        stages=("consistency", "validate", "finalize"),
    )
    _set_stage(manifest, "rule_analysis", "complete")
    if id_state is not None:
        manifest["next_rule_seq"] = int(id_state["next_rule_seq"])
    if baseline:
        manifest["resolved_issue_fingerprints"] = [
            str(item.get("fingerprint") or "").strip()
            for item in draft.get("resolved_issues") or []
            if isinstance(item, dict)
            and str(item.get("fingerprint") or "").strip()
        ]
    _save_manifest(manifest_path, manifest)
    auto_review_result: dict[str, Any] = {
        "reviewed": False,
        "skipped": True,
    }
    images_complete = (
        (manifest.get("stages", {}).get("images") or {}).get("status")
        == "complete"
    )
    if (
        _auto_review_enabled(args)
        and images_complete
        and (manifest.get("stages", {}).get("image_review") or {}).get("status")
        != "complete"
    ):
        review_code, auto_review_result = _capture_handler(
            cmd_review_images,
            argparse.Namespace(
                workspace=args.workspace,
                input=None,
                reviewer=None,
                decision=None,
                policy="auto",
            ),
        )
        if review_code != 0:
            auto_review_result = {
                "reviewed": False,
                "errors": auto_review_result,
            }
    _, manifest = _load_manifest(args.workspace)
    consistency_input_prepared = (
        workspace / "consistency.input.json"
    ).is_file()
    consistency_prepare_errors: list[str] = []
    if not consistency_input_prepared:
        consistency_input_prepared, consistency_prepare_errors = (
            _maybe_prepare_consistency_input(workspace, manifest, context)
        )
        if consistency_input_prepared:
            _save_manifest(manifest_path, manifest)
    _print(
        {
            "ingested": True,
            "rules": len(normalized.get("rules") or []),
            "consistency_input_prepared": consistency_input_prepared,
            "consistency_prepare_errors": consistency_prepare_errors,
            "auto_review": auto_review_result,
            "next_stage": _next_stage(manifest),
        }
    )
    return 0


def _validate_image_observations(
    observations: dict[str, Any],
    images: dict[str, Any],
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    errors: list[str] = []
    if observations.get("schema_version") != 1:
        errors.append("image observations schema_version must be 1")
    if observations.get("context_id") != images.get("context_id"):
        errors.append("image observations context_id does not match images")
    all_images = {
        str(item.get("image_id")): item
        for item in images.get("images") or []
        if isinstance(item, dict) and item.get("image_id")
    }
    expected = {
        str(item.get("image_id")): item
        for item in images.get("images") or []
        if isinstance(item, dict) and item.get("status") == "fetched"
    }
    observed: dict[str, dict[str, Any]] = {}
    for item in observations.get("images") or []:
        if not isinstance(item, dict):
            errors.append("each image observation must be an object")
            continue
        image_id = str(item.get("image_id") or "")
        if image_id not in all_images:
            errors.append(f"unknown image id: {image_id!r}")
            continue
        if image_id not in expected:
            continue
        if item.get("sha256") != expected[image_id].get("sha256"):
            errors.append(f"image hash mismatch: {image_id}")
        relevance = item.get("relevance")
        if relevance not in IMAGE_RELEVANCE:
            errors.append(
                f"image relevance is unsupported for {image_id}: {relevance!r}"
            )
        confidence = item.get("confidence")
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not 0 <= float(confidence) <= 1
        ):
            errors.append(f"image confidence is invalid for {image_id}")
        if not isinstance(item.get("candidate_rules"), list):
            errors.append(f"image candidate_rules must be an array: {image_id}")
        if not isinstance(item.get("complete"), bool):
            errors.append(f"image complete must be boolean: {image_id}")
        if not isinstance(item.get("uncertainty"), list):
            errors.append(f"image uncertainty must be an array: {image_id}")
        observed[image_id] = item
    missing = sorted(set(expected) - set(observed))
    if missing:
        errors.append(f"missing image observations: {', '.join(missing)}")
    return errors, observed


def cmd_ingest_images(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    manual_review_present = False
    manual_review_valid = False
    try:
        images = _load_json(workspace / "images.json")
        observations = _load_json(Path(args.input).expanduser())
        context = _load_json(workspace / "context.json")
        review_path = workspace / "image-review.json"
        if review_path.is_file():
            existing_review = _load_json(review_path)
            manual_review_present = (
                existing_review.get("policy")
                in {"manual", "rule-bearing-only"}
            )
            manual_review_valid = (
                manual_review_present
                and existing_review.get("observations_sha256")
                == _sha_json(observations)
            )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    errors, observed = _validate_image_observations(observations, images)

    diagnostics_path = workspace / "image-diagnostics.json"
    _write_json(
        diagnostics_path,
        {"valid": not errors, "errors": errors, "warnings": []},
    )
    if errors:
        _invalidate_rule_results(
            workspace,
            manifest,
            stages=("image_review", "consistency", "validate", "finalize"),
        )
        _set_stage(manifest, "images", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"ingested": False, "errors": errors})
        return 2

    _write_json(workspace / "image-observations.json", observations)
    review_template = {
        "schema_version": 1,
        "context_id": images.get("context_id"),
        "reviewer": "",
        "images": [
            {
                "image_id": item["image_id"],
                "decision": "defer",
                "confirmed_transcript_zh": "",
                "notes": "",
            }
            for item in images.get("images") or []
        ],
    }
    _write_json(workspace / "image-review.template.json", review_template)
    _record_stage_artifacts(
        manifest,
        "images",
        workspace,
        (
            "images.json",
            "image-observations.json",
            "image-review.template.json",
            "image-diagnostics.json",
        ),
    )
    _invalidate_rule_results(
        workspace,
        manifest,
        stages=("image_review", "consistency", "validate", "finalize"),
    )
    _set_stage(manifest, "images", "complete")
    _save_manifest(manifest_path, manifest)
    auto_review_result: dict[str, Any] = {
        "reviewed": False,
        "skipped": True,
    }
    if manual_review_valid:
        _set_stage(manifest, "image_review", "complete")
        _save_manifest(manifest_path, manifest)
        auto_review_result = {
            "reviewed": True,
            "cached": True,
            "policy": "manual",
        }
    elif _auto_review_enabled(args):
        if manual_review_present:
            auto_review_result = {
                "reviewed": False,
                "skipped": True,
                "manual_review_required": True,
                "reason": "existing manual review is stale",
            }
        else:
            review_code, auto_review_result = _capture_handler(
                cmd_review_images,
                argparse.Namespace(
                    workspace=args.workspace,
                    input=None,
                    reviewer=None,
                    decision=None,
                    policy="auto",
                ),
            )
            if review_code != 0:
                auto_review_result = {
                    "reviewed": False,
                    "errors": auto_review_result,
                }
    _, manifest = _load_manifest(args.workspace)
    consistency_input_prepared = (
        workspace / "consistency.input.json"
    ).is_file()
    consistency_prepare_errors: list[str] = []
    if not consistency_input_prepared:
        consistency_input_prepared, consistency_prepare_errors = (
            _maybe_prepare_consistency_input(workspace, manifest, context)
        )
        if consistency_input_prepared:
            _save_manifest(manifest_path, manifest)
    incomplete = any(
        not item.get("complete") or bool(item.get("uncertainty"))
        for item in observed.values()
    )
    _print(
        {
            "ingested": True,
            "images": len(observed),
            "incomplete": incomplete,
            "consistency_input_prepared": consistency_input_prepared,
            "consistency_prepare_errors": consistency_prepare_errors,
            "auto_review": auto_review_result,
            "next_stage": _next_stage(manifest),
        }
    )
    return 0


def cmd_review_images(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    try:
        images = _load_json(workspace / "images.json")
        observations = _load_json(workspace / "image-observations.json")
        context = _load_json(workspace / "context.json")
        review: dict[str, Any]
        if args.input:
            review = _load_json(Path(args.input).expanduser())
        else:
            policy = str(
                args.policy
                or ("manual" if args.decision else "auto")
            )
            reviewer = str(args.reviewer or "").strip()
            decision = str(args.decision or "")
            observation_by_id = {
                str(item.get("image_id") or ""): item
                for item in observations.get("images") or []
            }
            if policy == "auto":
                reviewer = reviewer or "system:image-auto-review"
                review = {
                    "schema_version": 1,
                    "context_id": images.get("context_id"),
                    "reviewer": reviewer,
                    "policy": policy,
                    "images": [],
                }
                for image in images.get("images") or []:
                    observation = observation_by_id.get(
                        str(image.get("image_id") or ""),
                        {},
                    )
                    automatic: dict[str, Any] = _automatic_image_decision(
                        observation
                    )
                    review["images"].append(
                        {
                            "image_id": image.get("image_id"),
                            "relevance": observation.get("relevance"),
                            "confidence": observation.get("confidence"),
                            "notes": "",
                            **automatic,
                        }
                    )
            else:
                if not reviewer:
                    raise ValueError(
                        "--reviewer is required in batch review mode"
                    )
                if decision not in {"accept", "reject", "defer"}:
                    raise ValueError(
                        "--decision must be accept, reject, or defer"
                    )
                review = {
                    "schema_version": 1,
                    "context_id": images.get("context_id"),
                    "reviewer": reviewer,
                    "policy": policy,
                    "images": [
                        {
                            "image_id": item.get("image_id"),
                            "decision": decision,
                            "confirmed_transcript_zh": (
                                str(
                                    observation_by_id.get(
                                        str(item.get("image_id") or ""),
                                        {},
                                    ).get("observations_zh")
                                    or ""
                                )
                                if decision == "accept"
                                else ""
                            ),
                            "notes": "",
                            "decided_by": "reviewer",
                        }
                        for item in images.get("images") or []
                    ],
                }
            if policy == "rule-bearing-only":
                for item in review["images"]:
                    observation = observation_by_id.get(
                        str(item["image_id"]),
                        {},
                    )
                    auto_ignore, reason = _auto_ignore_image(observation)
                    item.update(
                        {
                            "relevance": observation.get("relevance"),
                            "confidence": observation.get("confidence"),
                        }
                    )
                    if auto_ignore:
                        item.update(
                            {
                                "decision": "ignore",
                                "confirmed_transcript_zh": "",
                                "decided_by": "system:image-triage",
                                "reason": reason,
                            }
                        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    errors: list[str] = []
    if review.get("schema_version") != 1:
        errors.append("image review schema_version must be 1")
    if review.get("context_id") != images.get("context_id"):
        errors.append("image review context_id does not match images")
    if observations.get("context_id") != images.get("context_id"):
        errors.append("image observations context_id does not match images")
    if not str(review.get("reviewer") or "").strip():
        errors.append("image review reviewer is required")

    expected = {
        str(item.get("image_id")): item
        for item in images.get("images") or []
    }
    decisions: dict[str, dict[str, Any]] = {}
    for item in review.get("images") or []:
        if not isinstance(item, dict):
            errors.append("each image review decision must be an object")
            continue
        image_id = str(item.get("image_id") or "")
        if image_id not in expected:
            errors.append(f"unknown image id in review: {image_id!r}")
            continue
        decision = str(item.get("decision") or "")
        if decision not in {"accept", "reject", "defer", "ignore"}:
            errors.append(f"invalid review decision for {image_id}: {decision!r}")
            continue
        if decision == "ignore" and not (
            not args.input
            and
            review.get("policy") in {"auto", "rule-bearing-only"}
            and item.get("decided_by") == "system:image-triage"
        ):
            errors.append(f"ignore is reserved for automated triage: {image_id}")
            continue
        transcript = str(item.get("confirmed_transcript_zh") or "").strip()
        if decision == "accept" and not transcript:
            errors.append(f"accepted image requires transcript: {image_id}")
        decisions[image_id] = {
            "image_id": image_id,
            "decision": decision,
            "confirmed_transcript_zh": transcript,
            "notes": str(item.get("notes") or ""),
            "relevance": str(item.get("relevance") or ""),
            "confidence": item.get("confidence"),
            "decided_by": str(item.get("decided_by") or "reviewer"),
            "reason": str(item.get("reason") or ""),
        }
    missing = sorted(set(expected) - set(decisions))
    if missing:
        errors.append(f"missing image review decisions: {', '.join(missing)}")

    if errors:
        _remove_files(workspace, ("image-review.json",))
        _invalidate_rule_results(
            workspace,
            manifest,
            stages=("consistency", "validate", "finalize"),
        )
        _set_stage(manifest, "image_review", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"reviewed": False, "errors": errors})
        return 2

    normalized_review = {
        "schema_version": 1,
        "context_id": images.get("context_id"),
        "reviewer": str(review.get("reviewer")),
        "reviewed_at": _now(),
        "policy": str(review.get("policy") or "manual"),
        "observations_sha256": _sha_json(observations),
        "images": [decisions[key] for key in sorted(decisions)],
    }
    _write_json(workspace / "image-review.json", normalized_review)
    _record_stage_artifacts(
        manifest,
        "image_review",
        workspace,
        ("image-review.json",),
    )
    _invalidate_rule_results(
        workspace,
        manifest,
        stages=("consistency", "validate", "finalize"),
    )
    _set_stage(manifest, "image_review", "complete")
    consistency_input_prepared, consistency_prepare_errors = (
        _maybe_prepare_consistency_input(workspace, manifest, context)
    )
    _save_manifest(manifest_path, manifest)
    _print(
        {
            "reviewed": True,
            "decisions": len(decisions),
            "incomplete": any(
                item["decision"] == "defer" for item in decisions.values()
            ),
            "consistency_input_prepared": consistency_input_prepared,
            "consistency_prepare_errors": consistency_prepare_errors,
            "auto_ignored": sum(
                item["decision"] == "ignore"
                for item in decisions.values()
            ),
        }
    )
    return 0


def _consistency_input_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _consistency_rule(rule: dict[str, Any], *, image_id: str = "") -> dict[str, Any]:
    source_value = rule.get("source")
    source: dict[str, Any] = source_value if isinstance(source_value, dict) else {}
    entities = [str(value) for value in rule.get("entities") or []]
    fields = [str(value) for value in rule.get("fields") or []]
    constraints = rule.get("constraints") or []
    relations = [
        {
            key: value
            for key, value in relation.items()
            if key != "evidence"
        }
        for relation in rule.get("relations") or []
        if isinstance(relation, dict)
    ]
    item = {
        "rule_id": str(rule.get("rule_id") or ""),
        "text": str(rule.get("text") or ""),
        "type": str(rule.get("type") or ""),
        "source_section": str(source.get("section") or ""),
    }
    if entities:
        item["entities"] = entities
    if fields:
        item["fields"] = fields
    if constraints:
        item["constraints"] = constraints
    if relations:
        item["relations"] = relations
    if image_id:
        item["image_id"] = image_id
    return item


def _consistency_payload(
    normalized: dict[str, Any],
    context: dict[str, Any],
    *,
    manifest: dict[str, Any] | None = None,
    baseline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "schema_version": 1,
        "context_id": str(context.get("context_id") or ""),
        "mode": "final",
        "changed_rule_ids": [],
        "rules": [
            _consistency_rule(rule)
            for rule in normalized.get("rules") or []
            if isinstance(rule, dict)
        ],
        "conflicts": normalized.get("conflicts") or [],
        "questions": normalized.get("questions") or [],
        "gaps": normalized.get("gaps") or [],
    }
    if baseline:
        baseline_rules = {
            str(item.get("rule_id") or ""): str(
                item.get("rule_fingerprint")
                or _rule_content_fingerprint(item)
            )
            for item in baseline.get("rules") or []
            if isinstance(item, dict) and item.get("rule_id")
        }
        current_rules = {
            str(item.get("rule_id") or ""): str(
                item.get("rule_fingerprint")
                or _rule_content_fingerprint(item)
            )
            for item in normalized.get("rules") or []
            if isinstance(item, dict) and item.get("rule_id")
        }
        changed_rule_ids = sorted(
            rule_id
            for rule_id, fingerprint in current_rules.items()
            if baseline_rules.get(rule_id) != fingerprint
        )
        removed_rule_ids = sorted(
            set(baseline_rules) - set(current_rules)
        )
        payload.update(
            {
                "mode": "incremental",
                "changed_rule_ids": changed_rule_ids,
                "removed_rule_ids": removed_rule_ids,
                "baseline_sha256": str(
                    baseline.get("baseline_sha256") or ""
                ),
                "baseline_issues": [
                    {
                        "id": str(item.get("id") or ""),
                        "fingerprint": str(
                            item.get("fingerprint") or ""
                        ),
                        "kind": str(item.get("kind") or ""),
                        "text": str(item.get("text") or ""),
                        "related_rule_ids": item.get(
                            "related_rule_ids"
                        )
                        or [],
                    }
                    for item in baseline.get("issues") or []
                    if isinstance(item, dict)
                ],
            }
        )
    resolved = (
        [
            str(value)
            for value in (manifest or {}).get(
                "resolved_issue_fingerprints"
            )
            or []
            if str(value).strip()
        ]
        if manifest
        else []
    )
    if resolved:
        payload["resolved_issue_fingerprints"] = resolved
    return payload


def _build_consistency_input(
    workspace: Path,
    context: dict[str, Any],
    manifest: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    draft_path = workspace / "rule-analysis.input.json"
    if not draft_path.is_file():
        draft_path = workspace / "rule-analysis.json"
    try:
        draft = _load_json(draft_path)
        confirmations = _load_confirmations(workspace)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {}, [str(exc)]
    merged, merged_context, _, image_errors = _merge_image_candidates(
        draft,
        context,
        workspace,
    )
    baseline = (
        _load_baseline_snapshot(manifest)
        if manifest
        and str(manifest.get("analysis_mode") or "initial")
        in BASELINE_ANALYSIS_MODES
        else {}
    )
    normalized, _, normalize_errors, _ = _normalize_rule_analysis(
        merged,
        merged_context,
        confirmations,
        enforce_sequential_ids=False,
    )
    errors = [*image_errors, *normalize_errors]
    if errors:
        return {}, errors
    return (
        _consistency_payload(
            normalized,
            context,
            manifest=manifest,
            baseline=baseline or None,
        ),
        [],
    )


def _maybe_prepare_consistency_input(
    workspace: Path,
    manifest: dict[str, Any],
    context: dict[str, Any],
) -> tuple[bool, list[str]]:
    stages = manifest.get("stages") or {}
    required = ("images", "rule_analysis", "image_review")
    if any(
        (stages.get(stage) or {}).get("status") != "complete"
        for stage in required
    ):
        return False, []
    payload, errors = _build_consistency_input(
        workspace,
        context,
        manifest,
    )
    if errors:
        return False, errors
    _write_consistency_input(
        workspace,
        "consistency.input.json",
        payload,
    )
    manifest["package_status"] = "incomplete"
    _set_stage(manifest, "consistency", "pending")
    _set_stage(manifest, "validate", "pending")
    _set_stage(manifest, "finalize", "pending")
    return True, []


def _write_consistency_input(
    workspace: Path,
    output_name: str,
    payload: dict[str, Any],
) -> None:
    payload["input_sha256"] = _consistency_input_hash(
        {key: value for key, value in payload.items() if key != "input_sha256"}
    )
    _write_json(workspace / output_name, payload)
    reference = SKILL_ROOT / "references" / "consistency-scan-core.md"
    full_reference = SKILL_ROOT / "references" / "consistency-scan.md"
    adapter = SKILL_ROOT / "references" / "skill-consistency-adapter.md"
    prompt = (
        reference.read_text(encoding="utf-8")
        + "\n\n"
        + adapter.read_text(encoding="utf-8")
        + "\n\n## 深入参考\n\n"
        + "完整参考较长，不要默认通读；先按标题或关键词检索相关小节。"
        + "遇到复杂连锁冲突、不可达分支或局部片段仍难判断的关系时，再扩大读取范围："
        + f"`{full_reference.as_posix()}`。\n"
        + "\n\n生成本地候选 JSON 后，先运行 `rules_skill.py validate --workspace "
        + "<workspace> --input <candidate.json> --kind consistency`，通过后再 "
        + "`submit`。\n"
        + (
            "\n\n## 增量复核约束\n\n"
            + "输入是增量复核：`baseline_issues` 中已有问题不得原样重复输出。"
            + "新增问题必须关联 `changed_rule_ids` 中的规则并填写 "
            + "`change_reason`；修改既有问题必须填写 `supersedes_fingerprint` "
            + "和 `change_reason`；无实质变化时保持已有结论。\n"
            if payload.get("mode") == "incremental"
            else ""
        )
        + "\n\n## 本次规则输入\n\n```json\n"
        + _compact_json(payload)
        + "\n```\n"
    )
    _write_text(workspace / "prompt" / "consistency.md", prompt)


def cmd_prepare_consistency(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    _remove_files(
        workspace,
        (
            "consistency.input.json",
            "consistency.scan.json",
            "consistency.final.input.json",
            "consistency.final.scan.json",
        ),
    )
    manifest["package_status"] = "incomplete"
    _set_stage(manifest, "consistency", "pending")
    _set_stage(manifest, "validate", "pending")
    _set_stage(manifest, "finalize", "pending")
    _save_manifest(manifest_path, manifest)
    try:
        context = _load_json(workspace / "context.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    payload, errors = _build_consistency_input(workspace, context, manifest)
    if errors:
        _set_stage(manifest, "consistency", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"prepared": False, "errors": errors})
        return 2
    _write_consistency_input(workspace, "consistency.input.json", payload)
    _print(
        {
            "prepared": True,
            "mode": payload["mode"],
            "rules": len(payload["rules"]),
            "input": "consistency.input.json",
        }
    )
    return 0


def _validate_consistency(
    payload: dict[str, Any],
    source: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if payload.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if payload.get("context_id") != source.get("context_id"):
        errors.append("consistency scan context_id does not match input")
    for key in ("groups", "conflicts", "questions"):
        if not isinstance(payload.get(key), list):
            errors.append(f"{key} must be an array")
    summary = str(payload.get("summary") or "").strip()
    if not summary:
        errors.append("summary must be a non-empty string")
    known_ids = {
        str(rule.get("rule_id"))
        for rule in source.get("rules") or []
        if isinstance(rule, dict) and rule.get("rule_id")
    }
    covered_ids: set[str] = set()
    present_dimensions: set[str] = set()
    raw_groups = payload.get("groups")
    groups = raw_groups if isinstance(raw_groups, list) else []
    raw_conflicts = payload.get("conflicts")
    conflicts_list = (
        raw_conflicts if isinstance(raw_conflicts, list) else []
    )
    raw_questions = payload.get("questions")
    questions_list = (
        raw_questions if isinstance(raw_questions, list) else []
    )
    required_relations = {"mutual_exclusion", "redundancy", "gap", "mismatch"}
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            errors.append(f"groups[{index}] must be an object")
            continue
        dimension = group.get("dimension")
        if dimension not in CONSISTENCY_GROUP_DIMENSIONS:
            errors.append(
                f"groups[{index}].dimension is unsupported: {dimension!r}"
            )
        else:
            present_dimensions.add(str(dimension))
        checks = group.get("relations_checked")
        if not isinstance(checks, list):
            errors.append(f"groups[{index}].relations_checked must be an array")
        else:
            missing_relations = sorted(
                required_relations - {str(value) for value in checks}
            )
            if missing_relations:
                errors.append(
                    f"groups[{index}].relations_checked is missing: "
                    f"{', '.join(missing_relations)}"
                )
        conclusion = group.get("conclusion")
        if conclusion not in {"conflict", "question", "clean"}:
            errors.append(
                f"groups[{index}].conclusion is unsupported: {conclusion!r}"
            )
        group_ids = group.get("rule_ids")
        if not isinstance(group_ids, list) or not group_ids:
            errors.append(f"groups[{index}].rule_ids must be a non-empty array")
            continue
        normalized_group_ids = [str(value) for value in group_ids]
        if len(set(normalized_group_ids)) < 2:
            errors.append(
                f"groups[{index}].rule_ids must contain at least 2 "
                "distinct rules"
            )
        unknown_group_ids = [
            value for value in normalized_group_ids if value not in known_ids
        ]
        if unknown_group_ids:
            errors.append(
                f"groups[{index}] has unknown rule ids: {unknown_group_ids}"
            )
        covered_ids.update(
            value for value in normalized_group_ids if value in known_ids
        )
    if len(known_ids) >= 8:
        minimum_groups = max(8, (len(known_ids) + 9) // 10)
        if len(groups) < minimum_groups:
            errors.append(
                f"groups count is below minimum: "
                f"{len(groups)} < {minimum_groups}"
            )
    if known_ids:
        uncovered_dimensions = sorted(
            set(CONSISTENCY_GROUP_DIMENSIONS) - present_dimensions
        )
        summary_folded = summary.casefold()
        for dimension in uncovered_dimensions:
            terms = CONSISTENCY_DIMENSION_TERMS.get(dimension, (dimension,))
            if not any(term.casefold() in summary_folded for term in terms):
                errors.append(
                    f"summary must explain uncovered dimension: {dimension}"
                )
    explained_isolated_ids = set(re.findall(r"BR-\d{2,}", summary))
    missing_coverage = sorted(
        known_ids - covered_ids - explained_isolated_ids
    )
    if missing_coverage:
        errors.append(
            "groups do not cover all input rule ids: "
            + ", ".join(missing_coverage)
        )
    for index, conflict in enumerate(conflicts_list):
        if not isinstance(conflict, dict):
            errors.append(f"conflicts[{index}] must be an object")
            continue
        kind = str(conflict.get("kind") or "")
        if kind not in CONFLICT_KINDS:
            errors.append(
                f"conflicts[{index}].kind is unsupported: {kind!r}"
            )
        severity = str(conflict.get("severity") or "")
        if severity not in CONFLICT_SEVERITIES:
            errors.append(
                f"conflicts[{index}].severity is unsupported: {severity!r}"
            )
        raw_ids = conflict.get("rule_ids")
        if not isinstance(raw_ids, list):
            errors.append(f"conflicts[{index}].rule_ids must be an array")
            continue
        ids = [str(value) for value in raw_ids]
        unknown = [value for value in ids if value not in known_ids]
        if unknown:
            errors.append(f"conflicts[{index}] has unknown rule ids: {unknown}")
        if kind != "unreachable" and len(ids) < 2:
            errors.append(f"conflicts[{index}] must reference at least two rules")
    for index, question in enumerate(questions_list):
        if not isinstance(question, dict):
            errors.append(f"questions[{index}] must be an object")
            continue
        if (
            "blocking" in question
            and not isinstance(question.get("blocking"), bool)
        ):
            errors.append(
                f"questions[{index}].blocking must be boolean"
            )
        raw_ids = question.get("related_rule_ids")
        if not isinstance(raw_ids, list):
            errors.append(
                f"questions[{index}].related_rule_ids must be an array"
            )
            continue
        unknown = [
            str(value)
            for value in raw_ids
            if str(value) not in known_ids
        ]
        if unknown:
            errors.append(
                f"questions[{index}] references unknown rule ids: {unknown}"
            )
    return errors


def cmd_ingest_consistency(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    input_name = "consistency.input.json"
    try:
        source = _load_json(workspace / input_name)
        payload = _load_json(Path(args.input).expanduser())
        confirmations = _load_confirmations(workspace)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    errors = _validate_consistency(payload, source)
    if errors:
        _remove_files(
            workspace,
            (
                "规则草稿.json",
                "规则草稿.md",
                "最终规则.json",
                "最终规则.md",
                "评审建议.json",
                "rules.draft.json",
                "rules.draft.md",
                "rules.final.json",
                "rules.final.md",
                "review-recommendation.json",
                "consistency.scan.json",
            ),
        )
        manifest["package_status"] = "incomplete"
        _set_stage(manifest, "validate", "pending")
        _set_stage(manifest, "finalize", "pending")
        _set_stage(manifest, "consistency", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"ingested": False, "errors": errors})
        return 2
    payload["input_sha256"] = str(source.get("input_sha256") or "")
    for carry_key in (
        "baseline_sha256",
        "resolved_issue_fingerprints",
    ):
        if carry_key in source:
            payload[carry_key] = source[carry_key]
    output_name = "consistency.scan.json"
    _write_json(workspace / output_name, payload)
    _record_stage_artifacts(
        manifest,
        "consistency",
        workspace,
        (input_name, output_name, "prompt/consistency.md"),
    )
    _remove_files(
        workspace,
        (
            "规则草稿.json",
            "规则草稿.md",
            "最终规则.json",
            "最终规则.md",
            "评审建议.json",
            "rules.draft.json",
            "rules.draft.md",
            "rules.final.json",
            "rules.final.md",
            "review-recommendation.json",
        ),
    )
    manifest["package_status"] = "incomplete"
    _set_stage(manifest, "validate", "pending")
    _set_stage(manifest, "finalize", "pending")
    _set_stage(manifest, "consistency", "complete")
    question_bundle = _write_question_bundle(
        workspace,
        manifest,
        payload,
        confirmations,
    )
    try:
        baseline = _load_baseline_snapshot(manifest)
        normalized_draft = _load_json(workspace / "rule-analysis.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        baseline = {}
        normalized_draft = {}
        errors = [str(exc)]
    else:
        errors = []
    image_changes = (
        _baseline_image_changes(workspace, baseline)
        if baseline
        else {}
    )
    if baseline:
        errors.extend(
            _validate_baseline_issue_diff(
                manifest,
                baseline,
                normalized_draft,
                question_bundle.get("issues") or [],
                image_changes,
            )
        )
    if errors:
        _remove_files(
            workspace,
            (
                "consistency.scan.json",
                "待确认问题清单.json",
                "待确认问题清单.xlsx",
                "评审建议.json",
                "版本对比.json",
            ),
        )
        manifest["package_status"] = "incomplete"
        _set_stage(manifest, "consistency", "failed")
        _set_stage(manifest, "validate", "pending")
        _set_stage(manifest, "finalize", "pending")
        _save_manifest(manifest_path, manifest)
        _print({"ingested": False, "errors": errors})
        return 2
    if baseline:
        try:
            raw_draft = _load_json(workspace / "rule-analysis.input.json")
        except (OSError, ValueError, json.JSONDecodeError):
            raw_draft = normalized_draft
        comparison = _build_version_diff(
            manifest,
            baseline,
            normalized_draft,
            question_bundle.get("issues") or [],
            raw_draft,
            image_changes,
        )
        _write_json(workspace / "版本对比.json", comparison)
    _write_baseline_snapshot(workspace, manifest, question_bundle)
    _record_stage_artifacts(
        manifest,
        "consistency",
        workspace,
        (
            "待确认问题清单.json",
            "待确认问题清单.xlsx",
            "评审建议.json",
            "版本对比.json",
        ),
    )
    _save_manifest(manifest_path, manifest)
    _print(
        {
            "ingested": True,
            "mode": source.get("mode"),
            "conflicts": len(payload.get("conflicts") or []),
            "questions": len(payload.get("questions") or []),
            "issues": len(question_bundle.get("issues") or []),
            "next_stage": _next_stage(manifest),
        }
    )
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        _, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    requested_kind = str(getattr(args, "kind", "auto") or "auto")
    try:
        payload = _load_json(Path(args.input).expanduser())
        kind = (
            _detect_submission_kind(payload)
            if requested_kind == "auto"
            else requested_kind
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        _print(
            {
                "valid": False,
                "kind": requested_kind,
                "errors": [str(exc)],
                "warnings": [],
            }
        )
        return 2

    errors: list[str] = []
    warnings: list[str] = []
    details: dict[str, Any] = {}
    analysis_mode = str(manifest.get("analysis_mode") or "initial")
    if analysis_mode == "review" and kind in {
        "combined",
        "rule_analysis",
        "chunks",
    }:
        errors.append(
            "review mode accepts BaselineReviewPatch only"
        )
    if kind == "baseline_review" and analysis_mode != "review":
        errors.append(
            "BaselineReviewPatch requires analysis_mode=review"
        )
    try:
        if kind == "consistency":
            source = _load_json(workspace / "consistency.input.json")
            errors.extend(_validate_consistency(payload, source))
            details = {
                "rules": len(source.get("rules") or []),
                "groups": len(payload.get("groups") or []),
                "conflicts": len(payload.get("conflicts") or []),
                "questions": len(payload.get("questions") or []),
            }
        elif kind == "rule_patch":
            base = _load_json(workspace / "confirmation-base.json")
            confirmation_context = _load_json(
                workspace / "confirmation-context.json"
            )
            confirmations = _load_confirmations(workspace)
            (
                _,
                normalized,
                _,
                patch_errors,
                patch_warnings,
                update_ids,
                added_ids,
                removed_ids,
            ) = _prepare_rule_patch(
                base,
                confirmation_context,
                confirmations,
                payload,
                manifest=manifest,
            )
            errors.extend(patch_errors)
            warnings.extend(patch_warnings)
            details = {
                "rules": len(normalized.get("rules") or []),
                "questions": len(normalized.get("questions") or []),
                "gaps": len(normalized.get("gaps") or []),
                "conflicts": len(normalized.get("conflicts") or []),
                "updated_rules": len(update_ids),
                "added_rules": len(added_ids),
                "removed_rules": len(removed_ids),
            }
        elif kind == "baseline_review":
            context = _load_json(workspace / "context.json")
            baseline = _load_baseline_snapshot(manifest)
            if not baseline:
                errors.append("active baseline snapshot is required")
            else:
                (
                    _,
                    normalized,
                    _,
                    patch_errors,
                    patch_warnings,
                    update_ids,
                    added_ids,
                    removed_ids,
                    resolved_fingerprints,
                ) = _prepare_baseline_review_patch(
                    workspace,
                    manifest,
                    baseline,
                    context,
                    payload,
                )
                errors.extend(patch_errors)
                warnings.extend(patch_warnings)
                details = {
                    "rules": len(normalized.get("rules") or []),
                    "updated_rules": len(update_ids),
                    "added_rules": len(added_ids),
                    "removed_rules": len(removed_ids),
                    "resolved_issues": len(resolved_fingerprints),
                }
        elif kind in {"rule_analysis", "combined"}:
            context = _load_json(workspace / "context.json")
            confirmations = _load_confirmations(workspace)
            baseline = (
                _load_baseline_snapshot(manifest)
                if str(manifest.get("analysis_mode") or "initial")
                in BASELINE_ANALYSIS_MODES
                else {}
            )
            draft = (
                payload
                if kind == "rule_analysis"
                else payload.get("rule_analysis")
            )
            if not isinstance(draft, dict):
                errors.append(
                    "combined submission requires rule_analysis to be an object"
                )
            observations = (
                payload.get("image_observations")
                if kind == "combined"
                else None
            )
            if kind == "combined":
                if not isinstance(observations, dict):
                    errors.append(
                        "combined submission requires image_observations "
                        "to be an object"
                    )
                else:
                    images_path = workspace / "images.json"
                    images = (
                        _load_json(images_path)
                        if images_path.is_file()
                        else {"images": []}
                    )
                    image_errors, _ = _validate_image_observations(
                        observations,
                        images,
                    )
                    errors.extend(image_errors)
            if isinstance(draft, dict):
                id_state = (
                    {
                        "next_rule_seq": max(
                            int(manifest.get("next_rule_seq") or 1),
                            _next_numeric_id(
                                baseline.get("rules") or [],
                                "BR",
                            ),
                        )
                    }
                    if baseline
                    else None
                )
                normalized, _, normalize_errors, normalize_warnings = (
                    _normalize_rule_analysis(
                        draft,
                        context,
                        confirmations,
                        enforce_sequential_ids=baseline is None,
                        baseline=baseline or None,
                        id_state=id_state,
                    )
                )
                errors.extend(normalize_errors)
                warnings.extend(normalize_warnings)
                if baseline and not errors:
                    errors.extend(
                        _validate_baseline_analysis(
                            draft,
                            normalized,
                            baseline,
                            check_issues=False,
                        )
                    )
                details = {
                    "rules": len(normalized.get("rules") or []),
                    "questions": len(normalized.get("questions") or []),
                    "gaps": len(normalized.get("gaps") or []),
                    "conflicts": len(normalized.get("conflicts") or []),
                }
        elif kind == "images":
            images_path = workspace / "images.json"
            images = (
                _load_json(images_path)
                if images_path.is_file()
                else {"images": []}
            )
            image_errors, _ = _validate_image_observations(payload, images)
            errors.extend(image_errors)
            details = {"images": len(payload.get("images") or [])}
        else:
            errors.append(
                f"validate does not support submission kind: {kind!r}; "
                "use submit for this input"
            )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(str(exc))

    _print(
        {
            "valid": not errors,
            "kind": kind,
            "errors": errors,
            "warnings": warnings,
            **details,
        }
    )
    return 0 if not errors else 2


def _merge_image_candidates(
    draft: dict[str, Any],
    context: dict[str, Any],
    workspace: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[str]]:
    merged = json.loads(json.dumps(draft, ensure_ascii=False))
    merged_context = json.loads(json.dumps(context, ensure_ascii=False))
    evidence: dict[str, Any] = {
        "schema_version": 1,
        "context_id": str(context.get("context_id") or ""),
        "images": [],
    }
    images_path = workspace / "images.json"
    if not images_path.is_file():
        return merged, merged_context, evidence, []
    images = _load_json(images_path)
    image_items = images.get("images") or []
    if not image_items:
        return merged, merged_context, evidence, []

    errors: list[str] = []
    try:
        observations = _load_json(workspace / "image-observations.json")
    except (OSError, ValueError, json.JSONDecodeError):
        observations = {"images": []}
        errors.append("image observations are required before finalize")
    try:
        review = _load_json(workspace / "image-review.json")
    except (OSError, ValueError, json.JSONDecodeError):
        review = {"images": []}
        errors.append("human image review is required before finalize")

    observation_by_id = {
        str(item.get("image_id")): item
        for item in observations.get("images") or []
    }
    review_by_id = {
        str(item.get("image_id")): item
        for item in review.get("images") or []
    }
    if review.get("observations_sha256") != _sha_json(observations):
        errors.append("image review is stale for current observations")
    review_ready = not errors
    document = (merged_context.get("documents") or [{}])[0]
    doc_url = str(document.get("doc") or "")
    sections = document.setdefault("sections", [])
    existing_rules = merged.setdefault("rules", [])
    by_image_text: dict[tuple[str, str], int] = {}
    by_section_text: dict[tuple[str, str], int] = {}
    for index, rule in enumerate(existing_rules):
        if not isinstance(rule, dict):
            continue
        text_key = _normalize_text(rule.get("text"))
        image_id = str(rule.get("image_id") or "")
        if image_id:
            by_image_text[(image_id, text_key)] = index
        source = rule.get("source")
        if isinstance(source, dict) and source.get("section") and text_key:
            by_section_text[(str(source.get("section")), text_key)] = index
    valid_image_keys: set[tuple[str, str]] = set()

    for image in image_items:
        image_id = str(image.get("image_id") or "")
        observation = observation_by_id.get(image_id, {})
        decision = review_by_id.get(image_id, {})
        item_evidence: dict[str, Any] = {
            "image": image,
            "observation": observation,
            "review": decision,
            "derived_rule_ids": [],
        }
        if decision.get("decision") == "accept":
            transcript = _normalize_text(decision.get("confirmed_transcript_zh"))
            section_path = f"图片 {image_id}\uff08视觉转写\uff09"
            if transcript and not any(
                section.get("path") == section_path for section in sections
            ):
                sections.append(
                    {
                        "path": section_path,
                        "number": image_id,
                        "text": transcript,
                        "include": True,
                    }
                )
            for candidate in observation.get("candidate_rules") or []:
                if not isinstance(candidate, dict):
                    continue
                merged_rule = json.loads(json.dumps(candidate, ensure_ascii=False))
                merged_rule["source"] = {
                    "doc": doc_url,
                    "section": section_path,
                    "number": image_id,
                    "quote": transcript,
                    "quote_zh": transcript,
                    "kind": "inferred",
                }
                merged_rule["image_id"] = image_id
                text_key = _normalize_text(merged_rule.get("text"))
                valid_image_keys.add((image_id, text_key))
                index = by_image_text.get((image_id, text_key))
                if index is None:
                    index = by_section_text.get((section_path, text_key))
                if index is not None:
                    existing = existing_rules[index]
                    if (
                        isinstance(existing, dict)
                        and existing.get("rule_id")
                    ):
                        merged_rule["rule_id"] = existing["rule_id"]
                    existing_rules[index] = merged_rule
                else:
                    existing_rules.append(merged_rule)
                    index = len(existing_rules) - 1
                by_image_text[(image_id, text_key)] = index
                by_section_text[(section_path, text_key)] = index
        evidence["images"].append(item_evidence)
    if review_ready:
        merged["rules"] = [
            rule
            for rule in existing_rules
            if not (
                isinstance(rule, dict)
                and rule.get("image_id")
                and (
                    str(rule.get("image_id")),
                    _normalize_text(rule.get("text")),
                )
                not in valid_image_keys
            )
        ]
    return merged, merged_context, evidence, errors


def _unresolved_image_reasons(image_evidence: dict[str, Any]) -> list[tuple[str, list[str]]]:
    unresolved: list[tuple[str, list[str]]] = []
    for item in image_evidence.get("images") or []:
        image = item.get("image") or {}
        observation = item.get("observation") or {}
        review = item.get("review") or {}
        reasons: list[str] = []
        if image.get("status") != "fetched":
            reason = str(image.get("error") or "图片未成功获取")
            reasons.append(reason)
        if not observation.get("complete"):
            reasons.append("视觉观察不完整")
        uncertainty = [
            str(value)
            for value in observation.get("uncertainty") or []
            if str(value).strip()
        ]
        if uncertainty:
            reasons.append("存在不确定性\uff1a" + "\uff1b".join(uncertainty))
        if review.get("decision") == "defer":
            reasons.append("人工评审暂缓")
        elif not review.get("decision"):
            reasons.append("缺少人工评审决定")
        if reasons:
            unresolved.append(
                (str(image.get("image_id") or ""), reasons)
            )
    return unresolved


def _render_review(
    draft: dict[str, Any],
    evidence: dict[str, Any],
    status: str,
    warnings: list[str],
    image_evidence: dict[str, Any],
) -> str:
    lines = [
        "# rule-analysis 规则草稿评审",
        "",
        f"状态\uff1a{status}",
        "",
    ]
    unresolved_images = _unresolved_image_reasons(image_evidence)
    if unresolved_images:
        lines.extend(["## 未决图片", ""])
        for image_id, reasons in unresolved_images:
            reasons_text = "\uff1b".join(reasons)
            lines.append(f"- {image_id}\uff1a{reasons_text}")
        lines.append("")
    auto_ignored_images = [
        (
            str((item.get("image") or {}).get("image_id") or ""),
            str((item.get("review") or {}).get("reason") or ""),
        )
        for item in image_evidence.get("images") or []
        if (item.get("review") or {}).get("decision") == "ignore"
    ]
    if auto_ignored_images:
        lines.extend(["## 自动忽略图片", ""])
        for image_id, reason in auto_ignored_images:
            lines.append(f"- {image_id}\uff1a{reason or '非规则图片'}")
        lines.append("")
    if warnings:
        lines.extend(["## 校验警告", ""])
        lines.extend(f"- {item}" for item in warnings)
        lines.append("")
    evidence_by_id = {
        str(item.get("rule_id") or ""): item
        for item in evidence.get("rules") or []
    }
    lines.extend(
        [
        "## 输入摘要",
        "",
        str(draft.get("summary") or "无摘要"),
        "",
        ]
    )
    consistency = evidence.get("consistency") or {}
    if consistency:
        lines.extend(
            [
                "## 一致性扫描",
                "",
                str(consistency.get("summary") or "无摘要"),
                "",
            ]
        )
        for conflict in consistency.get("conflicts") or []:
            lines.append(
                "- "
                + str(conflict.get("topic") or "未命名冲突")
                + f"\uff08{conflict.get('kind') or ''}"
                + f"/{conflict.get('severity') or ''}\uff09"
                + f"\uff1a{conflict.get('reason') or ''}"
            )
        for question in consistency.get("questions") or []:
            lines.append(
                "- "
                + str(question.get("text") or "未命名问题")
                + f"\uff1a{question.get('impact') or question.get('reason') or ''}"
            )
        if not consistency.get("conflicts") and not consistency.get("questions"):
            lines.append("无冲突或待确认问题。")
        lines.append("")
    lines.extend(["## 规则", ""])
    rules = draft.get("rules") or []
    if not rules:
        lines.append("无。")
    for rule in rules:
        source = rule.get("source") or {}
        evidence_item = evidence_by_id.get(str(rule.get("rule_id") or ""), {})
        lines.extend(
            [
                f"### {rule.get('rule_id') or '未编号'}\uff1a{rule.get('text') or ''}",
                "",
                f"- 类型\uff1a{rule.get('type') or ''}",
                f"- 权威等级\uff1a{rule.get('authority') or ''}",
            ]
        )
        if source.get("kind") == "confirmed":
            lines.extend(
                [
                    f"- 来源\uff1a已确认决定 / {source.get('question_id') or source.get('section') or ''}",
                    f"- 确认人\uff1a{source.get('confirmed_by') or ''}",
                    f"- 确认时间\uff1a{source.get('confirmed_at') or ''}",
                    "",
                    "> 确认答案证据\uff1a" + str(source.get("quote") or ""),
                ]
            )
            based_on = source.get("based_on")
            if isinstance(based_on, dict) and based_on:
                lines.extend(
                    [
                        f"- 关联需求原文\uff1a{based_on.get('doc') or ''} / {based_on.get('section') or ''}",
                        "",
                        "> 关联原文证据\uff1a" + str(based_on.get("quote") or ""),
                    ]
                )
            lines.append("")
        else:
            lines.extend(
                [
                    f"- 来源\uff1a{source.get('doc') or ''} / {source.get('section') or ''}",
                    "",
                    "> 原文证据\uff1a" + str(source.get("quote") or ""),
                    ">",
                    "> 中文证据\uff1a"
                    + str(
                        evidence_item.get("quote_zh")
                        or source.get("quote")
                        or ""
                    ),
                    "",
                ]
            )
    for heading, key in (
        ("冲突", "conflicts"),
        ("待确认问题", "questions"),
        ("缺口", "gaps"),
    ):
        lines.extend([f"## {heading}", ""])
        items = draft.get(key) or []
        if not items:
            lines.append("无。")
        else:
            for item in items:
                lines.append(f"- {item.get('text') or item.get('topic') or item.get('desc') or item}")
        lines.append("")
    framework_conflicts = evidence.get("conflicts") or []
    if framework_conflicts:
        lines.extend(["## 框架级约束冲突", ""])
        lines.extend(
            f"- {item.get('topic')}\uff1a{item.get('reason')}"
            for item in framework_conflicts
        )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _issue_kind_bucket(kind: str) -> str:
    return kind


def _issue_with_change_fields(
    payload: dict[str, Any],
    source: dict[str, Any],
) -> dict[str, Any]:
    for key in ("change_reason", "supersedes_fingerprint"):
        value = str(source.get(key) or "").strip()
        if value:
            payload[key] = value
    return payload


def _issue_fingerprint(
    kind: str,
    text: str,
    related_rule_ids: list[str],
    source: str,
) -> str:
    return "IQ-" + _sha_json(
        {
            "kind": _issue_kind_bucket(kind),
            "text": _normalize_text(text),
            "related_rule_ids": sorted(set(related_rule_ids)),
            "source": _normalize_text(source),
        }
    )[:12]


def _display_doc_name(doc: str) -> str:
    value = str(doc or "").strip()
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme == "file":
        return Path(urllib.request.url2pathname(parsed.path)).name
    return value


def _evidence_location(entry: dict[str, Any]) -> str:
    doc = _display_doc_name(str(entry.get("doc") or ""))
    section = str(entry.get("section") or "").strip()
    if doc and section:
        return f"{doc}#{section}"
    return section or doc


def _issue_source_location(item: dict[str, Any]) -> str:
    locations = [
        location
        for location in (
            _evidence_location(entry)
            for entry in item.get("evidence") or []
            if isinstance(entry, dict)
        )
        if location
    ]
    if locations:
        return "\uff1b".join(dict.fromkeys(locations))
    source = str(item.get("source") or "").strip()
    if source and (
        "#" in source
        or source.startswith(("http://", "https://", "file://"))
        or any(
            source.lower().endswith(extension)
            for extension in (".md", ".txt", ".html", ".json")
        )
    ):
        return source
    return "未定位到原文"


def _collect_question_issues(
    workspace: Path,
    consistency: dict[str, Any],
    *,
    manifest: dict[str, Any] | None = None,
    baseline: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    draft_path = workspace / "rule-analysis.json"
    if not draft_path.is_file():
        draft_path = workspace / "rule-analysis.input.json"
    try:
        draft = _load_json(draft_path)
    except (OSError, ValueError, json.JSONDecodeError):
        draft = {}

    for item in draft.get("questions") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        related = [str(value) for value in item.get("related_rule_ids") or []]
        source = str(item.get("source") or "rule_analysis")
        issues.append(
            _issue_with_change_fields({
                "kind": "question",
                "text": text,
                "reason": str(item.get("reason") or ""),
                "impact": str(item.get("impact") or ""),
                "source": source,
                "suggested_resolution": str(
                    item.get("suggested_resolution") or ""
                ),
                "related_rule_ids": related,
                "blocking": (
                    item["blocking"]
                    if isinstance(item.get("blocking"), bool)
                    else True
                ),
                "fingerprint": _issue_fingerprint(
                    "question",
                    text,
                    related,
                    source,
                ),
            }, item)
        )

    for item in draft.get("conflicts") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("topic") or "").strip()
        if not text:
            continue
        related = [str(value) for value in item.get("rule_ids") or []]
        severity = str(item.get("severity") or "")
        source = "rule_analysis"
        issues.append(
            _issue_with_change_fields({
                "kind": "conflict",
                "text": text,
                "reason": f"{item.get('kind') or 'other'} / {severity}".strip(" /"),
                "impact": str(item.get("decision") or ""),
                "source": source,
                "suggested_resolution": str(
                    item.get("suggested_resolution") or ""
                ),
                "related_rule_ids": related,
                "blocking": severity != "minor",
                "fingerprint": _issue_fingerprint(
                    "conflict",
                    text,
                    related,
                    source,
                ),
            }, item)
        )

    for item in draft.get("gaps") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("desc") or "").strip()
        if not text:
            continue
        related = [str(value) for value in item.get("affected_rule_ids") or []]
        dimension = str(item.get("check_dimension") or "").strip()
        source = dimension or "gap"
        gap_kind = str(item.get("kind") or "implicit")
        raw_blocking = item.get("blocking")
        if isinstance(raw_blocking, bool):
            blocking = raw_blocking
        else:
            blocking = gap_kind == "document_structure" or (
                gap_kind == "missing"
                and dimension in BLOCKING_GAP_DIMENSIONS
            )
        issues.append(
            _issue_with_change_fields({
                "kind": "gap",
                "gap_kind": gap_kind,
                "text": text,
                "reason": str(item.get("reason") or ""),
                "impact": "",
                "source": source,
                "suggested_resolution": str(
                    item.get("suggested_resolution") or ""
                ),
                "check_dimension": dimension or None,
                "related_rule_ids": related,
                "blocking": blocking,
                "fingerprint": _issue_fingerprint("gap", text, related, source),
            }, item)
        )

    for item in consistency.get("questions") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        related = [str(value) for value in item.get("related_rule_ids") or []]
        source = "consistency"
        issues.append(
            _issue_with_change_fields({
                "kind": "question",
                "text": text,
                "reason": str(item.get("reason") or ""),
                "impact": str(item.get("impact") or ""),
                "source": source,
                "suggested_resolution": str(
                    item.get("suggested_resolution") or ""
                ),
                "related_rule_ids": related,
                "blocking": (
                    item["blocking"]
                    if isinstance(item.get("blocking"), bool)
                    else True
                ),
                "fingerprint": _issue_fingerprint(
                    "question",
                    text,
                    related,
                    source,
                ),
            }, item)
        )

    for item in consistency.get("conflicts") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("topic") or "").strip()
        if not text:
            continue
        related = [str(value) for value in item.get("rule_ids") or []]
        severity = str(item.get("severity") or "")
        source = "consistency"
        issues.append(
            _issue_with_change_fields({
                "kind": "conflict",
                "text": text,
                "reason": str(item.get("reason") or ""),
                "impact": severity,
                "source": source,
                "suggested_resolution": str(
                    item.get("suggested_resolution") or ""
                ),
                "related_rule_ids": related,
                "blocking": severity != "minor",
                "fingerprint": _issue_fingerprint(
                    "conflict",
                    text,
                    related,
                    source,
                ),
            }, item)
        )

    try:
        images = _load_json(workspace / "images.json").get("images") or []
        observations = {
            str(item.get("image_id") or ""): item
            for item in _load_json(workspace / "image-observations.json").get(
                "images"
            )
            or []
        }
        reviews = {
            str(item.get("image_id") or ""): item
            for item in _load_json(workspace / "image-review.json").get("images")
            or []
        }
    except (OSError, ValueError, json.JSONDecodeError):
        images = []
        observations = {}
        reviews = {}
    for image in images:
        if not isinstance(image, dict):
            continue
        image_id = str(image.get("image_id") or "")
        observation = observations.get(image_id) or {}
        review = reviews.get(image_id) or {}
        reasons: list[str] = []
        if image.get("status") != "fetched":
            reasons.append(str(image.get("error") or "图片未成功获取"))
        if observation and not observation.get("complete"):
            reasons.append("视觉观察不完整")
        reasons.extend(
            str(value)
            for value in observation.get("uncertainty") or []
            if str(value).strip()
        )
        if review.get("decision") == "defer":
            reasons.append("图片评审暂缓")
        elif images and observation and not review.get("decision"):
            reasons.append("缺少图片评审决定")
        if not reasons:
            continue
        text = f"图片 {image_id} 存在未决问题"
        source = image_id
        issues.append(
            {
                "kind": "image",
                "text": text,
                "reason": "\uff1b".join(reasons),
                "impact": "可能遗漏图片中的业务规则",
                "source": source,
                "related_rule_ids": [],
                "blocking": True,
                "fingerprint": _issue_fingerprint("image", text, [], source),
            }
        )

    def _merge_issue(existing: dict[str, Any], item: dict[str, Any]) -> None:
        existing["related_rule_ids"] = sorted(
            {
                *existing.get("related_rule_ids", []),
                *item.get("related_rule_ids", []),
            }
        )
        existing["source"] = "; ".join(
            sorted(
                {
                    *str(existing.get("source") or "").split("; "),
                    *str(item.get("source") or "").split("; "),
                }
            )
        )
        existing["blocking"] = bool(existing.get("blocking") or item.get("blocking"))
        for key in ("reason", "impact"):
            parts: list[str] = []
            for value in (str(existing.get(key) or ""), str(item.get(key) or "")):
                value = value.strip()
                if value and value not in parts:
                    parts.append(value)
            if parts:
                existing[key] = "\uff1b".join(parts)

        existing_suggestion = str(
            existing.get("suggested_resolution") or ""
        ).strip()
        item_suggestion = str(
            item.get("suggested_resolution") or ""
        ).strip()
        if len(item_suggestion) > len(existing_suggestion):
            existing["suggested_resolution"] = item_suggestion

    deduplicated: dict[str, dict[str, Any]] = {}
    for item in issues:
        fingerprint = str(item["fingerprint"])
        if fingerprint not in deduplicated:
            deduplicated[fingerprint] = item
            continue
        _merge_issue(deduplicated[fingerprint], item)

    # 只有 kind 与归一化文本都一致的条目才可合并；仅凭关联规则相同会把
    # 同一规则下的多个独立问题误并成一条。
    by_text: dict[tuple[Any, ...], dict[str, Any]] = {}
    for item in deduplicated.values():
        issue_kind = str(item.get("kind") or "")
        normalized_text = _normalize_text(item.get("text"))
        if issue_kind == "gap":
            key = (
                issue_kind,
                str(item.get("gap_kind") or ""),
                str(item.get("check_dimension") or ""),
                normalized_text,
            )
        else:
            key = (issue_kind, normalized_text)
        if key not in by_text:
            by_text[key] = item
            continue
        _merge_issue(by_text[key], item)

    ordered = sorted(
        by_text.values(),
        key=lambda item: (
            ["conflict", "question", "image", "gap"].index(str(item["kind"])),
            str(item["text"]),
        ),
    )
    baseline_issues = (
        {
            str(item.get("fingerprint") or ""): item
            for item in (baseline or {}).get("issues") or []
            if isinstance(item, dict) and item.get("fingerprint")
        }
        if baseline
        else {}
    )
    baseline_mode = bool(manifest and baseline)
    if baseline_mode:
        next_issue_seq = max(
            int((manifest or {}).get("next_issue_seq") or 1),
            _next_numeric_id((baseline or {}).get("issues") or [], "Q"),
        )
        used_issue_ids: set[str] = set()
        for item in ordered:
            fingerprint = str(item.get("fingerprint") or "")
            supersedes = str(
                item.get("supersedes_fingerprint") or ""
            ).strip()
            previous = baseline_issues.get(fingerprint) or (
                baseline_issues.get(supersedes) if supersedes else None
            )
            previous_id = str((previous or {}).get("id") or "")
            if previous_id and previous_id not in used_issue_ids:
                item["id"] = previous_id
                if (
                    previous
                    and previous.get("fingerprint")
                    and previous.get("fingerprint") != fingerprint
                ):
                    item["previous_fingerprint"] = str(
                        previous.get("fingerprint")
                    )
            else:
                while f"Q-{next_issue_seq:02d}" in used_issue_ids:
                    next_issue_seq += 1
                item["id"] = f"Q-{next_issue_seq:02d}"
                next_issue_seq += 1
            used_issue_ids.add(str(item["id"]))
        if manifest is not None:
            manifest["next_issue_seq"] = next_issue_seq
    else:
        for index, item in enumerate(ordered, start=1):
            item["id"] = f"Q-{index:02d}"

    rules_by_id: dict[str, dict[str, Any]] = {
        str(rule.get("rule_id") or ""): rule
        for rule in draft.get("rules") or []
        if isinstance(rule, dict)
    }
    consistency_rules_by_id: dict[str, dict[str, Any]] = {}
    try:
        consistency_input = _load_json(workspace / "consistency.input.json")
        consistency_rules_by_id = {
            str(rule.get("rule_id") or ""): rule
            for rule in consistency_input.get("rules") or []
            if isinstance(rule, dict)
        }
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    for item in ordered:
        evidence: list[dict[str, str]] = []
        seen: set[tuple[str, str, str]] = set()
        for rid in item.get("related_rule_ids") or []:
            rule_id = str(rid)
            rule = rules_by_id.get(rule_id)
            source = rule.get("source") if isinstance(rule, dict) else {}
            if not isinstance(source, dict):
                source = {}
            doc = str(source.get("doc") or "").strip()
            section = str(source.get("section") or "").strip()
            quote = str(source.get("quote") or "").strip()
            if not section:
                consistency_rule = consistency_rules_by_id.get(rule_id) or {}
                section = str(
                    consistency_rule.get("source_section") or ""
                ).strip()
            if not section and not quote:
                continue
            key = (doc, section, quote)
            if key in seen:
                continue
            seen.add(key)
            evidence.append(
                {
                    "rule_id": rule_id,
                    "doc": doc,
                    "section": section,
                    "quote": quote,
                }
            )
        item["evidence"] = evidence
        item["source_location"] = _issue_source_location(item)
    return ordered


def _question_recommended_action(item: dict[str, Any]) -> str:
    kind = str(item.get("kind") or "")
    blocking = bool(item.get("blocking"))
    if kind == "image":
        return "建议先完成图片评审"
    if kind in {"conflict", "gap"} and blocking:
        return "建议修改需求"
    if kind == "question" and blocking:
        return "建议直接确认"
    return "可暂缓"


def _question_suggested_resolution(item: dict[str, Any]) -> str:
    explicit = str(item.get("suggested_resolution") or "").strip()
    if explicit:
        return explicit
    kind = str(item.get("kind") or "")
    if kind == "image":
        return "建议先确认图片中的业务规则并完成图片评审。"
    if kind == "conflict":
        return "建议确认冲突双方的最终口径，并统一相关规则和需求原文。"
    if kind == "question":
        return "建议业务方明确该问题的最终口径，并写回需求原文后再定稿。"
    if kind == "gap":
        dimension = str(item.get("check_dimension") or "")
        suggestions = {
            "normal_flow": "建议补充正常流程的触发条件、处理结果和边界规则。",
            "exception_flow": "建议补充异常场景的处理结果、重试与兜底规则。",
            "boundary": "建议补充边界值、区间开闭与超限处理规则。",
            "permission": "建议补充可执行该操作的角色、数据范围与权限边界。",
            "concurrency": "建议补充并发提交时的锁、唯一约束或冲突处理规则。",
            "idempotency": "建议补充重复点击、重试与幂等键的处理规则。",
            "data_consistency": "建议补充数据一致性、审计日志及失败补偿规则。",
            "state_transition": "建议补充完整状态迁移表及非法迁移的拒绝规则。",
            "upstream_downstream": "建议补充上下游依赖、兼容策略与切换规则。",
            "input_validation": "建议补充字段必填性、格式、长度、字符集与校验失败处理。",
            "security": "建议补充敏感数据保护、鉴权与防泄露规则。",
            "performance": "建议补充数据量、并发量、响应时效与超时处理等可测量条件。",
        }
        return suggestions.get(
            dimension,
            "建议在需求原文中补充该缺口的明确规则与边界条件后再定稿。",
        )
    return "建议确认后补充到需求原文，再生成最终规则。"


def _build_review_recommendation(
    issues: list[dict[str, Any]],
    *,
    context_id: str,
    question_set_sha256: str,
    total_rule_count: int,
) -> dict[str, Any]:
    requirement_issues = [
        item for item in issues if item.get("kind") != "image"
    ]
    blocking_requirements = [
        item for item in requirement_issues if item.get("blocking")
    ]
    blocking_conflicts = [
        item for item in blocking_requirements if item.get("kind") == "conflict"
    ]
    blocking_images = [
        item
        for item in issues
        if item.get("kind") == "image" and item.get("blocking")
    ]
    gap_issues = [
        item for item in requirement_issues if item.get("kind") == "gap"
    ]
    blocking_gaps = [
        item for item in blocking_requirements if item.get("kind") == "gap"
    ]
    minor_conflicts = [
        item
        for item in requirement_issues
        if item.get("kind") == "conflict" and not item.get("blocking")
    ]
    revision_decisions = [
        item
        for item in issues
        if item.get("confirmation_status") == "needs_requirement_revision"
    ]
    deferred_decisions = [
        item
        for item in issues
        if item.get("confirmation_status") == "deferred"
    ]
    pending_decisions = [
        item
        for item in issues
        if item.get("confirmation_status") == "pending"
    ]
    issue_kinds = ("question", "conflict", "gap", "image")
    issue_counts = {
        kind: sum(1 for item in issues if item.get("kind") == kind)
        for kind in issue_kinds
    }
    blocking_issue_counts = {
        kind: sum(
            1
            for item in issues
            if item.get("kind") == kind and item.get("blocking")
        )
        for kind in issue_kinds
    }
    gap_dimensions: dict[str, int] = {}
    for item in gap_issues:
        dimension = str(item.get("check_dimension") or "").strip()
        if dimension:
            gap_dimensions[dimension] = gap_dimensions.get(dimension, 0) + 1
    affected_rule_ids = sorted(
        {
            str(rule_id)
            for item in requirement_issues
            for rule_id in item.get("related_rule_ids") or []
            if str(rule_id).strip()
        }
    )

    if revision_decisions:
        mode = "revise"
        reason = (
            f"已有 {len(revision_decisions)} 项问题标记为“需修改需求”；"
            "请先修改原需求文档并重新生成，不能进入确认定稿。"
        )
    elif not blocking_requirements and not blocking_images:
        mode = "complete"
        if gap_issues:
            reason = (
                f"没有阻塞问题；另有 {len(gap_issues)} 个非阻塞缺口/说明，"
                "已保留在清单中，可以输出最终规则。"
            )
        else:
            reason = "没有待确认的阻塞问题，可以输出最终规则。"
    elif blocking_conflicts or (
        len(blocking_requirements) > CONFIRM_RECOMMENDATION_MAX_ISSUES
    ):
        mode = "revise"
        reason = (
            f"存在 {len(blocking_requirements)} 个阻塞问题，"
            f"其中冲突 {len(blocking_conflicts)} 个；"
            "建议修改需求文档后重新生成。"
        )
    elif blocking_requirements:
        mode = "confirm"
        reason = (
            f"存在 {len(blocking_requirements)} 个局部阻塞问题，"
            "未发现阻塞性冲突；建议确认后重新生成最终规则。"
        )
    else:
        mode = "review_image"
        reason = "剩余阻塞项仅涉及图片，请先完成图片评审。"

    return {
        "schema_version": 1,
        "context_id": context_id,
        "question_set_sha256": question_set_sha256,
        "recommended_mode": mode,
        "advisory": True,
        "issue_count": len(issues),
        "blocking_issue_count": (
            len(blocking_requirements) + len(blocking_images)
        ),
        "blocking_requirement_issue_count": len(blocking_requirements),
        "blocking_conflict_count": len(blocking_conflicts),
        "gap_count": len(gap_issues),
        "blocking_gap_count": len(blocking_gaps),
        "minor_conflict_count": len(minor_conflicts),
        "revision_required_count": len(revision_decisions),
        "deferred_count": len(deferred_decisions),
        "pending_count": len(pending_decisions),
        "needs_requirement_revision": bool(revision_decisions),
        "issue_counts": issue_counts,
        "blocking_issue_counts": blocking_issue_counts,
        "gap_dimensions": gap_dimensions,
        "affected_rule_ids": affected_rule_ids,
        "total_rule_count": total_rule_count,
        "reason": reason,
    }


def _write_question_bundle(
    workspace: Path,
    manifest: dict[str, Any],
    consistency: dict[str, Any],
    confirmations: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        baseline = _load_baseline_snapshot(manifest)
        identity_baseline = (
            _load_current_baseline_snapshot(manifest) or baseline
        )
    except (OSError, ValueError, json.JSONDecodeError):
        baseline = {}
        identity_baseline = {}
    issues = _collect_question_issues(
        workspace,
        consistency,
        manifest=manifest,
        baseline=identity_baseline,
    )
    resolved_fingerprints = {
        str(value)
        for value in consistency.get("resolved_issue_fingerprints") or []
        if str(value).strip()
    }
    if resolved_fingerprints:
        issues = [
            item
            for item in issues
            if str(item.get("fingerprint") or "")
            not in resolved_fingerprints
        ]
    if (
        baseline
        and str(manifest.get("analysis_mode") or "initial")
        in BASELINE_ANALYSIS_MODES
    ):
        baseline_issue_fingerprints = {
            str(item.get("fingerprint") or "")
            for item in baseline.get("issues") or []
            if isinstance(item, dict)
        }
        try:
            normalized_draft = _load_json(workspace / "rule-analysis.json")
            changed_rule_ids = set(
                _changed_rule_ids(baseline, normalized_draft)
            )
        except (OSError, ValueError, json.JSONDecodeError):
            changed_rule_ids = set()
        image_changes = _baseline_image_changes(workspace, baseline)
        for item in issues:
            fingerprint = str(item.get("fingerprint") or "")
            if (
                fingerprint in baseline_issue_fingerprints
                or item.get("supersedes_fingerprint")
                or str(item.get("change_reason") or "").strip()
            ):
                continue
            if item.get("kind") == "image":
                image_id = str(item.get("source") or "")
                item["change_reason"] = image_changes.get(
                    image_id,
                    "图片评审未决状态发生变化",
                )
                continue
            related = {
                str(value)
                for value in item.get("related_rule_ids") or []
            }
            if related & changed_rule_ids:
                item["change_reason"] = "相关规则在本轮发生变化"
    if confirmations is None:
        confirmations = _load_confirmations(workspace)

    decision_records: list[dict[str, Any]] = []
    for item in confirmations.get("answers") or []:
        if not isinstance(item, dict):
            continue
        status = _confirmation_record_status(item)
        answer = _confirmation_answer_text(item)
        if status == "confirmed" and not answer:
            continue
        decision_records.append(
            {
                "id": str(
                    item.get("question_id") or item.get("id") or ""
                ),
                "kind": str(item.get("kind") or ""),
                "text": str(item.get("question") or item.get("text") or ""),
                "confirmation_status": status,
                "confirmation_status_label": _confirmation_status_label(
                    status
                ),
                "answer": answer,
                "confirmed_by": str(item.get("confirmed_by") or ""),
                "confirmed_at": str(item.get("confirmed_at") or ""),
                "fingerprint": str(item.get("fingerprint") or ""),
                "related_rule_ids": [
                    str(value)
                    for value in item.get("related_rule_ids") or []
                ],
                "note": str(item.get("note") or ""),
                "source_input": (
                    dict(item.get("source_input"))
                    if isinstance(item.get("source_input"), dict)
                    else {}
                ),
            }
        )
    confirmation_answers = [
        item
        for item in decision_records
        if item["confirmation_status"] == "confirmed"
    ]

    confirmed_by_fingerprint = {
        item["fingerprint"]: item
        for item in confirmation_answers
        if item["fingerprint"]
    }
    confirmed_by_text = {
        _normalize_text(item["text"]): item
        for item in confirmation_answers
        if _normalize_text(item["text"])
    }
    decisions_by_fingerprint = {
        item["fingerprint"]: item
        for item in decision_records
        if item["fingerprint"]
    }
    decisions_by_text = {
        _normalize_text(item["text"]): item
        for item in decision_records
        if _normalize_text(item["text"])
    }

    open_issues: list[dict[str, Any]] = []
    for item in issues:
        confirmation = confirmed_by_fingerprint.get(
            str(item.get("fingerprint") or "")
        ) or confirmed_by_text.get(_normalize_text(item.get("text")))
        if confirmation is not None:
            continue
        decision = decisions_by_fingerprint.get(
            str(item.get("fingerprint") or "")
        ) or decisions_by_text.get(_normalize_text(item.get("text")))
        enriched = dict(item)
        enriched["recommended_action"] = _question_recommended_action(item)
        enriched["suggested_resolution"] = _question_suggested_resolution(item)
        if decision:
            enriched.update(
                {
                    "confirmation_status": decision["confirmation_status"],
                    "confirmation_status_label": decision[
                        "confirmation_status_label"
                    ],
                    "confirmation_answer": decision["answer"],
                    "confirmation_reviewer": decision["confirmed_by"],
                    "confirmation_time": decision["confirmed_at"],
                    "confirmation_note": decision["note"],
                }
            )
        else:
            enriched.update(
                {
                    "confirmation_status": "pending",
                    "confirmation_status_label": "未确认",
                    "confirmation_answer": "",
                    "confirmation_reviewer": "",
                    "confirmation_time": "",
                    "confirmation_note": "",
                }
            )
        open_issues.append(enriched)

    question_set_sha256 = _sha_json(open_issues)
    try:
        draft = _load_json(workspace / "rule-analysis.json")
    except (OSError, ValueError, json.JSONDecodeError):
        draft = {}
    total_rule_count = len(draft.get("rules") or [])
    context_id = str(manifest.get("context_id") or "")
    recommendation = _build_review_recommendation(
        open_issues,
        context_id=context_id,
        question_set_sha256=question_set_sha256,
        total_rule_count=total_rule_count,
    )
    payload = {
        "schema_version": 1,
        "context_id": context_id,
        "requirement_id": str(manifest.get("requirement_id") or ""),
        "version_label": str(manifest.get("version_label") or ""),
        "content_sha256": str(manifest.get("content_sha256") or ""),
        "generated_at": _now(),
        "question_set_sha256": question_set_sha256,
        "issues": open_issues,
        "resolved": confirmation_answers,
        "confirmation_records": decision_records,
        "review_recommendation": recommendation,
    }
    _write_json(workspace / "待确认问题清单.json", payload)
    _write_json(workspace / "评审建议.json", recommendation)

    kind_labels = {
        "question": "待确认问题",
        "conflict": "冲突",
        "gap": "缺口",
        "image": "图片问题",
    }

    question_headers = list(QUESTION_WORKBOOK_HEADERS)
    question_rows: list[list[Any]] = []
    for item in open_issues:
        evidence_lines = [
            (
                f"{entry.get('rule_id') or '-'}\uff1a"
                f"{entry.get('quote') or ''}"
            )
            for entry in item.get("evidence") or []
            if str(entry.get("quote") or "").strip()
        ]
        question_rows.append(
            [
                item["id"],
                kind_labels.get(
                    str(item["kind"]),
                    str(item["kind"]),
                ),
                item["text"],
                item.get("reason") or "",
                item.get("impact") or "",
                ",".join(item.get("related_rule_ids") or []),
                item.get("source_location") or "未定位到原文",
                "\n".join(evidence_lines),
                "是" if item.get("blocking") else "否",
                item.get("fingerprint") or "",
                item.get("recommended_action")
                or _question_recommended_action(item),
                _question_suggested_resolution(item),
                item.get("confirmation_status_label") or "未确认",
                item.get("confirmation_answer") or "",
                item.get("confirmation_reviewer") or "",
                item.get("confirmation_note") or "",
            ]
        )
    _write_xlsx_rows(
        workspace / "待确认问题清单.xlsx",
        question_headers,
        question_rows,
        column_widths=QUESTION_WORKBOOK_WIDTHS,
        input_headers=QUESTION_WORKBOOK_INPUT_HEADERS,
        validation_lists={
            "确认状态": list(CONFIRMATION_STATUS_LABELS.values()),
        },
    )
    _remove_files(
        workspace,
        (
            "待确认问题清单.md",
            "questions.csv",
            "questions.xlsx",
            "questions.json",
            "questions.md",
            "review-recommendation.json",
            "version-comparison.json",
        ),
    )

    parent_value = str(manifest.get("parent_workspace") or "")
    if parent_value:
        parent_questions = Path(parent_value) / "待确认问题清单.json"
        if not parent_questions.is_file():
            parent_questions = Path(parent_value) / "questions.json"
        if parent_questions.is_file():
            try:
                previous = _load_json(parent_questions)
                previous_issues = {
                    str(item.get("fingerprint") or ""): item
                    for item in previous.get("issues") or []
                    if isinstance(item, dict)
                }
                current_issues = {
                    str(item.get("fingerprint") or ""): item
                    for item in open_issues
                }
                existing_comparison: dict[str, Any] = {}
                comparison_path = workspace / "版本对比.json"
                if comparison_path.is_file():
                    try:
                        existing_comparison = _load_json(comparison_path)
                    except (OSError, ValueError, json.JSONDecodeError):
                        existing_comparison = {}
                comparison = {
                    "schema_version": 1,
                    "parent_version": previous.get("version_label"),
                    "current_version": payload["version_label"],
                    "resolved": [
                        previous_issues[key]
                        for key in sorted(previous_issues.keys() - current_issues.keys())
                    ],
                    "new": [
                        current_issues[key]
                        for key in sorted(current_issues.keys() - previous_issues.keys())
                    ],
                    "persisting": [
                        current_issues[key]
                        for key in sorted(current_issues.keys() & previous_issues.keys())
                    ],
                }
                for carry_key in (
                    "schema_version",
                    "mode",
                    "parent_analysis_id",
                    "current_analysis_id",
                    "baseline_sha256",
                    "rules",
                    "issues",
                ):
                    if carry_key in existing_comparison:
                        comparison[carry_key] = existing_comparison[carry_key]
                _write_json(workspace / "版本对比.json", comparison)
            except (OSError, ValueError, json.JSONDecodeError):
                pass
    return payload


def _confirmation_header_key(value: Any) -> str:
    normalized = re.sub(r"[\s_-]+", "", str(value or "").strip().lower())
    aliases = {
        "id": "question_id",
        "questionid": "question_id",
        "question_id": "question_id",
        "编号": "question_id",
        "问题编号": "question_id",
        "fingerprint": "fingerprint",
        "指纹": "fingerprint",
        "问题指纹": "fingerprint",
        "answer": "answer",
        "回答": "answer",
        "确认方案": "answer",
        "确认结果": "answer",
        "确认答案": "answer",
        "confirmationstatus": "confirmation_status",
        "status": "confirmation_status",
        "状态": "confirmation_status",
        "确认状态": "confirmation_status",
        "confirmedby": "confirmed_by",
        "确认人": "confirmed_by",
        "confirmedat": "confirmed_at",
        # 保留旧版工作簿兼容；新表不再输出“确认时间”列。
        "确认时间": "confirmed_at",
        "note": "note",
        "备注": "note",
    }
    return aliases.get(normalized, "")


def _normalize_confirmation_status(value: Any) -> str:
    text = _normalize_text(value)
    if not text:
        return ""
    return CONFIRMATION_STATUS_VALUES.get(
        text,
        CONFIRMATION_STATUS_VALUES.get(text.lower(), text),
    )


def _confirmation_status_label(value: Any) -> str:
    status = _normalize_confirmation_status(value)
    return CONFIRMATION_STATUS_LABELS.get(status, str(value or "").strip())


def _confirmation_record_status(item: dict[str, Any]) -> str:
    raw_status = (
        item.get("confirmation_status")
        or item.get("status")
        or item.get("确认状态")
        or ""
    )
    status = _normalize_confirmation_status(raw_status)
    if status:
        return status
    if _normalize_text(
        item.get("answer")
        or item.get("确认方案")
        or item.get("回答")
        or ""
    ):
        # 旧版只有“回答”列或 answer 字段，填写即表示确认。
        return "confirmed"
    return "pending"


def _confirmation_answer_text(item: dict[str, Any]) -> str:
    return _normalize_text(
        item.get("answer")
        or item.get("确认方案")
        or item.get("回答")
        or ""
    )


def _confirmed_answers(
    confirmations: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not isinstance(confirmations, dict):
        return []
    confirmed: list[dict[str, Any]] = []
    for item in confirmations.get("answers") or []:
        if not isinstance(item, dict):
            continue
        if _confirmation_record_status(item) != "confirmed":
            continue
        answer = _confirmation_answer_text(item)
        if not answer:
            continue
        confirmed.append(
            {
                **item,
                "confirmation_status": "confirmed",
                "answer": answer,
            }
        )
    return confirmed


def _attach_confirmation_source(
    payload: dict[str, Any],
    path: Path,
) -> dict[str, Any]:
    payload = dict(payload)
    suffix = path.suffix.lower().lstrip(".")
    payload["source_input"] = {
        "file_name": path.name,
        "sha256": _file_sha256(path),
        "format": suffix or "unknown",
    }
    return payload


def _validate_confirmation_workbook_headers(
    rows: list[list[Any]],
) -> None:
    if not rows:
        raise ValueError(
            "待确认问题清单.xlsx 为空或缺少表头；"
            "请使用脚本生成的模板"
        )
    headers = [
        str(value or "").strip().lstrip("\ufeff")
        for value in rows[0]
    ]
    while headers and not headers[-1]:
        headers.pop()
    allowed = (
        QUESTION_WORKBOOK_HEADERS,
        LEGACY_QUESTION_WORKBOOK_HEADERS,
    )
    if headers not in allowed:
        raise ValueError(
            "待确认问题清单.xlsx 表头不符合脚本模板；"
            "请使用脚本生成的模板，不要改名、增删或重排列"
        )


def _confirmation_payload_from_rows(
    rows: list[list[Any]],
    questions: dict[str, Any],
) -> dict[str, Any]:
    if not rows:
        return {
            "schema_version": 1,
            "context_id": str(questions.get("context_id") or ""),
            "question_set_sha256": str(
                questions.get("question_set_sha256") or ""
            ),
            "answers": [],
        }
    headers = [_confirmation_header_key(value) for value in rows[0]]
    status_column_present = "confirmation_status" in headers
    answers: list[dict[str, Any]] = []
    input_keys = {
        "confirmation_status",
        "answer",
        "confirmed_by",
        "confirmed_at",
        "note",
    }
    for row in rows[1:]:
        values: dict[str, str] = {}
        for index, key in enumerate(headers):
            if key and index < len(row):
                values[key] = str(row[index] or "").strip()
        if not any(values.get(key, "") for key in input_keys):
            continue
        if status_column_present:
            status = _normalize_confirmation_status(
                values.get("confirmation_status")
            )
            answers.append(
                {
                    "question_id": values.get("question_id", ""),
                    "fingerprint": values.get("fingerprint", ""),
                    "confirmation_status": status,
                    "answer": values.get("answer", ""),
                    "confirmed_by": values.get("confirmed_by", ""),
                    "confirmed_at": values.get("confirmed_at", ""),
                    "note": values.get("note", ""),
                }
            )
            continue
        answer = values.get("answer", "")
        if not answer:
            continue
        answers.append(
            {
                "question_id": values.get("question_id", ""),
                "fingerprint": values.get("fingerprint", ""),
                "confirmation_status": "confirmed",
                "answer": answer,
                "confirmed_by": values.get("confirmed_by", ""),
                "confirmed_at": values.get("confirmed_at", ""),
                "note": values.get("note", ""),
            }
        )
    return {
        "schema_version": 1,
        "context_id": str(questions.get("context_id") or ""),
        "question_set_sha256": str(
            questions.get("question_set_sha256") or ""
        ),
        "status_column_present": status_column_present,
        "answers": answers,
    }


def _read_confirmations_input(
    path: Path,
    questions: dict[str, Any],
) -> dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        rows = _read_xlsx_rows(path)
        _validate_confirmation_workbook_headers(rows)
        return _attach_confirmation_source(
            _confirmation_payload_from_rows(
                rows,
                questions,
            ),
            path,
        )
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return _attach_confirmation_source(
                _confirmation_payload_from_rows(
                    [list(row) for row in csv.reader(handle)],
                    questions,
                ),
                path,
            )
    payload = _load_json(path)
    if not isinstance(payload, dict):
        raise TypeError("confirmation input must be a JSON object")
    return _attach_confirmation_source(payload, path)


def _reviewed_image_summaries(workspace: Path) -> list[dict[str, Any]]:
    review_path = workspace / "image-review.json"
    if not review_path.is_file():
        return []
    try:
        review = _load_json(review_path)
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    summaries: list[dict[str, Any]] = []
    for item in review.get("images") or []:
        if not isinstance(item, dict):
            continue
        summaries.append(
            {
                "image_id": str(item.get("image_id") or ""),
                "decision": str(item.get("decision") or ""),
                "confirmed_transcript_zh": str(
                    item.get("confirmed_transcript_zh") or ""
                ),
                "notes": str(item.get("notes") or ""),
                "decided_by": str(item.get("decided_by") or ""),
                "reason": str(item.get("reason") or ""),
            }
        )
    return summaries


def _build_confirmation_base(
    workspace: Path,
    context: dict[str, Any],
    existing_confirmations: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    draft_path = workspace / "rule-analysis.input.json"
    if not draft_path.is_file():
        draft_path = workspace / "rule-analysis.json"
    if not draft_path.is_file():
        draft_path = workspace / "confirmation-base.json"
    if not draft_path.is_file():
        return {}, {}, ["rule analysis is required before confirming"]
    try:
        draft = _load_json(draft_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {}, {}, [str(exc)]

    source_context = context
    if (
        draft_path.name == "confirmation-base.json"
        and (workspace / "confirmation-context.json").is_file()
    ):
        try:
            source_context = _load_json(
                workspace / "confirmation-context.json"
            )
        except (OSError, ValueError, json.JSONDecodeError):
            source_context = context
    merged_draft, merged_context, _, image_errors = (
        _merge_image_candidates(draft, source_context, workspace)
    )
    normalized, _, errors, _ = _normalize_rule_analysis(
        merged_draft,
        merged_context,
        existing_confirmations,
        enforce_sequential_ids=False,
    )
    if not errors and not image_errors:
        return normalized, merged_context, []

    normalized_path = workspace / "rule-analysis.json"
    if normalized_path.is_file():
        try:
            fallback = _load_json(normalized_path)
        except (OSError, ValueError, json.JSONDecodeError):
            fallback = {}
        if fallback:
            fallback_context = json.loads(
                json.dumps(context, ensure_ascii=False)
            )
            fallback_context["images"] = []
            if image_errors:
                fallback["rules"] = [
                    rule
                    for rule in fallback.get("rules") or []
                    if not (isinstance(rule, dict) and rule.get("image_id"))
                ]
            return fallback, fallback_context, []
    return {}, {}, [*image_errors, *errors]


def _filter_confirmed_issues(
    items: list[Any],
    kind: str,
    confirmations: dict[str, Any],
) -> list[Any]:
    confirmed_texts = {
        _normalize_text(item.get("question") or item.get("text"))
        for item in _confirmed_answers(confirmations)
        if _normalize_text(item.get("question") or item.get("text"))
    }
    filtered: list[Any] = []
    for item in items:
        if not isinstance(item, dict):
            filtered.append(item)
            continue
        if kind == "questions":
            text = item.get("text")
        elif kind == "gaps":
            text = item.get("desc")
        elif kind == "conflicts":
            text = item.get("topic")
        else:
            text = ""
        if _normalize_text(text) in confirmed_texts:
            continue
        filtered.append(item)
    return filtered


def _prepare_baseline_review_patch(
    workspace: Path,
    manifest: dict[str, Any],
    baseline: dict[str, Any],
    context: dict[str, Any],
    patch: dict[str, Any],
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    list[str],
    list[str],
    list[str],
    list[str],
    list[str],
    list[str],
]:
    errors: list[str] = []
    warnings: list[str] = []
    if patch.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if str(patch.get("context_id") or "") != str(
        context.get("context_id") or ""
    ):
        errors.append("patch context_id does not match collected context")
    if str(patch.get("baseline_sha256") or "") != str(
        baseline.get("baseline_sha256") or ""
    ):
        errors.append("patch baseline_sha256 does not match active baseline")
    rule_changes = patch.get("rule_changes")
    issue_changes = patch.get("issue_changes")
    if not isinstance(rule_changes, list):
        errors.append("rule_changes must be an array")
        rule_changes = []
    if not isinstance(issue_changes, list):
        errors.append("issue_changes must be an array")
        issue_changes = []
    if errors:
        return {}, {}, {}, errors, warnings, [], [], [], []

    baseline_draft = baseline.get("draft") or {}
    draft = {
        "schema_version": 1,
        "context_id": str(context.get("context_id") or ""),
        "summary": str(baseline_draft.get("summary") or ""),
        "rules": [
            json.loads(json.dumps(item, ensure_ascii=False))
            for item in baseline.get("rules") or []
            if isinstance(item, dict)
        ],
        "questions": json.loads(
            json.dumps(
                baseline_draft.get("questions") or [],
                ensure_ascii=False,
            )
        ),
        "gaps": json.loads(
            json.dumps(
                baseline_draft.get("gaps") or [],
                ensure_ascii=False,
            )
        ),
        "conflicts": json.loads(
            json.dumps(
                baseline_draft.get("conflicts") or [],
                ensure_ascii=False,
            )
        ),
        "removed_rules": [],
        "resolved_issues": [],
    }
    baseline_rules = {
        str(item.get("rule_id") or ""): item
        for item in draft["rules"]
        if item.get("rule_id")
    }
    removed_ids: list[str] = []
    update_ids: list[str] = []
    added_ids: list[str] = []
    for index, change in enumerate(rule_changes):
        if not isinstance(change, dict):
            errors.append(f"rule_changes[{index}] must be an object")
            continue
        action = str(change.get("action") or "")
        rule_id = str(change.get("rule_id") or "").strip()
        reason = str(change.get("change_reason") or "").strip()
        if action not in {"add", "modify", "remove"}:
            errors.append(
                f"rule_changes[{index}].action is unsupported: {action!r}"
            )
            continue
        if not reason:
            errors.append(
                f"rule_changes[{index}].change_reason is required"
            )
            continue
        if action == "add":
            if rule_id:
                errors.append(
                    f"rule_changes[{index}] add must omit rule_id"
                )
                continue
            rule = change.get("rule")
            if not isinstance(rule, dict):
                errors.append(
                    f"rule_changes[{index}].rule is required for add"
                )
                continue
            cloned = json.loads(json.dumps(rule, ensure_ascii=False))
            cloned.pop("rule_id", None)
            cloned["change_reason"] = reason
            draft["rules"].append(cloned)
            added_ids.append("(assigned)")
            continue
        if rule_id not in baseline_rules:
            errors.append(
                f"rule_changes[{index}] references unknown baseline rule: "
                f"{rule_id or '(empty)'}"
            )
            continue
        if baseline_rules[rule_id].get("image_id"):
            errors.append(
                f"rule_changes[{index}] cannot modify/resolve image-derived "
                f"rule in same-bundle review: {rule_id}"
            )
            continue
        if action == "remove":
            if rule_id in removed_ids:
                errors.append(
                    f"rule_changes[{index}] duplicates removal: {rule_id}"
                )
                continue
            draft["rules"] = [
                item
                for item in draft["rules"]
                if str(item.get("rule_id") or "") != rule_id
            ]
            draft["removed_rules"].append(
                {
                    "rule_id": rule_id,
                    "change_reason": reason,
                }
            )
            removed_ids.append(rule_id)
            continue
        if rule_id in update_ids:
            errors.append(
                f"rule_changes[{index}] duplicates modification: {rule_id}"
            )
            continue
        rule = change.get("rule")
        if not isinstance(rule, dict):
            errors.append(
                f"rule_changes[{index}].rule is required for modify"
            )
            continue
        cloned = json.loads(json.dumps(rule, ensure_ascii=False))
        cloned["rule_id"] = rule_id
        cloned["change_reason"] = reason
        for rule_index, current in enumerate(draft["rules"]):
            if str(current.get("rule_id") or "") == rule_id:
                draft["rules"][rule_index] = cloned
                break
        update_ids.append(rule_id)

    baseline_issues = {
        str(item.get("fingerprint") or ""): item
        for item in baseline.get("issues") or []
        if isinstance(item, dict) and item.get("fingerprint")
    }
    resolved_fingerprints: list[str] = []
    for index, change in enumerate(issue_changes):
        if not isinstance(change, dict):
            errors.append(f"issue_changes[{index}] must be an object")
            continue
        action = str(change.get("action") or "")
        kind = str(change.get("kind") or "")
        fingerprint = str(change.get("fingerprint") or "").strip()
        reason = str(change.get("change_reason") or "").strip()
        if action not in {"add", "modify", "resolve"}:
            errors.append(
                f"issue_changes[{index}].action is unsupported: {action!r}"
            )
            continue
        if kind not in {"question", "gap", "conflict"}:
            errors.append(
                f"issue_changes[{index}].kind is unsupported: {kind!r}"
            )
            continue
        if not reason:
            errors.append(
                f"issue_changes[{index}].change_reason is required"
            )
            continue
        if action in {"modify", "resolve"}:
            if not fingerprint:
                errors.append(
                    f"issue_changes[{index}].fingerprint is required for "
                    f"{action}"
                )
                continue
            if fingerprint not in baseline_issues:
                errors.append(
                    f"issue_changes[{index}] references unknown baseline issue: "
                    f"{fingerprint}"
                )
                continue
            if fingerprint in resolved_fingerprints:
                errors.append(
                    f"issue_changes[{index}] duplicates resolution: "
                    f"{fingerprint}"
                )
                continue
            resolved_fingerprints.append(fingerprint)
            draft["resolved_issues"].append(
                {
                    "fingerprint": fingerprint,
                    "change_reason": reason,
                }
            )
        if action == "resolve":
            continue
        issue = change.get("issue")
        if not isinstance(issue, dict):
            errors.append(
                f"issue_changes[{index}].issue is required for {action}"
            )
            continue
        cloned_issue = json.loads(json.dumps(issue, ensure_ascii=False))
        cloned_issue["change_reason"] = reason
        if action == "modify":
            cloned_issue["supersedes_fingerprint"] = fingerprint
        if kind == "question":
            draft["questions"].append(cloned_issue)
        elif kind == "gap":
            draft["gaps"].append(cloned_issue)
        else:
            draft["conflicts"].append(cloned_issue)

    if errors:
        return (
            draft,
            {},
            {},
            errors,
            warnings,
            update_ids,
            added_ids,
            removed_ids,
            resolved_fingerprints,
        )

    merged_draft, merged_context, _, image_errors = (
        _merge_image_candidates(
            draft,
            context,
            workspace,
        )
    )
    if image_errors:
        errors.extend(image_errors)
    id_state = {
        "next_rule_seq": max(
            int(manifest.get("next_rule_seq") or 1),
            _next_numeric_id(baseline.get("rules") or [], "BR"),
        )
    }
    normalized, evidence, normalize_errors, normalize_warnings = (
        _normalize_rule_analysis(
            merged_draft,
            merged_context,
            enforce_sequential_ids=False,
            baseline=baseline,
            id_state=id_state,
        )
    )
    errors.extend(normalize_errors)
    warnings.extend(normalize_warnings)
    if not errors:
        errors.extend(
            _validate_baseline_analysis(
                merged_draft,
                normalized,
                baseline,
                check_issues=False,
            )
        )
    if not errors:
        manifest["next_rule_seq"] = int(id_state["next_rule_seq"])
        merged_draft["rules"] = normalized["rules"]
    return (
        merged_draft,
        normalized,
        evidence,
        errors,
        warnings,
        update_ids,
        added_ids,
        removed_ids,
        resolved_fingerprints,
    )


def cmd_ingest_baseline_review(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if str(manifest.get("analysis_mode") or "initial") != "review":
        print(
            "BaselineReviewPatch requires `start --mode review`",
            file=sys.stderr,
        )
        return 2
    message = _committed_baseline_write_error(
        manifest,
        "baseline-review",
    )
    if message:
        print(message, file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    try:
        context = _load_json(workspace / "context.json")
        baseline = _load_baseline_snapshot(manifest)
        patch = _load_json(Path(args.input).expanduser())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if not baseline:
        print("baseline review requires an active baseline snapshot", file=sys.stderr)
        return 2

    (
        merged_draft,
        normalized,
        evidence,
        errors,
        warnings,
        update_ids,
        added_ids,
        removed_ids,
        resolved_fingerprints,
    ) = _prepare_baseline_review_patch(
        workspace,
        manifest,
        baseline,
        context,
        patch,
    )
    _write_json(
        workspace / "diagnostics.json",
        {
            "valid": not errors,
            "errors": errors,
            "warnings": warnings,
            "stage": "baseline_review",
        },
    )
    if errors:
        manifest["package_status"] = "incomplete"
        _set_stage(manifest, "rule_analysis", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"ingested": False, "errors": errors})
        return 2

    _write_json(workspace / "baseline-review.patch.json", patch)
    _write_json(workspace / "rule-analysis.input.json", merged_draft)
    _write_json(workspace / "rule-analysis.json", normalized)
    _write_json(workspace / "evidence.json", evidence)
    _record_stage_artifacts(
        manifest,
        "rule_analysis",
        workspace,
        (
            "baseline-review.patch.json",
            "rule-analysis.input.json",
            "rule-analysis.json",
            "evidence.json",
            "diagnostics.json",
        ),
    )
    _invalidate_rule_results(
        workspace,
        manifest,
        stages=("consistency", "validate", "finalize"),
    )
    _set_stage(manifest, "rule_analysis", "complete")
    manifest["resolved_issue_fingerprints"] = resolved_fingerprints
    consistency_prepared, consistency_errors = (
        _maybe_prepare_consistency_input(workspace, manifest, context)
    )
    _save_manifest(manifest_path, manifest)
    _print(
        {
            "ingested": True,
            "kind": "baseline_review",
            "rules": len(normalized.get("rules") or []),
            "updated_rules": len(update_ids),
            "added_rules": len(added_ids),
            "removed_rules": len(removed_ids),
            "resolved_issues": len(resolved_fingerprints),
            "consistency_input_prepared": consistency_prepared,
            "consistency_prepare_errors": consistency_errors,
            "next_stage": _next_stage(manifest),
        }
    )
    return 0


def _prepare_rule_patch(
    base: dict[str, Any],
    confirmation_context: dict[str, Any],
    confirmations: dict[str, Any],
    patch: dict[str, Any],
    *,
    manifest: dict[str, Any] | None = None,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    list[str],
    list[str],
    list[str],
    list[str],
    list[str],
]:
    errors: list[str] = []
    warnings: list[str] = []
    if patch.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if str(patch.get("context_id") or "") != str(
        base.get("context_id") or ""
    ):
        errors.append("patch context_id does not match confirmation base")
    raw_updates = patch.get("rule_updates", [])
    raw_removals = patch.get("rule_removals", [])
    if not isinstance(raw_updates, list):
        errors.append("rule_updates must be an array")
        raw_updates = []
    if not isinstance(raw_removals, list):
        errors.append("rule_removals must be an array")
        raw_removals = []
    for field in ("questions", "gaps", "conflicts"):
        if field in patch and not isinstance(patch.get(field), list):
            errors.append(f"{field} must be an array when provided")
    if errors:
        return {}, {}, {}, errors, warnings, [], [], []

    base_rules = [
        json.loads(json.dumps(rule, ensure_ascii=False))
        for rule in base.get("rules") or []
        if isinstance(rule, dict)
    ]
    by_id = {
        str(rule.get("rule_id") or ""): index
        for index, rule in enumerate(base_rules)
    }
    image_rule_ids = {
        str(rule.get("rule_id") or "")
        for rule in base_rules
        if rule.get("image_id")
    }
    removed_ids: list[str] = []
    for raw_id in raw_removals:
        rule_id = str(raw_id or "")
        if rule_id in image_rule_ids:
            errors.append(
                f"image-derived rule cannot be removed by confirmation patch: "
                f"{rule_id}"
            )
        elif rule_id not in by_id:
            errors.append(f"unknown rule_id in rule_removals: {rule_id}")
        elif rule_id in removed_ids:
            errors.append(f"duplicate rule_id in rule_removals: {rule_id}")
        else:
            removed_ids.append(rule_id)
    if errors:
        return {}, {}, {}, errors, warnings, [], [], removed_ids

    removed_set = set(removed_ids)
    rules = [
        rule
        for rule in base_rules
        if str(rule.get("rule_id") or "") not in removed_set
    ]
    by_id = {
        str(rule.get("rule_id") or ""): index
        for index, rule in enumerate(rules)
    }
    update_ids: list[str] = []
    added_ids: list[str] = []
    for index, item in enumerate(raw_updates):
        if not isinstance(item, dict):
            errors.append(f"rule_updates[{index}] must be an object")
            continue
        if item.get("image_id"):
            errors.append(
                f"rule_updates[{index}] cannot manage image-derived rules"
            )
            continue
        rule_id = str(item.get("rule_id") or "")
        if rule_id and rule_id in image_rule_ids:
            errors.append(
                f"image-derived rule cannot be updated by confirmation patch: "
                f"{rule_id}"
            )
            continue
        if rule_id and rule_id in removed_set:
            errors.append(
                f"rule_id appears in both rule_updates and rule_removals: "
                f"{rule_id}"
            )
            continue
        if rule_id and rule_id in update_ids:
            errors.append(f"duplicate rule_id in rule_updates: {rule_id}")
            continue
        if rule_id and rule_id in by_id:
            rules[by_id[rule_id]] = item
            update_ids.append(rule_id)
        else:
            rules.append(item)
            if rule_id:
                by_id[rule_id] = len(rules) - 1
            added_ids.append(rule_id or "(assigned)")
    if errors:
        return {}, {}, {}, errors, warnings, update_ids, added_ids, removed_ids

    merged_draft = {
        "schema_version": 1,
        "context_id": str(base.get("context_id") or ""),
        "summary": str(patch.get("summary") or base.get("summary") or ""),
        "rules": rules,
        "questions": _filter_confirmed_issues(
            patch.get("questions", base.get("questions") or []),
            "questions",
            confirmations,
        ),
        "gaps": _filter_confirmed_issues(
            patch.get("gaps", base.get("gaps") or []),
            "gaps",
            confirmations,
        ),
        "conflicts": _filter_confirmed_issues(
            patch.get("conflicts", base.get("conflicts") or []),
            "conflicts",
            confirmations,
        ),
    }
    confirmation_baseline = (
        _load_baseline_snapshot(manifest) if manifest else {}
    )
    confirmation_id_state = (
        {
            "next_rule_seq": max(
                int(manifest.get("next_rule_seq") or 1),
                _next_numeric_id(
                    confirmation_baseline.get("rules") or [],
                    "BR",
                ),
            )
        }
        if confirmation_baseline
        else None
    )
    normalized, evidence, normalize_errors, warnings = (
        _normalize_rule_analysis(
            merged_draft,
            confirmation_context,
            confirmations,
            enforce_sequential_ids=False,
            baseline=confirmation_baseline or None,
            id_state=confirmation_id_state,
            reassign_unlisted_rule_ids=True,
        )
    )
    errors.extend(normalize_errors)
    known_ids = {
        str(rule.get("rule_id") or "")
        for rule in normalized.get("rules") or []
        if isinstance(rule, dict)
    }
    for index, item in enumerate(normalized.get("questions") or []):
        unknown = sorted(
            str(value)
            for value in item.get("related_rule_ids") or []
            if str(value) not in known_ids
        )
        if unknown:
            errors.append(
                f"questions[{index}] references removed rule ids: {unknown}"
            )
    for index, item in enumerate(normalized.get("gaps") or []):
        unknown = sorted(
            str(value)
            for value in item.get("affected_rule_ids") or []
            if str(value) not in known_ids
        )
        if unknown:
            errors.append(
                f"gaps[{index}] references removed rule ids: {unknown}"
            )
    for index, item in enumerate(normalized.get("conflicts") or []):
        unknown = sorted(
            str(value)
            for value in item.get("rule_ids") or []
            if str(value) not in known_ids
        )
        if unknown:
            errors.append(
                f"conflicts[{index}] references removed rule ids: {unknown}"
            )
    return (
        merged_draft,
        normalized,
        evidence,
        errors,
        warnings,
        update_ids,
        added_ids,
        removed_ids,
    )


def cmd_ingest_rule_patch(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    try:
        base = _load_json(workspace / "confirmation-base.json")
        confirmation_context = _load_json(
            workspace / "confirmation-context.json"
        )
        confirmations = _load_confirmations(workspace)
        patch = _load_json(Path(args.input).expanduser())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    errors: list[str] = []
    if patch.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if str(patch.get("context_id") or "") != str(
        base.get("context_id") or ""
    ):
        errors.append("patch context_id does not match confirmation base")
    raw_updates = patch.get("rule_updates", [])
    raw_removals = patch.get("rule_removals", [])
    if not isinstance(raw_updates, list):
        errors.append("rule_updates must be an array")
        raw_updates = []
    if not isinstance(raw_removals, list):
        errors.append("rule_removals must be an array")
        raw_removals = []
    for field in ("questions", "gaps", "conflicts"):
        if field in patch and not isinstance(patch.get(field), list):
            errors.append(f"{field} must be an array when provided")
    if errors:
        _print({"ingested": False, "errors": errors})
        return 2

    base_rules = [
        json.loads(json.dumps(rule, ensure_ascii=False))
        for rule in base.get("rules") or []
        if isinstance(rule, dict)
    ]
    by_id = {
        str(rule.get("rule_id") or ""): index
        for index, rule in enumerate(base_rules)
    }
    image_rule_ids = {
        str(rule.get("rule_id") or "")
        for rule in base_rules
        if rule.get("image_id")
    }
    removed_ids: list[str] = []
    for raw_id in raw_removals:
        rule_id = str(raw_id or "")
        if rule_id in image_rule_ids:
            errors.append(
                f"image-derived rule cannot be removed by confirmation patch: "
                f"{rule_id}"
            )
        elif rule_id not in by_id:
            errors.append(f"unknown rule_id in rule_removals: {rule_id}")
        elif rule_id in removed_ids:
            errors.append(f"duplicate rule_id in rule_removals: {rule_id}")
        else:
            removed_ids.append(rule_id)
    if errors:
        _print({"ingested": False, "errors": errors})
        return 2

    removed_set = set(removed_ids)
    rules = [
        rule
        for rule in base_rules
        if str(rule.get("rule_id") or "") not in removed_set
    ]
    by_id = {
        str(rule.get("rule_id") or ""): index
        for index, rule in enumerate(rules)
    }
    update_ids: list[str] = []
    added_ids: list[str] = []
    for index, item in enumerate(raw_updates):
        if not isinstance(item, dict):
            errors.append(f"rule_updates[{index}] must be an object")
            continue
        if item.get("image_id"):
            errors.append(
                f"rule_updates[{index}] cannot manage image-derived rules"
            )
            continue
        rule_id = str(item.get("rule_id") or "")
        if rule_id and rule_id in image_rule_ids:
            errors.append(
                f"image-derived rule cannot be updated by confirmation patch: "
                f"{rule_id}"
            )
            continue
        if rule_id and rule_id in removed_set:
            errors.append(
                f"rule_id appears in both rule_updates and rule_removals: "
                f"{rule_id}"
            )
            continue
        if rule_id and rule_id in update_ids:
            errors.append(f"duplicate rule_id in rule_updates: {rule_id}")
            continue
        if rule_id and rule_id in by_id:
            rules[by_id[rule_id]] = item
            update_ids.append(rule_id)
        else:
            rules.append(item)
            if rule_id:
                by_id[rule_id] = len(rules) - 1
            added_ids.append(rule_id or "(assigned)")
    if errors:
        _print({"ingested": False, "errors": errors})
        return 2

    merged_draft = {
        "schema_version": 1,
        "context_id": str(base.get("context_id") or ""),
        "summary": str(patch.get("summary") or base.get("summary") or ""),
        "rules": rules,
        "questions": _filter_confirmed_issues(
            patch.get("questions", base.get("questions") or []),
            "questions",
            confirmations,
        ),
        "gaps": _filter_confirmed_issues(
            patch.get("gaps", base.get("gaps") or []),
            "gaps",
            confirmations,
        ),
        "conflicts": _filter_confirmed_issues(
            patch.get("conflicts", base.get("conflicts") or []),
            "conflicts",
            confirmations,
        ),
    }
    confirmation_baseline = _load_baseline_snapshot(manifest)
    confirmation_id_state = (
        {
            "next_rule_seq": max(
                int(manifest.get("next_rule_seq") or 1),
                _next_numeric_id(
                    confirmation_baseline.get("rules") or [],
                    "BR",
                ),
            )
        }
        if confirmation_baseline
        else None
    )
    normalized, evidence, normalize_errors, warnings = (
        _normalize_rule_analysis(
            merged_draft,
            confirmation_context,
            confirmations,
            enforce_sequential_ids=False,
            baseline=confirmation_baseline or None,
            id_state=confirmation_id_state,
            reassign_unlisted_rule_ids=True,
        )
    )
    errors.extend(normalize_errors)
    known_ids = {
        str(rule.get("rule_id") or "")
        for rule in normalized.get("rules") or []
        if isinstance(rule, dict)
    }
    for index, item in enumerate(normalized.get("questions") or []):
        unknown = sorted(
            str(value)
            for value in item.get("related_rule_ids") or []
            if str(value) not in known_ids
        )
        if unknown:
            errors.append(
                f"questions[{index}] references removed rule ids: {unknown}"
            )
    for index, item in enumerate(normalized.get("gaps") or []):
        unknown = sorted(
            str(value)
            for value in item.get("affected_rule_ids") or []
            if str(value) not in known_ids
        )
        if unknown:
            errors.append(
                f"gaps[{index}] references removed rule ids: {unknown}"
            )
    for index, item in enumerate(normalized.get("conflicts") or []):
        unknown = sorted(
            str(value)
            for value in item.get("rule_ids") or []
            if str(value) not in known_ids
        )
        if unknown:
            errors.append(
                f"conflicts[{index}] references removed rule ids: {unknown}"
            )

    diagnostics = {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "stage": "rule_analysis_patch",
    }
    _write_json(workspace / "diagnostics.json", diagnostics)
    if errors:
        manifest["package_status"] = "incomplete"
        _set_stage(manifest, "rule_analysis", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"ingested": False, "errors": errors})
        return 2

    _write_json(workspace / "rule-analysis.input.json", merged_draft)
    _write_json(workspace / "rule-analysis.json", normalized)
    _write_json(workspace / "evidence.json", evidence)
    _record_stage_artifacts(
        manifest,
        "rule_analysis",
        workspace,
        (
            "confirmation-base.json",
            "confirmation-context.json",
            "确认记录.json",
            "rule-analysis.input.json",
            "rule-analysis.json",
            "evidence.json",
            "diagnostics.json",
            "prompt/rule-analysis.md",
            "schema/rule-analysis-patch.schema.json",
        ),
    )
    _invalidate_rule_results(
        workspace,
        manifest,
        stages=("consistency", "validate", "finalize"),
    )
    _set_stage(manifest, "rule_analysis", "complete")
    if confirmation_id_state is not None:
        manifest["next_rule_seq"] = int(
            confirmation_id_state["next_rule_seq"]
        )
    manifest["confirmation_patch"] = {
        "status": "applied",
        "updated_rules": len(update_ids),
        "added_rules": len(added_ids),
        "removed_rules": len(removed_ids),
    }
    resolved_fingerprints = {
        str(value)
        for value in manifest.get("resolved_issue_fingerprints") or []
        if str(value).strip()
    }
    resolved_reasons = {
        str(key): str(value)
        for key, value in (
            manifest.get("resolved_issue_reasons") or {}
        ).items()
        if str(key).strip()
    }
    for item in _confirmed_answers(confirmations):
        fingerprint = str(item.get("fingerprint") or "").strip()
        if not fingerprint:
            continue
        resolved_fingerprints.add(fingerprint)
        answer = _confirmation_answer_text(item)
        if answer:
            resolved_reasons[fingerprint] = f"已确认：{answer[:400]}"
    manifest["resolved_issue_fingerprints"] = sorted(
        resolved_fingerprints
    )
    if resolved_reasons:
        manifest["resolved_issue_reasons"] = resolved_reasons
    _save_manifest(manifest_path, manifest)
    context = _load_json(workspace / "context.json")
    consistency_input_prepared, consistency_prepare_errors = (
        _maybe_prepare_consistency_input(workspace, manifest, context)
    )
    if consistency_input_prepared:
        _save_manifest(manifest_path, manifest)
    _print(
        {
            "ingested": True,
            "rules": len(normalized.get("rules") or []),
            "updated_rules": update_ids,
            "added_rules": added_ids,
            "removed_rules": removed_ids,
            "warnings": warnings,
            "consistency_input_prepared": consistency_input_prepared,
            "consistency_prepare_errors": consistency_prepare_errors,
            "next_stage": _next_stage(manifest),
        }
    )
    return 0


def cmd_confirm(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    try:
        context = _load_json(workspace / "context.json")
        questions_path = workspace / "待确认问题清单.json"
        if not questions_path.is_file():
            questions_path = workspace / "questions.json"
        questions = _load_json(questions_path)
        payload = _read_confirmations_input(
            Path(args.input).expanduser(),
            questions,
        )
        existing = _load_confirmations(workspace)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    errors: list[str] = []
    if payload.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    context_id = str(context.get("context_id") or "")
    payload_context_id = str(payload.get("context_id") or "")
    if payload_context_id and payload_context_id != context_id:
        errors.append("confirmation context_id does not match workspace")
    current_question_hash = str(questions.get("question_set_sha256") or "")
    payload_question_hash = str(payload.get("question_set_sha256") or "")
    if payload_question_hash and payload_question_hash != current_question_hash:
        errors.append("confirmation question_set_sha256 is stale")

    current_issues = [
        item
        for item in questions.get("issues") or []
        if isinstance(item, dict)
    ]
    by_fingerprint = {
        str(item.get("fingerprint") or ""): item
        for item in current_issues
        if item.get("fingerprint")
    }
    by_id = {
        str(item.get("id") or ""): item
        for item in current_issues
        if item.get("id")
    }
    if not current_issues:
        errors.append("no open questions are available to confirm")

    default_reviewer = str(
        getattr(args, "reviewer", "") or payload.get("confirmed_by") or ""
    ).strip()
    default_note = str(
        getattr(args, "note", "") or payload.get("note") or ""
    ).strip()
    status_column_present = bool(payload.get("status_column_present"))
    source_input = (
        dict(payload.get("source_input"))
        if isinstance(payload.get("source_input"), dict)
        else {}
    )
    valid_statuses = set(CONFIRMATION_STATUS_LABELS)
    normalized_answers: list[dict[str, Any]] = []
    seen_fingerprints: set[str] = set()
    existing_by_fingerprint = {
        str(item.get("fingerprint") or ""): item
        for item in existing.get("answers") or []
        if isinstance(item, dict) and item.get("fingerprint")
    }
    for index, item in enumerate(payload.get("answers") or []):
        where = f"answers[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{where} must be an object")
            continue
        raw_status = (
            item.get("confirmation_status")
            or item.get("status")
            or item.get("确认状态")
            or ""
        )
        confirmation_status = _normalize_confirmation_status(raw_status)
        answer = _confirmation_answer_text(item)
        note = str(item.get("note") or default_note).strip()
        provided_at = str(
            item.get("confirmed_at") or payload.get("confirmed_at") or ""
        ).strip()
        if not any(
            [
                str(raw_status or "").strip(),
                answer,
                str(item.get("confirmed_by") or "").strip(),
                provided_at,
                note,
            ]
        ):
            continue
        if not confirmation_status:
            if status_column_present or str(raw_status or "").strip():
                errors.append(
                    f"{where}.confirmation_status must be one of: "
                    "未确认, 已确认, 需修改需求, 暂缓"
                )
                continue
            if answer:
                # 兼容旧版只有 answer/回答 的确认 JSON。
                confirmation_status = "confirmed"
            else:
                errors.append(f"{where}.confirmation_status is required")
                continue
        if confirmation_status not in valid_statuses:
            errors.append(
                f"{where}.confirmation_status is unsupported: "
                f"{confirmation_status!r}"
            )
            continue
        fingerprint = str(
            item.get("fingerprint") or item.get("question_fingerprint") or ""
        ).strip()
        question_id = str(
            item.get("question_id") or item.get("id") or ""
        ).strip()
        fingerprint_issue = by_fingerprint.get(fingerprint) if fingerprint else None
        id_issue = by_id.get(question_id) if question_id else None
        if fingerprint and fingerprint_issue is None:
            errors.append(
                f"{where}.fingerprint is not in the current question set"
            )
            continue
        if question_id and id_issue is None:
            errors.append(
                f"{where}.question_id is not in the current question set"
            )
            continue
        if (
            fingerprint_issue is not None
            and id_issue is not None
            and fingerprint_issue.get("fingerprint") != id_issue.get("fingerprint")
        ):
            errors.append(
                f"{where} fingerprint and question_id refer to different issues"
            )
            continue
        issue = fingerprint_issue or id_issue
        if issue is None:
            errors.append(
                f"{where} requires a question_id or fingerprint from the current question set"
            )
            continue
        if issue.get("kind") == "image":
            errors.append(
                f"{where} refers to an image issue; use `review` instead"
            )
            continue
        issue_fingerprint = str(issue.get("fingerprint") or "")
        if issue_fingerprint in seen_fingerprints:
            errors.append(
                f"{where} duplicates confirmation for {issue_fingerprint}"
            )
            continue
        seen_fingerprints.add(issue_fingerprint)
        reviewer = str(item.get("confirmed_by") or default_reviewer).strip()
        existing_record = existing_by_fingerprint.get(
            issue_fingerprint, {}
        )
        if confirmation_status == "confirmed":
            if not answer:
                errors.append(
                    f"{where}.answer must not be empty when "
                    "confirmation_status is 已确认"
                )
                continue
            if not reviewer:
                errors.append(
                    f"{where}.confirmed_by is required when "
                    "confirmation_status is 已确认 (or pass --reviewer)"
                )
                continue
            existing_confirmed_at = (
                str(existing_record.get("confirmed_at") or "").strip()
                if _confirmation_record_status(existing_record)
                == "confirmed"
                else ""
            )
            confirmed_at = provided_at or existing_confirmed_at or _now()
        else:
            confirmed_at = provided_at
        if (
            confirmation_status == "needs_requirement_revision"
            and not note
        ):
            errors.append(
                f"{where}.note must describe the required requirement "
                "change when confirmation_status is 需修改需求"
            )
            continue
        normalized_answers.append(
            {
                "fingerprint": issue_fingerprint,
                "question_id": str(issue.get("id") or ""),
                "question": str(issue.get("text") or ""),
                "kind": str(issue.get("kind") or ""),
                "related_rule_ids": [
                    str(value)
                    for value in issue.get("related_rule_ids") or []
                ],
                "question_set_sha256": current_question_hash,
                "confirmation_status": confirmation_status,
                "confirmation_status_label": _confirmation_status_label(
                    confirmation_status
                ),
                "answer": answer,
                "confirmed_by": reviewer,
                "confirmed_at": confirmed_at,
                "note": note,
                "recorded_at": _now(),
                "source_input": source_input,
            }
        )

    if not normalized_answers and not errors:
        errors.append("at least one confirmation decision is required")
    if errors:
        _print({"confirmed": False, "errors": errors})
        return 2

    merged_answers: dict[str, dict[str, Any]] = {}
    for item in existing.get("answers") or []:
        if not isinstance(item, dict):
            continue
        fingerprint = str(item.get("fingerprint") or "")
        if fingerprint:
            record = dict(item)
            status = _confirmation_record_status(record)
            record["confirmation_status"] = status
            record["confirmation_status_label"] = _confirmation_status_label(
                status
            )
            answer = _confirmation_answer_text(record)
            if answer:
                record["answer"] = answer
            merged_answers[fingerprint] = record
    for item in normalized_answers:
        merged_answers[item["fingerprint"]] = item
    answers_list = list(merged_answers.values())
    confirmed_records = _confirmed_answers({"answers": answers_list})
    revision_records = [
        item
        for item in answers_list
        if _confirmation_record_status(item) == "needs_requirement_revision"
    ]
    deferred_records = [
        item
        for item in answers_list
        if _confirmation_record_status(item) == "deferred"
    ]
    pending_records = [
        item
        for item in answers_list
        if _confirmation_record_status(item) == "pending"
    ]
    now = _now()
    latest_confirmed = confirmed_records[-1] if confirmed_records else {}
    confirmations = {
        "schema_version": 1,
        "context_id": context_id,
        "updated_at": now,
        "source_input": source_input,
        "confirmed_by": str(latest_confirmed.get("confirmed_by") or ""),
        "confirmed_at": str(latest_confirmed.get("confirmed_at") or ""),
        "note": default_note,
        "summary": {
            "recorded": len(answers_list),
            "confirmed": len(confirmed_records),
            "needs_requirement_revision": len(revision_records),
            "deferred": len(deferred_records),
            "pending": len(pending_records),
        },
        "answers": answers_list,
    }
    requested_confirmation = any(
        item["confirmation_status"] == "confirmed"
        for item in normalized_answers
    )
    patch_requested = requested_confirmation and not revision_records
    base_analysis: dict[str, Any] = {}
    base_context: dict[str, Any] = {}
    if patch_requested:
        base_analysis, base_context, base_errors = _build_confirmation_base(
            workspace,
            context,
            existing,
        )
        if base_errors:
            _print({"confirmed": False, "errors": base_errors})
            return 2

    _write_json(workspace / "确认记录.json", confirmations)
    _remove_files(workspace, ("confirmations.json",))

    if not patch_requested:
        if revision_records:
            _remove_files(
                workspace,
                (
                    "最终规则.json",
                    "最终规则.md",
                    "rules.final.json",
                    "rules.final.md",
                ),
            )
        _remove_files(
            workspace,
            ("confirmation-base.json", "confirmation-context.json"),
        )
        for relative_path in (
            "prompt/rule-analysis.md",
            "prompt/rule-analysis.full.md",
            "schema/rule-analysis-patch.schema.json",
        ):
            (workspace / relative_path).unlink(missing_ok=True)
        manifest["confirmations"] = {
            **confirmations["summary"],
            "updated_at": now,
        }
        manifest["confirmation_patch"] = {
            "available": False,
            "answers": 0,
        }
        _set_stage(
            manifest,
            "collect" if revision_records else "finalize",
            "pending",
        )
        if revision_records:
            recommendation = dict(manifest.get("review_recommendation") or {})
            recommendation.update(
                {
                    "recommended_mode": "revise",
                    "needs_requirement_revision": True,
                    "reason": (
                        "存在问题被标记为“需修改需求”；请修改原需求文档后"
                        "重新运行 start，不能直接对旧工作区执行 collect。"
                    ),
                }
            )
            manifest["review_recommendation"] = recommendation
        manifest["package_status"] = "incomplete"
        _save_manifest(manifest_path, manifest)
        if revision_records:
            _print(
                {
                    "confirmed": False,
                    "recorded": len(normalized_answers),
                    "total_records": len(answers_list),
                    "needs_requirement_revision": True,
                    "next_stage": "collect",
                    "next_action": {
                        "stage": "collect",
                        "kind": "requirement_revision",
                        "description": (
                            "请修改原需求文档后重新运行 requirement-refiner。"
                            "状态为“需修改需求”的问题不能进入确认定稿。"
                        ),
                    },
                    "workspace": str(workspace),
                }
            )
        else:
            _print(
                {
                    "confirmed": False,
                    "recorded": len(normalized_answers),
                    "total_records": len(answers_list),
                    "pending": len(pending_records),
                    "deferred": len(deferred_records),
                    "next_stage": "confirm",
                    "next_action": {
                        "stage": "confirm",
                        "kind": "resolve_open_issues",
                        "description": (
                            "继续在待确认问题清单.xlsx 中处理状态为"
                            "“未确认”或“暂缓”的问题。"
                        ),
                    },
                    "workspace": str(workspace),
                }
            )
        return 0

    _invalidate_rule_results(
        workspace,
        manifest,
        stages=("rule_analysis", "consistency", "validate", "finalize"),
        remove_rule_analysis_evidence=True,
    )
    _remove_files(workspace, ("rule-analysis.input.json",))
    _write_json(workspace / "confirmation-base.json", base_analysis)
    confirmation_context = json.loads(
        json.dumps(base_context, ensure_ascii=False)
    )
    confirmation_context["images"] = []
    confirmation_context["reviewed_images"] = _reviewed_image_summaries(
        workspace
    )
    _write_json(
        workspace / "confirmation-context.json",
        confirmation_context,
    )
    _write_confirmation_patch_prompt(workspace)
    _write_text(
        workspace / "prompt" / "rule-analysis.full.md",
        _prompt_markdown(
            context,
            _rule_analysis_schema(),
            _image_schema(),
            confirmations,
        ),
    )
    _record_stage_artifacts(
        manifest,
        "rule_analysis",
        workspace,
        (
            "确认记录.json",
            "confirmation-base.json",
            "confirmation-context.json",
            "schema/rule-analysis-patch.schema.json",
            "prompt/rule-analysis.md",
            "prompt/rule-analysis.full.md",
        ),
    )
    manifest["confirmations"] = {
        **confirmations["summary"],
        "updated_at": now,
    }
    manifest["confirmation_patch"] = {
        "available": True,
        "answers": len(confirmed_records),
    }
    _save_manifest(manifest_path, manifest)
    _print(
        {
            "confirmed": True,
            "answers": len(normalized_answers),
            "confirmed_answers": len(confirmed_records),
            "total_confirmations": len(confirmed_records),
            "needs_requirement_revision": False,
            "next_stage": _next_stage(manifest),
            "next_action": {
                "stage": "rule_analysis",
                "kind": "rule_patch",
                "prompt": "prompt/rule-analysis.md",
                "full_analysis_prompt": "prompt/rule-analysis.full.md",
                "description": (
                    "Apply confirmed decisions to affected rules and submit "
                    "a RuleAnalysisPatch."
                ),
            },
            "workspace": str(workspace),
        }
    )
    return 0


def cmd_finalize(args: argparse.Namespace) -> int:
    try:
        manifest_path, manifest = _load_manifest(args.workspace)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    workspace = Path(args.workspace).expanduser().resolve()
    archive_requested = bool(getattr(args, "archive", False))
    archive_reviewer = str(getattr(args, "reviewer", "") or "").strip()
    archive_note = str(
        getattr(args, "note", "")
        or "确认问题后按现状归档\uff0c不修改需求文档。"
    ).strip()
    _remove_files(
        workspace,
        (
            "规则草稿.json",
            "规则草稿.md",
            "最终规则.json",
            "最终规则.md",
            "archive.json",
            "rules.draft.json",
            "rules.draft.md",
            "rules.final.json",
            "rules.final.md",
        ),
    )
    try:
        context = _load_json(workspace / "context.json")
        draft = _load_json(workspace / "rule-analysis.input.json")
        confirmations = _load_confirmations(workspace)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        manifest["package_status"] = "incomplete"
        _set_stage(manifest, "validate", "failed")
        _set_stage(manifest, "finalize", "failed")
        _save_manifest(manifest_path, manifest)
        print(str(exc), file=sys.stderr)
        return 2

    merged_draft, merged_context, image_evidence, image_errors = (
        _merge_image_candidates(draft, context, workspace)
    )
    finalize_baseline = (
        _load_baseline_snapshot(manifest)
        if str(manifest.get("analysis_mode") or "initial")
        in BASELINE_ANALYSIS_MODES
        else {}
    )
    normalized, evidence, errors, warnings = _normalize_rule_analysis(
        merged_draft,
        merged_context,
        confirmations,
        enforce_sequential_ids=False,
    )
    errors.extend(image_errors)
    evidence_by_image: dict[str, list[str]] = {}
    for item in evidence.get("rules") or []:
        image_id = str(item.get("image_id") or "")
        if image_id:
            evidence_by_image.setdefault(image_id, []).append(
                str(item.get("rule_id") or "")
            )
    for item in image_evidence.get("images") or []:
        image_id = str((item.get("image") or {}).get("image_id") or "")
        item["derived_rule_ids"] = evidence_by_image.get(image_id, [])
    image_incomplete = bool(_unresolved_image_reasons(image_evidence))
    current_consistency = _consistency_payload(
        normalized,
        context,
        manifest=manifest,
        baseline=finalize_baseline or None,
    )
    current_consistency_hash = _consistency_input_hash(current_consistency)
    try:
        prepared_consistency = _load_json(workspace / "consistency.input.json")
        consistency_scan = _load_json(workspace / "consistency.scan.json")
    except (OSError, ValueError, json.JSONDecodeError):
        prepared_consistency = {}
        consistency_scan = {}
        errors.append("consistency scan is required before finalize")
    if prepared_consistency and prepared_consistency.get("input_sha256") != current_consistency_hash:
        errors.append("consistency scan is stale for the current rule set")
    if consistency_scan and consistency_scan.get("input_sha256") != current_consistency_hash:
        errors.append("consistency scan hash does not match the current rule set")
    question_bundle = _write_question_bundle(
        workspace,
        manifest,
        consistency_scan,
        confirmations,
    )
    if archive_requested and not archive_reviewer:
        errors.append("--reviewer is required when using --archive")
    diagnostics = {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "stage": "finalize",
    }
    _write_json(workspace / "diagnostics.json", diagnostics)
    _write_json(workspace / "context.merged.json", merged_context)
    _write_json(workspace / "image-evidence.json", image_evidence)
    _set_stage(
        manifest,
        "image_review",
        "pending" if image_incomplete else "complete",
    )
    _set_stage(manifest, "validate", "complete" if not errors else "failed")

    if errors:
        manifest["package_status"] = "invalid"
        _set_stage(manifest, "finalize", "failed")
        _save_manifest(manifest_path, manifest)
        _print({"finalized": False, "errors": errors})
        return 2

    open_issues = list(question_bundle.get("issues") or [])
    blocking_open_issues = [
        item for item in open_issues if item.get("blocking")
    ]
    needs_requirement_revision = any(
        item.get("confirmation_status") == "needs_requirement_revision"
        for item in open_issues
    )
    confirmation_count = len(_confirmed_answers(confirmations))
    _write_json(workspace / "规则草稿.json", normalized)
    evidence["consistency"] = consistency_scan
    _write_json(workspace / "evidence.json", evidence)
    archive_record: dict[str, Any] = {}
    if archive_requested:
        archive_record = {
            "schema_version": 1,
            "context_id": str(context.get("context_id") or ""),
            "requirement_id": str(manifest.get("requirement_id") or ""),
            "version_label": str(manifest.get("version_label") or ""),
            "archived_at": _now(),
            "archived_by": archive_reviewer,
            "note": archive_note,
            "decision": "accepted_without_requirement_revision",
            "open_issues": open_issues,
            "confirmations_applied": confirmation_count,
            "question_set_sha256": question_bundle.get(
                "question_set_sha256"
            ),
        }
        normalized["archive"] = {
            "archived_at": archive_record["archived_at"],
            "archived_by": archive_reviewer,
            "note": archive_note,
            "decision": archive_record["decision"],
        }
        _write_json(workspace / "归档记录.json", archive_record)
        _write_json(workspace / "规则草稿.json", normalized)
    package_status = (
        "archived"
        if archive_requested
        else (
            "incomplete"
            if (
                image_incomplete
                or blocking_open_issues
                or needs_requirement_revision
            )
            else "complete"
        )
    )
    review_text = _render_review(
        normalized,
        evidence,
        package_status,
        warnings,
        image_evidence,
    )
    if archive_record:
        review_text += (
            "\n## 归档决定\n\n"
            f"- 归档人\uff1a{archive_reviewer}\n"
            f"- 归档说明\uff1a{archive_note}\n"
            f"- 未改版需求文档\uff0c保留未决问题 {len(archive_record['open_issues'])} 项\n"
        )
    _write_text(
        workspace / "规则草稿.md",
        review_text,
    )
    if package_status == "complete":
        _write_json(workspace / "最终规则.json", normalized)
        _write_text(workspace / "最终规则.md", review_text)
    else:
        _remove_files(
            workspace,
            (
                "最终规则.json",
                "最终规则.md",
                "rules.final.json",
                "rules.final.md",
            ),
        )
    _record_stage_artifacts(
        manifest,
        "validate",
        workspace,
        ("diagnostics.json",),
    )
    _record_stage_artifacts(
        manifest,
        "finalize",
        workspace,
        (
            "规则草稿.json",
            "规则草稿.md",
            "最终规则.json",
            "最终规则.md",
            "evidence.json",
            "context.merged.json",
            "image-evidence.json",
            "diagnostics.json",
            "待确认问题清单.json",
            "待确认问题清单.xlsx",
            "评审建议.json",
            "确认记录.json",
            "版本对比.json",
            "归档记录.json",
        ),
    )
    if archive_record:
        manifest["archive"] = {
            "archived_at": archive_record["archived_at"],
            "archived_by": archive_reviewer,
            "note": archive_note,
            "decision": archive_record["decision"],
            "open_issue_count": len(open_issues),
            "confirmations_applied": confirmation_count,
        }
    manifest["review_recommendation"] = (
        question_bundle.get("review_recommendation") or {}
    )
    manifest["confirmations"] = {
        "applied": confirmation_count,
    }
    manifest["package_status"] = package_status
    _set_stage(
        manifest,
        "finalize",
        "complete" if package_status in {"complete", "archived"} else "incomplete",
    )
    _write_baseline_snapshot(workspace, manifest, question_bundle)
    _save_manifest(manifest_path, manifest)
    _print(
        {
            "finalized": True,
            "package_status": package_status,
            "archived": bool(archive_record),
            "open_issues": len(open_issues),
            "blocking_open_issues": len(blocking_open_issues),
            "resolved_issues": len(question_bundle.get("resolved") or []),
            "confirmations": confirmation_count,
            "final_rules": package_status == "complete",
            "needs_requirement_revision": needs_requirement_revision,
            "recommended_mode": (
                question_bundle.get("review_recommendation") or {}
            ).get("recommended_mode"),
            "workspace": str(workspace),
        }
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rules_skill",
        description="Portable requirement rule-analysis Skill",
    )
    commands = parser.add_subparsers(
        dest="command",
        required=True,
        metavar="{install,start,status,submit,validate,review,confirm,finish}",
    )

    install = commands.add_parser("install", help="install the portable Skill")
    install.add_argument(
        "--target",
        required=True,
        help="target skills root; creates requirement-refiner below it",
    )
    install.add_argument(
        "--agent",
        choices=("generic", "claude", "codex"),
        default="generic",
        help="installation adapter; all adapters use the same implementation",
    )
    install.set_defaults(handler=cmd_install)

    start = commands.add_parser(
        "start",
        help="initialize and collect a new analysis in one step",
    )
    start.add_argument(
        "--project",
        help="workspace root; defaults to the current working directory",
    )
    start.add_argument("--input", required=True, help="document URL or local path")
    start.add_argument(
        "--knowledge-base",
        action="append",
        default=[],
        help=(
            "optional knowledge base document, URL, or directory; repeat the "
            "option to provide multiple sources"
        ),
    )
    start.add_argument(
        "--requirement-id",
        help="optional directory-name override; defaults to the document title",
    )
    start.add_argument(
        "--name",
        dest="requirement_name",
        help="optional display-name override; defaults to the document title",
    )
    start.add_argument(
        "--analysis-id",
        help="legacy explicit analysis identifier; bypasses requirement versioning",
    )
    start.add_argument(
        "--force",
        action="store_true",
        help="re-collect an existing analysis",
    )
    start.add_argument(
        "--mode",
        choices=sorted(START_MODES),
        default="auto",
        help=(
            "analysis mode: auto reuses an identical bundle, review creates "
            "a baseline patch run, full forces baseline-aware recalculation"
        ),
    )
    start.add_argument(
        "--reason",
        help="required reason when forcing full recalculation of the same bundle",
    )
    start.set_defaults(handler=cmd_start)

    submit = commands.add_parser(
        "submit",
        help="submit rule-analysis, rule patch, images, consistency scan, chunk, or review JSON",
    )
    submit.add_argument("--workspace", required=True, help="analysis workspace")
    submit.add_argument(
        "--input",
        action="append",
        required=True,
        help="submission JSON; repeat for chunk results",
    )
    submit.add_argument(
        "--kind",
        choices=(
            "auto",
            "combined",
            "rule_analysis",
            "rule_patch",
            "baseline_review",
            "images",
            "consistency",
            "chunks",
            "review",
        ),
        default="auto",
        help=(
            "submission kind; auto detects from JSON, including rule_patch "
            "and baseline_review"
        ),
    )
    submit.add_argument(
        "--no-auto-review",
        action="store_true",
        help="disable automatic image review after rule-analysis/images ingestion",
    )
    submit.set_defaults(handler=cmd_submit)
    validate = commands.add_parser(
        "validate",
        help="validate a candidate JSON without changing workspace state",
    )
    validate.add_argument("--workspace", required=True, help="analysis workspace")
    validate.add_argument(
        "--input",
        required=True,
        help=(
            "candidate rule-analysis, rule_patch, baseline_review, "
            "combined, images, or consistency JSON"
        ),
    )
    validate.add_argument(
        "--kind",
        choices=(
            "auto",
            "rule_analysis",
            "rule_patch",
            "baseline_review",
            "combined",
            "images",
            "consistency",
        ),
        default="auto",
        help="candidate kind; auto detects from JSON",
    )
    validate.set_defaults(handler=cmd_validate)

    init = commands.add_parser("init")
    init.add_argument("--project", required=True, help="project root")
    init.add_argument("--input", required=True, help="document URL or local path")
    init.add_argument(
        "--knowledge-base",
        action="append",
        default=[],
        help="optional knowledge base document, URL, or directory",
    )
    init.add_argument("--analysis-id", help="stable analysis identifier")
    init.set_defaults(handler=cmd_init)

    status = commands.add_parser("status", help="show analysis workspace status")
    status.add_argument("--workspace", help="analysis workspace")
    status.add_argument(
        "--project",
        help="workspace root for requirement lookup; defaults to the current directory",
    )
    status.add_argument("--requirement", help="requirement id")
    status.add_argument("--name", help="requirement display name or partial name")
    status.add_argument("--source", help="requirement source path or URL")
    status.add_argument("--version", type=int, help="requirement version number")
    status.set_defaults(handler=cmd_status)

    resume = commands.add_parser("resume")
    resume.add_argument("--workspace", required=True, help="analysis workspace")
    resume.set_defaults(handler=cmd_resume)

    collect = commands.add_parser("collect")
    collect.add_argument("--workspace", required=True, help="analysis workspace")
    collect.add_argument(
        "--force",
        action="store_true",
        help="re-collect the source and invalidate downstream artifacts",
    )
    collect.set_defaults(handler=cmd_collect)

    plan_chunks = commands.add_parser(
        "plan-rule-chunks",
    )
    plan_chunks.add_argument("--workspace", required=True, help="analysis workspace")
    plan_chunks.add_argument("--max-chars", type=int, default=12_000)
    plan_chunks.add_argument(
        "--force",
        action="store_true",
        help="regenerate chunks and invalidate downstream artifacts",
    )
    plan_chunks.set_defaults(handler=cmd_plan_rule_analysis_chunks)

    merge_chunks = commands.add_parser(
        "merge-rule-chunks",
    )
    merge_chunks.add_argument("--workspace", required=True, help="analysis workspace")
    merge_chunks.add_argument(
        "--input",
        action="append",
        required=True,
        help="chunk rule-analysis JSON; repeat for each chunk",
    )
    merge_chunks.set_defaults(handler=cmd_merge_rule_analysis_chunks)

    ingest = commands.add_parser("ingest-rules")
    ingest.add_argument("--workspace", required=True, help="analysis workspace")
    ingest.add_argument("--input", required=True, help="rule-analysis JSON file")
    ingest.add_argument(
        "--no-auto-review",
        action="store_true",
        help="disable automatic image review",
    )
    ingest.set_defaults(handler=cmd_ingest_rule_analysis)

    ingest_images = commands.add_parser(
        "ingest-images",
    )
    ingest_images.add_argument("--workspace", required=True, help="analysis workspace")
    ingest_images.add_argument("--input", required=True, help="image observations JSON")
    ingest_images.add_argument(
        "--no-auto-review",
        action="store_true",
        help="disable automatic image review",
    )
    ingest_images.set_defaults(handler=cmd_ingest_images)

    prepare_consistency = commands.add_parser(
        "prepare-consistency",
    )
    prepare_consistency.add_argument("--workspace", required=True, help="analysis workspace")
    prepare_consistency.set_defaults(handler=cmd_prepare_consistency)

    ingest_consistency = commands.add_parser(
        "ingest-consistency",
    )
    ingest_consistency.add_argument("--workspace", required=True, help="analysis workspace")
    ingest_consistency.add_argument("--input", required=True, help="consistency scan JSON file")
    ingest_consistency.set_defaults(handler=cmd_ingest_consistency)

    review_images = commands.add_parser(
        "review-images",
    )
    review_images.add_argument("--workspace", required=True, help="analysis workspace")
    review_images.add_argument("--input", help="image review JSON")
    review_images.add_argument("--reviewer", help="reviewer name for batch mode")
    review_images.add_argument(
        "--decision",
        choices=("accept", "reject", "defer"),
        help="apply one decision to every image",
    )
    review_images.add_argument(
        "--policy",
        choices=("auto", "manual", "rule-bearing-only"),
        help="auto reviews images; manual requires decisions",
    )
    review_images.set_defaults(handler=cmd_review_images)

    review = commands.add_parser(
        "review",
        help="review images (shortcut for review-images)",
    )
    review.add_argument("--workspace", required=True, help="analysis workspace")
    review.add_argument("--input", help="image review JSON")
    review.add_argument("--reviewer", help="reviewer name for batch mode")
    review.add_argument(
        "--decision",
        choices=("accept", "reject", "defer"),
        help="apply one decision to every review-required image",
    )
    review.add_argument(
        "--policy",
        choices=("auto", "manual", "rule-bearing-only"),
        help="auto reviews images; manual requires decisions",
    )
    review.set_defaults(handler=cmd_review_images)

    confirm = commands.add_parser(
        "confirm",
        help="ingest confirmed answers and prepare rule regeneration",
    )
    confirm.add_argument("--workspace", required=True, help="analysis workspace")
    confirm.add_argument(
        "--input",
        required=True,
        help="confirmation JSON or filled 待确认问题清单.xlsx",
    )
    confirm.add_argument(
        "--reviewer",
        help="confirmer name; may be omitted when the input provides confirmed_by",
    )
    confirm.add_argument(
        "--note",
        help="optional decision note applied to confirmation records",
    )
    confirm.set_defaults(handler=cmd_confirm)

    finalize = commands.add_parser("finalize")
    finalize.add_argument("--workspace", required=True, help="analysis workspace")
    finalize.add_argument(
        "--archive",
        action="store_true",
        help="archive confirmed open issues without revising the requirement document",
    )
    finalize.add_argument("--reviewer", help="archive reviewer name")
    finalize.add_argument("--note", help="archive decision note")
    finalize.set_defaults(handler=cmd_finalize)

    finish = commands.add_parser(
        "finish",
        help="render the review package (shortcut for finalize)",
    )
    finish.add_argument("--workspace", required=True, help="analysis workspace")
    finish.add_argument(
        "--archive",
        action="store_true",
        help="archive confirmed open issues without revising the requirement document",
    )
    finish.add_argument("--reviewer", help="archive reviewer name")
    finish.add_argument("--note", help="archive decision note")
    finish.set_defaults(handler=cmd_finalize)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
