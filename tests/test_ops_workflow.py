"""Durable Ops ownership, review, request and TAT tracking."""

import pytest

import database.db as db
from database.db import get_connection, init_db
from services.ops_workflow import (
    claim,
    create_document_request,
    reassign,
    record_decision,
    release,
    review_items,
    save_check,
    update_request_item,
    workflow_detail,
    worklist,
)


@pytest.fixture
def ops_case(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "ops-workflow.db")
    monkeypatch.setenv("DMEF_STORAGE_BACKEND", "local")
    monkeypatch.setenv("DMEF_LOCAL_STORE_DIR", str(tmp_path / "store"))
    init_db()
    with get_connection() as connection:
        app_id = int(
            connection.execute(
                "INSERT INTO applications (loan_id, applicant_name, product_type, status) "
                "VALUES (?, ?, ?, ?) RETURNING id",
                ("LN-OPS-1", "Ops Applicant", "LAP", "needs_review"),
            ).fetchone()["id"]
        )
        users = []
        for email in ("ops-one@example.test", "ops-two@example.test"):
            users.append(
                int(
                    connection.execute(
                        "INSERT INTO users (email, display_name, role, is_active, created_at) "
                        "VALUES (?, ?, 'user', TRUE, ?) RETURNING id",
                        (email, email.split("@")[0], "2026-11-13T00:00:00+00:00"),
                    ).fetchone()["id"]
                )
            )
    return app_id, users


def test_case_claim_is_atomic_and_handoffs_are_audited(ops_case):
    app_id, (first, second) = ops_case
    assert worklist(None, first, "ready", 10, 0)["total"] == 1
    claim(app_id, first)
    assert worklist(None, first, "ready", 10, 0)["total"] == 0
    assert worklist(None, first, "mine", 10, 0)["total"] == 1
    with pytest.raises(PermissionError, match="already claimed"):
        claim(app_id, second)
    release(app_id, first, reason="Shift handoff")
    case = claim(app_id, second)
    assert case["owner_user_id"] == second
    events = workflow_detail(app_id, second)["events"]
    assert [event["action"] for event in events[:3]] == [
        "case_claimed",
        "case_released",
        "case_claimed",
    ]
    assert events[1]["reason"] == "Shift handoff"


def test_admin_reassignment_records_actor_and_reason(ops_case):
    app_id, (first, second) = ops_case
    claim(app_id, first)
    case = reassign(app_id, second, first, "Balance queue before shift change")
    assert case["owner_user_id"] == second
    event = workflow_detail(app_id, second)["events"][0]
    assert event["action"] == "case_reassigned"
    assert event["actor_user_id"] == first
    assert event["reason"] == "Balance queue before shift change"


def test_review_progress_is_persisted_and_stale_evidence_is_rejected(ops_case):
    app_id, (owner, _) = ops_case
    claim(app_id, owner)
    with get_connection() as connection:
        connection.executemany(
            "INSERT INTO validation_results (application_id, rule_id, severity, document_type, page_number, reason) "
            "VALUES (?, ?, 'HIGH', ?, ?, ?)",
            [
                (app_id, "NAME_MISMATCH", "PAN", 2, "Check name"),
                (app_id, "NAME_MISMATCH", "PAN", 3, "Check second name"),
                (app_id, "SYSTEM_VALUE_UNKNOWN_S11", "KYC", None, "Check internal records"),
                (
                    app_id,
                    "MISSING_DOC_S30",
                    "Disbursement request",
                    None,
                    "Confirm the document is missing",
                ),
            ],
        )
    tasks = [item for item in review_items(app_id)[0] if item["kind"] == "finding"]
    item = next(i for i in tasks if i["pages"] == [2])

    def queue():
        return worklist(app_id, owner, "mine", 10, 0)["applications"][0]["remaining_counts"]

    assert queue() == {"evidence": 2, "internal": 1, "documents": 1}
    saved = save_check(
        app_id, owner, item["check_key"], item["evidence_revision"], "checked", "Compared to PAN"
    )
    assert saved["status"] == "checked"
    assert workflow_detail(app_id, owner)["checks"][0]["note"] == "Compared to PAN"
    assert queue()["evidence"] == 1
    with get_connection() as connection:
        connection.execute(
            "UPDATE validation_results SET reason = ? WHERE application_id = ? AND page_number = 2",
            ("New evidence for the name", app_id),
        )
    assert queue()["evidence"] == 2
    with pytest.raises(RuntimeError, match="Evidence changed"):
        save_check(app_id, owner, item["check_key"], item["evidence_revision"], "checked", None)


