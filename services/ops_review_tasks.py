"""Individual operations checks derived from saved validation evidence."""

from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from typing import Any

from services.ops_presentation import (
    _anomaly_pages,
    _finding_from_group,
    _load_ops_ai_assessments,
    rule_to_code,
)
from services.reviewer import PROCESSING_QUALITY_RULES, SEVERITY_ORDER

CATEGORIES = ("evidence", "internal", "documents")
RESOLVED = {"checked", "exception_confirmed"}
_OWNER_RULES = {"INDEX_MAPPING_SUSPECTED", "AUTO_OWNER_UNRESOLVED", "AUTO_OWNER_LOW_CONFIDENCE"}

_ACTIONS = {
    "evidence": (
        "Compare the cited evidence with the trusted record.",
        "दिए गए साक्ष्य की विश्वसनीय रिकॉर्ड से तुलना करें।",
    ),
    "internal": (
        "Check the applicable requirement and the internal record.",
        "लागू शर्त और आंतरिक रिकॉर्ड जाँचें।",
    ),
    "documents": (
        "Check the submitted files before requesting this document.",
        "यह दस्तावेज़ माँगने से पहले जमा की गई फ़ाइलें जाँचें।",
    ),
    "owner": (
        "Check who owns this document, then revisit the linked identity checks.",
        "दस्तावेज़ किसका है यह जाँचें, फिर संबंधित पहचान जाँचें देखें।",
    ),
    "quality": (
        "Inspect the original page to confirm its contents.",
        "जानकारी की पुष्टि के लिए मूल पृष्ठ देखें।",
    ),
}


