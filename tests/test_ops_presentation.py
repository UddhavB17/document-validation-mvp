"""Operations payload builder. Owned by ``ws-f-accuracy-ops-api`` (contracts §5)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

import database.db as db
from database.db import get_connection, init_db
from services.checklist_engine import is_bank_statement_old
from services.ops_presentation import (
    AI_DISPLAY_CONFIDENCE_THRESHOLD,
    _plain_ai_explanation,
    build_ops_payload,
    compute_findings,
    rule_to_code,
)
from services.ops_repository import load_ops_snapshot


class _Text(BaseModel):
    model_config = ConfigDict(extra="forbid")

    en: str
    hi: str


class _Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int
    bbox: list[float] | None
    text: str


class _Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    severity: str
    title: _Text
    detail: _Text
    pages: list[int]
    evidence: _Evidence | None


class _VerifyPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int
    document: _Text
    problem: _Text


class _ChecklistRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    s_no: int
    description: str
    status: str
    pages: list[int]


class _Checklist(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    found: int
    missing: int
    not_checked: int
    rows: list[_ChecklistRow]


class _Processing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str | None
    percentage: float
    attempt: int
    failure_reason: str | None


class _Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: int
    loan_id: str | None
    applicant_name: str | None
    status: str
    processing: _Processing
    summary: _Text
    top_findings: list[_Finding]
    pages_to_verify: list[_VerifyPage]
    checklist: _Checklist


def _walk_keys(value: object, found: set[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            found.add(str(key))
            _walk_keys(item, found)
    elif isinstance(value, list):
        for item in value:
            _walk_keys(item, found)


@pytest.fixture()
def ops_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "ops.db")
    # The deterministic fixture has no saved AI assessment. Application IDs
    # can overlap with persisted reviews in a developer's object store.
    monkeypatch.setattr("services.ops_presentation._load_ops_ai_assessments", lambda _: {})
    init_db()
    anomalies = json.loads(Path("tests/fixtures/ops/anomalies.json").read_text())
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO applications (loan_id, applicant_name, product_type, status)"
            " VALUES (?, ?, ?, ?)",
            ("LN-001", "Suthar Anupkumar", "LAP", "needs_review"),
        )
        app_id = connection.execute(
            "SELECT id FROM applications WHERE loan_id = ?", ("LN-001",)
        ).fetchone()["id"]
        for anomaly in anomalies:
            connection.execute(
                "INSERT INTO validation_results (application_id, rule_id, s_no,"
                " severity, document_type, expected_value, found_value,"
                " page_number, reason, evidence_json)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    app_id,
                    anomaly.get("rule_id"),
                    anomaly.get("s_no"),
                    anomaly.get("severity"),
                    anomaly.get("document_type"),
                    anomaly.get("expected_value"),
                    anomaly.get("found_value"),
                    anomaly.get("page_number"),
                    anomaly.get("reason"),
                    json.dumps(anomaly.get("evidence_json"))
                    if anomaly.get("evidence_json") is not None
                    else None,
                ),
            )
    return int(app_id)


def test_plain_ai_explanation_high_confidence_false_positive() -> None:
    text = _plain_ai_explanation(
        {
            "verdict": "possible_false_positive",
            "confidence": AI_DISPLAY_CONFIDENCE_THRESHOLD,
            "reason": "PAN on page 1 matches the application.",
        }
    )
    assert "probably wrong" in text.lower()
    assert "PAN on page 1" in text


def test_payload_validates_and_stays_small(ops_db) -> None:
    payload = build_ops_payload(ops_db)
    _Payload.model_validate(payload)
    assert len(json.dumps(payload, ensure_ascii=False)) <= 50 * 1024


def test_all_findings_are_visible_and_hindi_is_present(ops_db) -> None:
    payload = build_ops_payload(ops_db)
    assert payload["top_findings"], "fixture anomalies must map to findings"
    codes = [finding["code"] for finding in payload["top_findings"]]
    assert "NAME_MISMATCH" in codes
    assert "ID_MISMATCH" in codes
    for finding in payload["top_findings"]:
        assert finding["title"]["hi"].strip()
        assert finding["detail"]["hi"].strip()
    assert payload["summary"]["en"].strip()
    assert payload["summary"]["hi"].strip()


@pytest.mark.parametrize(
    "anomalies,private_values",
    [
        (
            [
                {
                    "rule_id": "PAN_NUMBER_MISMATCH", "severity": "HIGH", "page_number": 4,
                    "document_type": "PAN Card", "expected_value": "ABCDE1234F",
                    "found_value": "TSTPA7002Z",
                },
                {
                    "rule_id": "PAN_NUMBER_MISMATCH", "severity": "HIGH", "page_number": 6,
                    "document_type": "PAN Card", "expected_value": "FGHIJ5678K",
                    "found_value": "TSTPA9999Z",
                },
            ],
            ("ABCDE1234F", "TSTPA7002Z", "FGHIJ5678K", "TSTPA9999Z"),
        ),
        (
            [
                {
                    "rule_id": "PAN_NUMBER_MISMATCH", "severity": "HIGH", "page_number": 4,
                    "document_type": "PAN Card", "expected_value": "ABCDE1234F",
                    "found_value": "TSTPA7002Z",
                },
                {
                    "rule_id": "DATE_OF_BIRTH_MISMATCH", "severity": "HIGH", "page_number": 8,
                    "document_type": "Aadhaar", "expected_value": "01/02/1980",
                    "found_value": "02/01/1980",
                },
            ],
            ("ABCDE1234F", "TSTPA7002Z", "01/02/1980", "02/01/1980"),
        ),
    ],
)
def test_distinct_identity_issues_share_neutral_bilingual_detail(anomalies, private_values):
    [finding] = compute_findings(anomalies)
    expected_pages = [4, 6] if anomalies[1]["page_number"] == 6 else [4, 8]

    assert finding["code"] == "ID_MISMATCH"
    assert finding["pages"] == expected_pages
    assert finding["evidence"]["page"] == 4
    assert "distinct checks" in finding["detail"]["en"]
    assert "अलग-अलग जाँचों" in finding["detail"]["hi"]
    detail_json = json.dumps(finding["detail"], ensure_ascii=False)
    assert all(value not in detail_json for value in private_values)
    assert "ai_detail" not in finding


def test_single_identity_finding_keeps_specific_detail():
    [finding] = compute_findings(
        [{
            "rule_id": "PAN_NUMBER_MISMATCH", "severity": "HIGH", "page_number": 4,
            "document_type": "PAN Card", "expected_value": "ABCDE1234F",
            "found_value": "TSTPA7002Z",
        }]
    )

    assert "ABCDE1234F" in finding["detail"]["en"]
    assert "TSTPA7002Z" in finding["detail"]["en"]


def test_grouped_finding_fallback_evidence_stays_with_primary_values():
    [finding] = compute_findings(
        [
            {
                "rule_id": "PAN_NUMBER_MISMATCH", "severity": "LOW", "page_number": 4,
                "document_type": "PAN Card", "expected_value": "ABCDE1234F",
                "found_value": "TSTPA7002Z",
            },
            {
                "rule_id": "AADHAAR_NUMBER_MISMATCH", "severity": "HIGH", "page_number": 8,
                "document_type": "Aadhaar", "expected_value": "123456789012",
                "found_value": "123456789999",
            },
        ]
    )

    assert finding["pages"] == [4, 8]
    assert finding["evidence"] == {
        "page": 8,
        "bbox": None,
        "text": "123456789999",
    }


def test_no_internal_keys_leak(ops_db) -> None:
    payload = build_ops_payload(ops_db)
    keys: set[str] = set()
    _walk_keys(payload, keys)
    assert "rule_id" not in keys
    assert "ocr_text" not in keys
    assert "structured_content" not in keys


def test_needs_review_status(ops_db) -> None:
    assert build_ops_payload(ops_db)["status"] == "needs_review"


def test_null_status_findings_remain_visible(ops_db) -> None:
    with get_connection() as connection:
        connection.execute(
            "UPDATE validation_results SET status = NULL WHERE application_id = ?",
            (ops_db,),
        )

    payload = build_ops_payload(ops_db)

    assert payload["top_findings"]
    assert payload["status"] == "needs_review"


@pytest.mark.parametrize("job_status", [None, "cancelled", "stale", "completed"])
def test_clean_status_requires_completed_processing(ops_db, job_status) -> None:
    with get_connection() as connection:
        connection.execute("DELETE FROM validation_results WHERE application_id = ?", (ops_db,))
        if job_status:
            connection.execute(
                "INSERT INTO pipeline_jobs (application_id, job_type, status, created_at) "
                "VALUES (?, ?, ?, ?)",
                (ops_db, "pdf_pipeline", job_status, datetime.now(UTC).isoformat()),
            )

    payload = build_ops_payload(ops_db)

    assert payload["status"] == ("clean" if job_status == "completed" else "needs_review")
    assert "manual checks" in payload["summary"]["en"]
    assert "looks good" not in payload["summary"]["en"]


def test_rule_to_code_families() -> None:
    assert rule_to_code("TRUSTED_APPLICANT_NAME_MISMATCH") == "NAME_MISMATCH"
    assert rule_to_code("TRUSTED_PAN_NUMBER_MISMATCH") == "ID_MISMATCH"
    assert rule_to_code("INVALID_PAN_FORMAT") == "ID_MISMATCH"
    assert rule_to_code("AADHAAR_ADDRESS_MISMATCH") == "ADDRESS_MISMATCH"
    assert rule_to_code("MISSING_DOC_S12") == "MISSING_DOCUMENT"
    assert rule_to_code("PERIOD_CHECK_S17") == "BANK_STATEMENT_OLD"
    assert rule_to_code("DATE_CHECK_S6") == "BANK_STATEMENT_OLD"
    assert rule_to_code("DOCUMENT_NOT_READABLE") == "PAGE_UNREADABLE"
    assert rule_to_code("LOW_CONFIDENCE_PAGE") == "OCR_FAILED"
    assert rule_to_code("PAN_NUMBER_NOT_FOUND") == "DATA_MISSING"
    assert rule_to_code("AADHAAR_NUMBER_EXTRACTION_UNRELIABLE") == "DATA_MISSING"
    assert rule_to_code("PAGE_PROCESSING_ERROR") == "PROCESSING_ERROR"
    assert rule_to_code("UNCLASSIFIED_PAGE") == "REVIEW_REQUIRED"
    assert rule_to_code("BORDERLINE_NAME_MATCH") == "NAME_MISMATCH"


def test_bank_statement_recency_acceptance() -> None:
    assert is_bank_statement_old("2026-05-30", date(2026, 9, 4)) is True
    assert is_bank_statement_old("2026-06-15", date(2026, 9, 4)) is False


def test_generated_summary_takes_priority_over_cached_templates(ops_db):
    with get_connection() as connection:
        connection.execute(
            "UPDATE applications SET ops_summary_en = ?, ops_summary_hi = ?, ops_findings_json = ? WHERE id = ?",
            (
                "Evidence review",
                "प्रमाण की समीक्षा",
                json.dumps({"top_findings": [], "summary": {"en": "old", "hi": "पुराना"}}),
                ops_db,
            ),
        )
    payload = build_ops_payload(ops_db)
    assert payload["summary"] == {"en": "Evidence review", "hi": "प्रमाण की समीक्षा"}
    assert payload["top_findings"]


def test_current_checklist_statuses_and_evidence_pages(monkeypatch):
    from types import SimpleNamespace

    from services.ops_presentation import _checklist_section

    monkeypatch.setattr(
        "services.checklist_output.build_checklist_verification_response",
        lambda **kw: SimpleNamespace(
            items=[
                SimpleNamespace(item_number=1, document_name="PAN", status="required_and_present"),
                SimpleNamespace(item_number=2, document_name="Manual", status="manual_review"),
                SimpleNamespace(
                    item_number=3, document_name="Missing", status="required_and_missing"
                ),
                SimpleNamespace(
                    item_number=4, document_name="Not applicable", status="not_applicable"
                ),
            ]
        ),
    )
    monkeypatch.setattr(
        "services.checklist_service.get_all_checklist_items",
        lambda *_: [{"s_no": 1, "document_type": "PAN Card"}],
    )
    monkeypatch.setattr(
        "services.page_quality.confident_pages_for_types",
        lambda pages, types: pages if types else [],
    )
    checklist = _checklist_section({"id": 1}, [{"page_number": 12}], [])
    assert (
        checklist["total"],
        checklist["found"],
        checklist["missing"],
        checklist["not_checked"],
    ) == (3, 1, 1, 1)
    assert checklist["rows"][0]["pages"] == [12]


def test_ops_repository_returns_one_scoped_snapshot_without_ocr_text(ops_db):
    snapshot = load_ops_snapshot(ops_db)
    assert snapshot is not None
    assert snapshot["application"]["loan_id"] == "LN-001"
    assert snapshot["anomalies"]
    assert all("ocr_text" not in page for page in snapshot["pages"])


def test_archived_summary_survives_unavailable_ai_review(ops_db):
    from database.db import get_connection
    from services.ops_presentation import build_ops_payload

    unavailable = "AI exception review unavailable. Review the saved findings and their evidence manually."
    old = json.dumps({"overall_summary": "Two dates need comparison.", "final_recommendation": "MANUAL REVIEW"})
    with get_connection() as conn:
        conn.execute("UPDATE applications SET ops_summary_en = ?, llm_summary = ? WHERE id = ?",
                     (unavailable, old, ops_db))
    summary = build_ops_payload(ops_db)["summary"]["en"]
    assert unavailable in summary and "Two dates need comparison." in summary
    assert "final_recommendation" not in summary