def test_partial_document_response_keeps_case_waiting_until_all_items_arrive(ops_case):
    app_id, (owner, _) = ops_case
    claim(app_id, owner)
    request = create_document_request(
        app_id, owner, "Please upload both items.", ["PAN copy", "Latest bank statement"], None
    )
    detail = workflow_detail(app_id, owner)
    request_items = [
        item
        for item in detail["document_request_items"]
        if item["request_id"] == request["request_id"]
    ]
    first, second = request_items
    update_request_item(app_id, request["request_id"], first["id"], "received", None, owner)
    assert workflow_detail(app_id, owner)["case"]["workflow_state"] == "waiting_documents"
    update_request_item(app_id, request["request_id"], second["id"], "outstanding", None, owner)
    assert workflow_detail(app_id, owner)["case"]["workflow_state"] == "waiting_documents"
    update_request_item(app_id, request["request_id"], second["id"], "received", None, owner)
    case = workflow_detail(app_id, owner)["case"]
    assert case["workflow_state"] == "ready"
    assert case["returned_at"] is not None
    assert detail["document_requests"][0]["status"] == "open"


def test_request_docs_decision_creates_ops_follow_up_record(ops_case):
    app_id, (owner, _) = ops_case
    from services.ops_workflow import utc_now

    with get_connection() as connection:
        record_decision(
            connection,
            app_id,
            owner,
            "REQUEST_DOCS",
            utc_now(),
            "Please provide the missing bank statement.",
        )
    detail = workflow_detail(app_id, owner)
    assert detail["case"]["workflow_state"] == "waiting_documents"
    assert detail["case"]["owner_user_id"] == owner
    assert detail["case"]["ready_at"] is None
    assert detail["document_requests"][0]["status"] == "open"
    assert detail["document_request_items"][0]["item"] == "Requested documents (see review note)"


def test_worklist_filters_before_paging_and_escapes_search(ops_case):
    _, (owner, _) = ops_case
    with get_connection() as conn:
        conn.executemany(
            "INSERT INTO applications(loan_id,applicant_name,status) VALUES (?,?,?)",
            [("QA2", "Sample 100%", "needs_review"), ("QA3", "Sample 100", "needs_review")],
        )

    def page(offset, search):
        return worklist(
            None, owner, "ready", 1, offset, search=search, validation_status="needs_review"
        )

    assert page(0, "Sample")["total"] == 2
    assert (
        page(1, "Sample")["applications"][0]["loan_id"]
        != page(0, "Sample")["applications"][0]["loan_id"]
    )
    assert [r["loan_id"] for r in page(0, "%")["applications"]] == ["QA2"]


def test_sibling_observations_do_not_change_a_saved_zip_checks_identity():
    from services.ops_review_tasks import _task_groups

    spans = [
        {
            "internal_page_start": 4,
            "internal_page_end": 7,
            "original_filename": "bank/statement.pdf",
            "source_document_id": "file-2",
        }
    ]
    row = {
        "rule_id": "NAME_MISMATCH",
        "severity": "HIGH",
        "document_type": "Bank statement",
        "page_number": 5,
        "expected_value": "A",
        "found_value": "B",
        "reason": "Compare signature",
        "evidence_json": {"review_context": {"person_id": "primary"}},
    }
    (check,) = _task_groups([row], spans, {"id": 1})
    peers = _task_groups(
        [
            row,
            {**row, "found_value": "C"},
            {**row, "evidence_json": {"review_context": {"person_id": "coapplicant_1"}}},
        ],
        spans,
        {"id": 1},
    )
    assert len({p["check_key"] for p in peers}) == 3
    assert [(p["check_key"], p["evidence_revision"]) for p in peers].count(
        (check["check_key"], check["evidence_revision"])
    ) == 1
    assert check["sources"][0]["source_page"] == 2