def _digest(content: Any) -> str:
    return hashlib.sha256(
        json.dumps(content, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def _decode(value: Any) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _category(rule: str, code: str, pages: list[int]) -> str:
    if code == "MISSING_DOCUMENT":
        return "documents"
    if rule.startswith(("APPLICABILITY_UNKNOWN", "SYSTEM_VALUE_UNKNOWN", "STATUS_UNVERIFIABLE")):
        return "internal"
    return "evidence" if pages else "internal"


def _field(rule: str) -> str | None:
    value = re.sub(r"^(TRUSTED_|CROSS_DOCUMENT_)", "", rule)
    match = re.fullmatch(r"(.+?)_(?:MISMATCH|NOT_FOUND|NOT_READABLE)", value)
    return match[1].lower().replace("_", " ") if match else None


def _label(value: Any) -> str | None:
    if value is None:
        return None
    return str(value).replace("_", " ").strip() or None


def _task_groups(rows: list[dict], spans: list[dict], upload: dict) -> list[dict]:
    """Combine repeated observations only inside the same source document and person."""
    starts = [member["internal_page_start"] for member in spans]
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        evidence = _decode(row.get("evidence_json"))
        row = {**row, "evidence_json": evidence}
        context = _decode(evidence.get("review_context"))
        rule = str(row.get("rule_id") or "")
        if not rule or rule == "MATCH":
            continue
        pages = sorted({p for p in _anomaly_pages(row) if p > 0})
        if type(evidence.get("page")) is int and evidence["page"] > 0:
            pages = sorted(set([*pages, evidence["page"]]))
        role_match = re.search(r"_(primary|coapplicant_\d+|guarantor_\d+)$", rule, re.I)
        person = (
            context.get("person_id")
            or context.get("applicant_role")
            or (role_match[1].lower() if role_match else None)
        )
        field = context.get("field_name") or _field(rule)
        sources = []
        for page in pages:
            index = bisect_right(starts, page) - 1
            if index >= 0 and page <= spans[index]["internal_page_end"]:
                member = spans[index]
                sources.append(
                    {
                        "page": page,
                        "filename": member["original_filename"],
                        "source_page": page - starts[index] + 1,
                        "source_document_id": member["source_document_id"],
                    }
                )
            elif not spans and upload.get("original_filename"):
                sources.append(
                    {
                        "page": page,
                        "filename": upload["original_filename"],
                        "source_page": page,
                        "source_document_id": None,
                    }
                )
        member_ids = {s["source_document_id"] for s in sources}
        # For a single merged PDF the original document boundary can be unknown.
        # In that case keep each page's decision independent.
        scope = (
            ("member", next(iter(member_ids)))
            if len(member_ids) == 1
            and None not in member_ids
            and len(sources) == len(pages)
            and (person or rule in PROCESSING_QUALITY_RULES)
            else ("pages", *pages)
        )
        key = (rule, row.get("s_no"), row.get("document_type"), person, field, scope)
        groups[key].append({"row": row, "pages": pages, "sources": sources})
    result = []
    for identity, records in groups.items():
        rule, _, document, person, field, scope = identity
        # Different expected or observed values in the same member are separate
        # decisions. Quality warnings can share a check within one ZIP member.
        observations: dict[tuple, list] = defaultdict(list)
        for record in records:
            row = record["row"]
            values = (row.get("expected_value"), row.get("found_value"))
            if rule in PROCESSING_QUALITY_RULES and scope[0] == "member":
                values = ()
            elif person is None:
                values += (row.get("reason"),)
            observations[values].append(record)
        for values, occurrence in observations.items():
            canonical = sorted(
                occurrence, key=lambda r: (SEVERITY_ORDER.get(r["row"]["severity"], 3), r["pages"])
            )
            rows_in_check = [r["row"] for r in canonical]
            first = rows_in_check[0]
            pages = sorted({p for r in occurrence for p in r["pages"]})
            by_page = {s["page"]: s for r in occurrence for s in r["sources"]}
            code = rule_to_code(rule)
            category = _category(rule, code, pages)
            key = "f-" + _digest([identity, values])[:32]
            evidence_digests = sorted(
                {
                    _digest(
                        [
                            r[k]
                            for k in (
                                "severity",
                                "reason",
                                "expected_value",
                                "found_value",
                                "page_number",
                                "evidence_json",
                            )
                        ]
                    )
                    for r in rows_in_check
                }
            )
            revision = _digest(
                [
                    key,
                    evidence_digests,
                    [by_page[n] for n in sorted(by_page)],
                    upload.get("id"),
                    upload.get("package_id"),
                ]
            )
            result.append(
                {
                    "check_key": key,
                    "evidence_revision": revision,
                    "category": category,
                    "pages": pages,
                    "sources": [by_page[p] for p in sorted(by_page)],
                    "document": document,
                    "person": _label(person),
                    "field": _label(field),
                    "code": code,
                    "severity": first["severity"] or "LOW",
                    "_rule": rule,
                    "_rows": rows_in_check,
                }
            )
    return result


def load_review_tasks(connection: Any, application_ids: list[int], *, display: bool) -> dict:
    """Read just the requested queue page, using a fixed number of queries and no OCR."""
    if not application_ids:
        return {}
    marks = ", ".join("?" for _ in application_ids)
    ids = tuple(application_ids)
    rows_by_app: dict[int, list[dict]] = defaultdict(list)
    for row in connection.execute(
        "SELECT application_id, rule_id, s_no, document_type, page_number, expected_value, found_value, "
        f"severity, reason, evidence_json FROM validation_results WHERE application_id IN ({marks}) "
        "AND COALESCE(status, '') != 'dismissed_by_llm' ORDER BY application_id, id",
        ids,
    ).fetchall():
        rows_by_app[row["application_id"]].append(dict(row))
    uploads = {
        r["application_id"]: dict(r)
        for r in connection.execute(
            "SELECT a.id AS application_id, u.id, u.original_filename, "
            "(SELECT p.package_id FROM intake_packages p WHERE p.application_id = a.id "
            "ORDER BY p.created_at DESC, p.package_id DESC LIMIT 1) AS package_id "
            "FROM applications a LEFT JOIN uploaded_files u ON u.id = "
            f"(SELECT MAX(f.id) FROM uploaded_files f WHERE f.application_id = a.id) WHERE a.id IN ({marks})",
            ids,
        ).fetchall()
    }
    spans: dict[int, list] = defaultdict(list)
    for row in connection.execute(
        "SELECT p.application_id, p.package_id, d.source_document_id, d.original_filename, "
        "d.internal_page_start, d.internal_page_end FROM intake_packages p JOIN intake_documents d "
        f"ON d.package_id = p.package_id WHERE p.application_id IN ({marks}) ORDER BY d.internal_page_start",
        ids,
    ).fetchall():
        if uploads[row["application_id"]]["package_id"] == row["package_id"]:
            spans[row["application_id"]].append(dict(row))
    result = {}
    for app_id in application_ids:
        upload = uploads.get(app_id, {})
        members = spans[app_id]
        tasks = _task_groups(rows_by_app[app_id], members, upload)
        if display:
            _add_display_details(tasks, app_id)
        files = [m["original_filename"] for m in members]
        if not files and upload.get("original_filename"):
            files = [upload["original_filename"]]
        result[app_id] = (tasks, files)
    return result


def _add_display_details(tasks: list[dict], application_id: int) -> None:
    assessments = _load_ops_ai_assessments(application_id) if tasks else {}
    matching_counts = Counter((t["_rule"], r["page_number"]) for t in tasks for r in t["_rows"])
    owner_checks = [t for t in tasks if t["_rule"] in _OWNER_RULES]
    for task in tasks:
        rule, rows = task["_rule"], task["_rows"]
        unique_ai = {
            (rule, r["page_number"]): assessments[(rule, r["page_number"])]
            for r in rows
            if matching_counts[(rule, r["page_number"])] == 1
            and (rule, r["page_number"]) in assessments
        }
        finding = _finding_from_group(task["code"], rows, unique_ai)
        # Grouping quality warnings within one original member is an explicit
        # unit of work, not a shortcut for marking a whole rule category OK.
        next_step = (
            "owner"
            if rule in _OWNER_RULES
            else "quality"
            if rule in PROCESSING_QUALITY_RULES and task["pages"]
            else task["category"]
        )
        en, hi = _ACTIONS[next_step]
        task.update(
            kind="finding",
            title=finding["title"],
            detail=finding["detail"],
            evidence=finding["evidence"],
            expected=rows[0].get("expected_value"),
            found=rows[0].get("found_value"),
            next_action={"en": en, "hi": hi},
            related_check_keys=[],
            status=None,
            note=None,
        )
        if len(rows) == 1 and rows[0].get("reason"):
            task["detail"] = {**task["detail"], "en": str(rows[0]["reason"])}
        if rule in _OWNER_RULES:
            task["title"] = {"en": "Check who owns this document", "hi": "जाँचें कि दस्तावेज़ किसका है"}
        elif rule.startswith("APPLICABILITY_UNKNOWN"):
            task["title"] = {
                "en": "Check whether the requirement applies",
                "hi": "जाँचें कि शर्त लागू होती है या नहीं",
            }
        elif rule.startswith("SYSTEM_VALUE_UNKNOWN"):
            task["title"] = {
                "en": "Confirm the missing system value",
                "hi": "रिकॉर्ड में अनुपलब्ध जानकारी की पुष्टि करें",
            }
        for key in ("ai_detail", "ai_verdict", "ai_confidence", "ai_primary"):
            if key in finding:
                task[key] = finding[key]
    for task in tasks:
        if "NAME" not in task["_rule"] or task["_rule"] in _OWNER_RULES:
            continue
        for owner in owner_checks:
            if task["person"] and owner["person"] and task["person"] != owner["person"]:
                continue
            if set(task["pages"]).intersection(owner["pages"]):
                task["related_check_keys"].append(owner["check_key"])
                owner["related_check_keys"].append(task["check_key"])
    tasks.sort(
        key=lambda t: (
            0 if t["_rule"] in _OWNER_RULES and t["related_check_keys"] else 1,
            SEVERITY_ORDER.get(t["severity"], 3),
            t["pages"] or [10**9],
            t["check_key"],
        )
    )
    for task in tasks:
        del task["_rows"], task["_rule"]
