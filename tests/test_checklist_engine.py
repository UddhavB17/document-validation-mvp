from datetime import datetime, timedelta

from services.checklist_engine import (
    check_date_range,
    check_field_match,
    check_presence_any,
    evaluate_checklist,
    run_checks,
)
from services.checklist_service import get_ai_checkable_items, get_human_review_items
from services.field_extractor import extract_fields


def test_evaluate_checklist_flags_missing_documents() -> None:
    checklist = {"required_documents": ["PAN", "Aadhaar"]}
    extracted_documents = {"PAN": {}}

    assert evaluate_checklist(checklist, extracted_documents) == [
        {"document": "Aadhaar", "issue": "missing"}
    ]


def test_presence_any_passes_with_aadhaar() -> None:
    result = check_presence_any([{"document_type": "Aadhaar"}], ["Aadhaar", "Voter ID"])
    assert result["passed"] is True


def test_identity_checklist_accepts_only_four_requested_document_types() -> None:
    from services.checklist_service import get_all_checklist_items

    items = {item["s_no"]: item for item in get_all_checklist_items("LAP")}
    expected = ["Aadhaar", "Voter ID", "Passport", "Driving License"]

    assert items[3]["document_type"] == expected
    assert items[4]["document_type"] == expected
    assert 11 not in items
    assert 25 not in items
    assert 26 not in items
    assert 36 not in items


def test_technical_report_satisfies_technical_clearance_presence() -> None:
    pages = [
        {
            "page_number": 490,
            "document_type": "Technical Report",
            "page_type": "digital",
            "classification_confidence": 1.0,
            "ocr_text": "MS FINCAP PVT. LTD. TECHNICAL VALUATION",
        }
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert not any(anomaly["rule_id"] == "MISSING_DOC_S38" for anomaly in anomalies)


def test_legal_title_evidence_satisfies_legal_clearance_presence() -> None:
    pages = [
        {
            "page_number": 82,
            "document_type": "Sanction Letter",
            "page_type": "digital",
            "classification_confidence": 1.0,
            "ocr_text": "property has a clear, marketable, and unencumbered title for security",
        }
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert not any(anomaly["rule_id"] == "MISSING_DOC_S37" for anomaly in anomalies)


def test_sanction_boilerplate_is_not_treated_as_legal_clearance() -> None:
    pages = [
        {
            "page_number": 101,
            "document_type": "Sanction Letter",
            "page_type": "digital",
            "classification_confidence": 1.0,
            "ocr_text": "events of default under the agreement and enforcement of security",
        }
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert any(anomaly["rule_id"] == "MISSING_DOC_S37" for anomaly in anomalies)
    assert not any(anomaly["rule_id"] == "STATUS_CHECK_S37" for anomaly in anomalies)


def test_legal_otc_pdd_approval_email_satisfies_clearance_and_status() -> None:
    pages = [
        {
            "page_number": 511,
            "document_type": "OTC PDD Document",
            "page_type": "digital",
            "classification_confidence": 1.0,
            "ocr_text": (
                "Subject: Re: Request legal OTC/PDD approval for the case\n"
                "App No: 30765\nFrom: Chief Operating Officer\nok\nThanks & regards"
            ),
            "extracted_fields": {},
        }
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert not any(anomaly["rule_id"] == "MISSING_DOC_S37" for anomaly in anomalies)
    assert not any(anomaly["rule_id"] in {"STATUS_CHECK_S37", "STATUS_UNVERIFIABLE_S37"} for anomaly in anomalies)


def test_generic_otc_pdd_inventory_is_not_legal_clearance() -> None:
    pages = [
        {
            "page_number": 512,
            "document_type": "OTC PDD Document",
            "page_type": "digital",
            "classification_confidence": 1.0,
            "ocr_text": "OTC/PDD inventory: tax receipt received; mortgage deed pending",
            "extracted_fields": {},
        }
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert any(anomaly["rule_id"] == "MISSING_DOC_S37" for anomaly in anomalies)


def test_presence_any_fails_when_none_found() -> None:
    result = check_presence_any([{"document_type": "Bank Statement"}], ["Aadhaar", "Voter ID"])
    assert result["passed"] is False


def test_field_match_loan_amount_exact() -> None:
    assert check_field_match({"loan_amount": "500000"}, {"loan_amount": "500000"}, ["loan_amount"]) == []


def test_field_match_loan_amount_mismatch() -> None:
    result = check_field_match({"loan_amount": "600000"}, {"loan_amount": "500000"}, ["loan_amount"])
    assert result[0]["field"] == "loan_amount"


def test_field_match_pan_case_insensitive() -> None:
    assert check_field_match({"pan_number": "abcde1234f"}, {"pan_number": "ABCDE1234F"}, ["pan_number"]) == []


def test_date_range_bank_stmt_recent() -> None:
    recent = (datetime.now() - timedelta(days=30)).date().isoformat()
    assert check_date_range({"statement_period_end": recent}, 3)["passed"] is True


def test_date_range_bank_stmt_old() -> None:
    old = (datetime.now() - timedelta(days=180)).date().isoformat()
    assert check_date_range({"statement_period_end": old}, 3)["passed"] is False


def test_bank_period_accepts_long_statement_covering_latest_completed_months() -> None:
    pages = [
        _confident_page(
            1,
            "Bank Statement",
            extracted_fields={
                "account_number": "123456789012",
                "statement_period_start": "2026-01-01",
                "statement_period_end": "2026-07-31",
            },
        )
    ]

    anomalies = run_checks(pages, {}, {"application_date": "2026-08-17"}, "LAP")

    assert not any(anomaly.get("s_no") == 17 for anomaly in anomalies)


def test_bank_period_accepts_passbook_transactions_for_required_months() -> None:
    pages = [
        _confident_page(
            1,
            "Passbook",
            extracted_fields={
                "account_number": "123456789012",
                "statement_period_start": "2026-05-01",
                "statement_period_end": "2026-07-31",
            },
        )
    ]

    anomalies = run_checks(pages, {}, {"application_date": "2026-08-17"}, "LAP")

    assert not any(anomaly.get("s_no") == 17 for anomaly in anomalies)


def test_bank_period_rejects_three_old_months_that_do_not_reach_application() -> None:
    pages = [
        _confident_page(
            1,
            "Bank Statement",
            extracted_fields={
                "account_number": "123456789012",
                "statement_period_start": "2026-01-01",
                "statement_period_end": "2026-03-31",
            },
        )
    ]

    anomalies = run_checks(pages, {}, {"application_date": "2026-08-17"}, "LAP")
    period = next(anomaly for anomaly in anomalies if anomaly.get("s_no") == 17)

    assert period["rule_id"] == "PERIOD_CHECK_S17"
    assert period["expected_value"] == "Required months: May 2026, June 2026, July 2026"


def test_bank_period_month_list_moves_with_application_date() -> None:
    page = _confident_page(
        1,
        "Bank Statement",
        extracted_fields={
            "account_number": "123456789012",
            "statement_period_start": "2026-06-01",
            "statement_period_end": "2026-08-31",
        },
    )

    anomalies = run_checks([page], {}, {"application_date": "2026-10-12"}, "LAP")
    period = next(anomaly for anomaly in anomalies if anomaly.get("s_no") == 17)

    assert period["expected_value"] == "Required months: July 2026, August 2026, September 2026"
    assert period["found_value"] == (
        "Covered months: July 2026, August 2026; missing months: September 2026"
    )

    page["extracted_fields"]["statement_period_end"] = "2026-09-30"
    passing = run_checks([page], {}, {"application_date": "2026-10-12"}, "LAP")
    assert not any(anomaly.get("s_no") == 17 for anomaly in passing)


def test_bank_period_combines_adjacent_monthly_pages_for_same_account() -> None:
    pages = [
        _confident_page(
            1,
            "Bank Statement",
            extracted_fields={
                "account_number": "123456789012",
                "statement_period_start": "2026-05-01",
                "statement_period_end": "2026-05-31",
            },
        ),
        _confident_page(
            2,
            "Bank Statement",
            extracted_fields={
                "account_number": "123456789012",
                "statement_period_start": "2026-06-01",
                "statement_period_end": "2026-06-30",
            },
        ),
        _confident_page(
            3,
            "Bank Statement",
            extracted_fields={
                "account_number": "123456789012",
                "statement_period_start": "2026-07-01",
                "statement_period_end": "2026-07-31",
            },
        ),
    ]

    anomalies = run_checks(pages, {}, {"application_date": "2026-08-17"}, "LAP")

    assert not any(anomaly.get("s_no") == 17 for anomaly in anomalies)


def test_bank_period_never_combines_different_accounts_to_create_coverage() -> None:
    pages = [
        _confident_page(
            1,
            "Bank Statement",
            extracted_fields={
                "account_number": "111111111111",
                "statement_period_start": "2026-05-01",
                "statement_period_end": "2026-06-30",
            },
        ),
        _confident_page(
            2,
            "Bank Statement",
            extracted_fields={
                "account_number": "222222222222",
                "statement_period_start": "2026-07-01",
                "statement_period_end": "2026-07-31",
            },
        ),
    ]

    anomalies = run_checks(pages, {}, {"application_date": "2026-08-17"}, "LAP")

    assert any(anomaly["rule_id"] == "PERIOD_CHECK_S17" for anomaly in anomalies)


def test_bank_period_accepts_transaction_evidence_in_each_required_month() -> None:
    text = (
        "Account Number: 123456789012\n"
        "Transaction Date Narration Debit Credit Balance\n"
        "15/05/2026 Opening balance 0 0 1000\n"
        "11/06/2026 Cash deposit 0 500 1500\n"
        "29/07/2026 Transfer 200 0 1300"
    )
    page = _confident_page(
        1,
        "Bank Statement",
        ocr_text=text,
        extracted_fields=extract_fields("Bank Statement", text),
    )

    anomalies = run_checks([page], {}, {"application_date": "2026-08-17"}, "LAP")

    assert not any(anomaly.get("s_no") == 17 for anomaly in anomalies)


def test_bank_period_requires_valid_application_and_statement_dates() -> None:
    page = _confident_page(
        1,
        "Bank Statement",
        extracted_fields={"account_number": "123456789012"},
    )

    missing_application = run_checks([page], {}, {}, "LAP")
    missing_statement_dates = run_checks(
        [page],
        {},
        {"application_date": "2026-08-17"},
        "LAP",
    )

    assert any(
        anomaly["rule_id"] == "PERIOD_DATE_UNVERIFIABLE_S17"
        and anomaly["found_value"] == "Application date not available"
        for anomaly in missing_application
    )
    assert any(
        anomaly["rule_id"] == "PERIOD_DATE_UNVERIFIABLE_S17"
        and "No required-month coverage" in anomaly["found_value"]
        for anomaly in missing_statement_dates
    )


def test_disbursal_continuation_dates_do_not_trigger_bank_period_check() -> None:
    pages = [
        _confident_page(1, "Application Form"),
        _confident_page(2, "Loan Agreement"),
        _confident_page(
            3,
            "Bank Statement",
            ocr_text=(
                "In case the transaction is related to a Balance Transfer, the eligible amount "
                "shall be based on the Foreclosure Letter or Statement of Account submitted by "
                "the customer at the time of disbursement. Yours faithfully."
            ),
            extracted_fields={
                "statement_period_start": "2026-07-31",
                "statement_period_end": "2026-07-31",
            },
        ),
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert not any(item["rule_id"] == "PERIOD_CHECK_S17" for item in anomalies)


def test_missing_pan() -> None:
    anomalies = run_checks([], {}, {}, "LAP")
    assert any(anomaly["rule_id"] == "MISSING_DOC_S7" for anomaly in anomalies)


def test_manual_and_automated_items_follow_refined_review_modes() -> None:
    ai_snos = {item["s_no"] for item in get_ai_checkable_items("LAP")}
    manual_snos = {item["s_no"] for item in get_human_review_items("LAP")}

    assert 1 in ai_snos
    assert 1 not in manual_snos
    assert 24 not in manual_snos
    assert 41 in ai_snos
    assert 41 not in manual_snos
    assert 5 in manual_snos
    assert 20 in manual_snos

    anomalies = run_checks([], {}, {}, "LAP")
    assert any(anomaly["rule_id"] == "MISSING_DOC_S1" for anomaly in anomalies)
    assert any(anomaly["rule_id"] == "MISSING_DOC_S7" for anomaly in anomalies)
    assert not any(anomaly.get("s_no") in {13, 19} for anomaly in anomalies)


def test_manual_only_items_do_not_become_factual_missing_document_anomalies() -> None:
    anomalies = run_checks(
        [_confident_page(1, "Application Form")],
        {"loan_amount": 450000},
        {"loan_amount": 450000},
        "LAP",
    )

    assert not any(
        anomaly.get("s_no") in {13, 19}
        and str(anomaly.get("rule_id") or "").startswith("MISSING_DOC")
        for anomaly in anomalies
    )


def test_run_checks_flags_non_loan_document_instead_of_missing_docs() -> None:
    pages = [
        {"page_number": 1, "document_type": "Unknown", "page_type": "digital", "is_readable": True},
        {"page_number": 2, "document_type": "Unknown", "page_type": "digital", "is_readable": True},
        {"page_number": 3, "document_type": "Unknown", "page_type": "digital", "is_readable": True},
        {"page_number": 4, "document_type": "Unknown", "page_type": "digital", "is_readable": True},
        {"page_number": 5, "document_type": "Unknown", "page_type": "digital", "is_readable": True},
    ]
    anomalies = run_checks(pages, {}, {}, "LAP")
    assert len(anomalies) == 1
    assert anomalies[0]["rule_id"] == "UNSUPPORTED_DOCUMENT_TYPE"


def test_single_noisy_expected_match_still_flags_non_loan_document() -> None:
    pages = [
        {
            "page_number": 1,
            "document_type": "PAN",
            "page_type": "scanned",
            "is_readable": True,
            "ocr_confidence": 0.95,
            "classification_confidence": 0.95,
        },
        {"page_number": 2, "document_type": "Unknown", "page_type": "scanned", "is_readable": True},
        {"page_number": 3, "document_type": "Unknown", "page_type": "scanned", "is_readable": True},
        {"page_number": 4, "document_type": "Unknown", "page_type": "scanned", "is_readable": True},
        {"page_number": 5, "document_type": "Unknown", "page_type": "scanned", "is_readable": True},
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert len(anomalies) == 1
    assert anomalies[0]["rule_id"] == "UNSUPPORTED_DOCUMENT_TYPE"


def test_low_confidence_document_does_not_satisfy_presence() -> None:
    pages = [
        {
            "page_number": 1,
            "document_type": "PAN",
            "page_type": "scanned",
            "is_readable": True,
            "ocr_confidence": 0.40,
            "classification_confidence": 0.95,
        },
        {"page_number": 2, "document_type": "Application Form", "page_type": "digital", "classification_confidence": 0.95},
        {"page_number": 3, "document_type": "Bank Statement", "page_type": "digital", "classification_confidence": 0.95},
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert any(anomaly["rule_id"] == "MISSING_DOC_S7" for anomaly in anomalies)


def _confident_page(page_number: int, document_type: str, **extra) -> dict:
    return {
        "page_number": page_number,
        "document_type": document_type,
        "page_type": "digital",
        "classification_confidence": 0.99,
        **extra,
    }


def test_pan_is_required_for_each_borrower() -> None:
    pages = [
        _confident_page(1, "PAN", person_id="primary", extracted_fields={"pan_number": "ABCDE1234F"}),
        _confident_page(2, "Application Form"),
        _confident_page(3, "Bank Statement"),
    ]
    system_data = {
        "people": {
            "primary": {"applicant_name": "A", "pan_number": "ABCDE1234F"},
            "coapplicant_1": {"applicant_name": "B", "pan_number": "FGHIJ5678K"},
        }
    }

    anomalies = run_checks(pages, system_data, system_data, "LAP")

    assert any(
        anomaly["s_no"] == 7 and anomaly.get("person_id") == "coapplicant_1"
        for anomaly in anomalies
    )
    assert not any(
        anomaly["s_no"] == 7 and anomaly.get("person_id") == "primary"
        for anomaly in anomalies
    )


def test_cibil_is_required_per_borrower_only_above_five_lakh() -> None:
    pages = [
        _confident_page(1, "CRIF Report", person_id="primary"),
        _confident_page(2, "CRIF Report", person_id="coapplicant_1"),
        _confident_page(3, "CIBIL Report", person_id="primary"),
        _confident_page(4, "Application Form"),
        _confident_page(5, "Bank Statement"),
    ]
    system_data = {
        "loan_amount": "600000",
        "people": {"primary": {}, "coapplicant_1": {}},
    }

    anomalies = run_checks(pages, system_data, system_data, "LAP")

    assert any(
        anomaly["s_no"] == 15
        and anomaly.get("document_type") == "CIBIL Report"
        and anomaly.get("person_id") == "coapplicant_1"
        for anomaly in anomalies
    )

    below_threshold = {**system_data, "loan_amount": "500000"}
    anomalies = run_checks(pages, below_threshold, below_threshold, "LAP")
    assert not any(
        anomaly["s_no"] == 15 and anomaly.get("document_type") == "CIBIL Report"
        for anomaly in anomalies
    )


def test_kfs_and_sanction_letter_are_both_required() -> None:
    pages = [
        _confident_page(1, "Sanction Letter"),
        _confident_page(2, "Application Form"),
        _confident_page(3, "Bank Statement"),
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert any(
        anomaly["s_no"] == 21 and anomaly.get("document_type") == "KFS"
        for anomaly in anomalies
    )


def test_stamp_date_must_not_follow_disbursement() -> None:
    pages = [
        _confident_page(1, "Stamp Duty", extracted_fields={"stamp_date": "2026-07-20"}),
        _confident_page(2, "Application Form"),
        _confident_page(3, "Bank Statement"),
    ]

    anomalies = run_checks(
        pages,
        {"disbursement_date": "2026-07-15"},
        {"disbursement_date": "2026-07-15"},
        "LAP",
    )

    assert any(anomaly["rule_id"] == "DATE_CHECK_S33" for anomaly in anomalies)


def test_stamp_date_or_disbursement_date_missing_is_not_silently_verified() -> None:
    stamp_without_date = [_confident_page(1, "Stamp Duty", extracted_fields={})]
    anomalies = run_checks(
        stamp_without_date,
        {"disbursement_date": "2026-07-15"},
        {"disbursement_date": "2026-07-15"},
        "LAP",
    )
    assert any(anomaly["rule_id"] == "DATE_UNVERIFIABLE_S33" for anomaly in anomalies)

    stamp_with_date = [
        _confident_page(1, "Stamp Duty", extracted_fields={"stamp_date": "2026-07-10"})
    ]
    anomalies = run_checks(stamp_with_date, {}, {}, "LAP")
    assert any(anomaly["rule_id"] == "SYSTEM_VALUE_UNKNOWN_S33" for anomaly in anomalies)


def test_guarantee_deed_stamp_evidence_must_be_linked() -> None:
    unlinked = [
        _confident_page(1, "Guarantee Deed", source_document_id="deed-a"),
        _confident_page(10, "Stamp Duty", source_document_id="unrelated-stamp"),
    ]
    system_data = {"has_guarantor": True}

    anomalies = run_checks(unlinked, system_data, system_data, "LAP")
    assert any(anomaly["rule_id"] == "MISSING_DOC_RELATION_S27" for anomaly in anomalies)

    unlinked[1]["source_document_id"] = "deed-a"
    anomalies = run_checks(unlinked, system_data, system_data, "LAP")
    assert not any(anomaly["rule_id"] == "MISSING_DOC_RELATION_S27" for anomaly in anomalies)


def test_crime_check_requires_clear_report_and_credit_approval() -> None:
    system_data = {"loan_amount": 1000000}
    approved = [
        _confident_page(
            1,
            "Crime Check Report",
            source_document_id="crime-a",
            extracted_fields={
                "report_status": "No adverse record",
                "credit_approval_status": "Approved",
            },
        )
    ]
    anomalies = run_checks(approved, system_data, system_data, "LAP")
    assert not any(anomaly.get("s_no") == 28 and anomaly["rule_id"].startswith("STATUS_") for anomaly in anomalies)

    approved[0]["extracted_fields"]["credit_approval_status"] = "Pending"
    anomalies = run_checks(approved, system_data, system_data, "LAP")
    assert any(anomaly["rule_id"] == "STATUS_CHECK_S28" for anomaly in anomalies)

    approved[0]["extracted_fields"].pop("credit_approval_status")
    anomalies = run_checks(approved, system_data, system_data, "LAP")
    assert any(anomaly["rule_id"] == "STATUS_UNVERIFIABLE_S28" for anomaly in anomalies)


def test_two_positive_technical_reports_must_be_distinct() -> None:
    pages = [
        _confident_page(
            1, "Technical Report", source_document_id="report-a",
            extracted_fields={"report_status": "positive"},
        ),
        _confident_page(
            2, "Technical Report", source_document_id="report-a",
            extracted_fields={"report_status": "positive"},
        ),
        _confident_page(3, "Application Form"),
        _confident_page(4, "Bank Statement"),
    ]
    system_data = {"loan_amount": "2500000"}

    anomalies = run_checks(pages, system_data, system_data, "LAP")
    assert any(anomaly["rule_id"] == "COUNT_STATUS_CHECK_S39" for anomaly in anomalies)

    pages[1]["source_document_id"] = "report-b"
    anomalies = run_checks(pages, system_data, system_data, "LAP")
    assert not any(anomaly["rule_id"] == "COUNT_STATUS_CHECK_S39" for anomaly in anomalies)


def test_present_legal_report_with_pending_status_needs_review() -> None:
    pages = [
        _confident_page(1, "Legal Clearance Report", extracted_fields={"clearance_status": "pending"}),
        _confident_page(2, "Application Form"),
        _confident_page(3, "Bank Statement"),
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert any(anomaly["rule_id"] == "STATUS_CHECK_S37" for anomaly in anomalies)


def test_amount_condition_boundaries_from_printed_checklist() -> None:
    pages = [
        _confident_page(1, "Application Form"),
        _confident_page(2, "Bank Statement"),
        _confident_page(3, "CRIF Report", person_id="primary"),
    ]
    common = {"people": {"primary": {"role": "primary"}}, "kyc_details_checked": True}

    for amount, s_no, expected_missing in [
        (999999, 28, False),
        (1000000, 28, True),
        (1499999, 23, False),
        (1500000, 23, True),
        (2000000, 39, False),
        (2000001, 39, True),
    ]:
        system_data = {**common, "loan_amount": amount}
        anomalies = run_checks(pages, system_data, system_data, "LAP")
        is_missing = any(
            item.get("s_no") == s_no and item["rule_id"].startswith("MISSING_DOC")
            for item in anomalies
        )
        assert is_missing is expected_missing


def test_unknown_condition_is_review_not_silent_skip() -> None:
    anomalies = run_checks([], {}, {}, "LAP")
    assert any(item["rule_id"] == "APPLICABILITY_UNKNOWN_S23" for item in anomalies)
    assert any(item["rule_id"] == "APPLICABILITY_UNKNOWN_S41" for item in anomalies)


def test_pdc_count_changes_with_nach_registration() -> None:
    five_pdcs = [
        _confident_page(
            index,
            "PDC",
            extracted_fields={
                "cheque_number": f"00000{index}",
                "account_number": "111111111111",
            },
        )
        for index in range(1, 6)
    ]
    registered = {
        "nach_registered": True,
        "people": {"primary": {"role": "primary", "account_number": "111111111111"}},
    }
    anomalies = run_checks(five_pdcs, registered, registered, "LAP")
    assert not any(item.get("s_no") == 41 and item["rule_id"].startswith("MISSING_DOC") for item in anomalies)

    unregistered = {**registered, "nach_registered": False}
    anomalies = run_checks(five_pdcs, unregistered, unregistered, "LAP")
    assert any(
        item.get("s_no") == 41
        and item["rule_id"].startswith("MISSING_DOC")
        and "10" in str(item.get("expected_value"))
        for item in anomalies
    )


def test_pdc_count_uses_explicit_nach_status_from_banking_approval() -> None:
    pages = [
        _confident_page(
            1,
            "Bank Statement",
            extracted_fields={"nach_status": "done"},
        ),
        _confident_page(
            2,
            "PDC",
            extracted_fields={
                "pdc_leaves": [
                    {
                        "cheque_number": f"00000{index}",
                        "account_number": "111111111111",
                        "is_cancelled": False,
                    }
                    for index in range(1, 6)
                ]
            },
        ),
    ]
    trusted = {
        "people": {"primary": {"role": "primary", "account_number": "111111111111"}}
    }
    anomalies = run_checks(pages, trusted, trusted, "LAP")
    assert not any(item.get("s_no") == 41 for item in anomalies)
    assert not any(item.get("s_no") == 42 for item in anomalies)


def test_pdc_without_trusted_owner_is_review_not_applicant_credit() -> None:
    pages = [
        _confident_page(
            1,
            "PDC",
            extracted_fields={
                "pdc_leaves": [
                    {"cheque_number": f"00000{index}", "is_cancelled": False}
                    for index in range(1, 6)
                ]
            },
        )
    ]

    anomalies = run_checks(
        pages,
        {"nach_registered": True},
        {"nach_registered": True},
        "LAP",
    )

    assert any(item["rule_id"] == "PDC_OWNER_UNVERIFIABLE_S41" for item in anomalies)
    assert not any(
        item.get("s_no") == 41 and item["rule_id"].startswith("MISSING_DOC")
        for item in anomalies
    )


def test_pdc_counts_are_separated_by_repayment_owner_and_coapplicant() -> None:
    leaves = [
        {
            "cheque_number": f"00000{index}",
            "account_number": "111111111111",
            "account_holder_name": "Ravi Kumar",
            "is_cancelled": False,
        }
        for index in range(1, 6)
    ] + [
        {
            "cheque_number": f"00010{index}",
            "account_number": "222222222222",
            "account_holder_name": "Neha Kumar",
            "is_cancelled": False,
        }
        for index in range(1, 4)
    ]
    pages = [
        _confident_page(
            1,
            "PDC",
            extracted_fields={
                "cheque_numbers": [leaf["cheque_number"] for leaf in leaves],
                "pdc_leaves": leaves,
            },
        )
    ]
    system_data = {
        "nach_registered": True,
        "people": {
            "primary": {
                "role": "primary",
                "applicant_name": "Ravi Kumar",
                "bank_account_number": "111111111111",
            },
            "coapplicant_1": {
                "role": "coapplicant",
                "applicant_name": "Neha Kumar",
                "bank_account_number": "222222222222",
            },
        },
    }

    anomalies = run_checks(pages, system_data, system_data, "LAP")

    assert not any(item.get("s_no") in {41, 43} for item in anomalies)


def test_pdc_coapplicant_shortfall_is_not_filled_by_primary_cheques() -> None:
    leaves = [
        {
            "cheque_number": f"00000{index}",
            "account_number": "111111111111",
            "is_cancelled": False,
        }
        for index in range(1, 6)
    ] + [
        {
            "cheque_number": f"00010{index}",
            "account_number": "222222222222",
            "is_cancelled": False,
        }
        for index in range(1, 3)
    ]
    pages = [_confident_page(1, "PDC", extracted_fields={"pdc_leaves": leaves})]
    system_data = {
        "nach_registered": True,
        "people": {
            "primary": {"role": "primary", "bank_account_number": "111111111111"},
            "coapplicant_1": {"role": "coapplicant", "bank_account_number": "222222222222"},
        },
    }

    anomalies = run_checks(pages, system_data, system_data, "LAP")

    assert not any(item.get("s_no") == 41 for item in anomalies)
    assert any(
        item.get("s_no") == 43
        and item.get("person_id") == "coapplicant_1"
        and "2 found" in str(item.get("found_value"))
        for item in anomalies
    )


def test_insurance_forms_need_affirmative_signature_evidence() -> None:
    pages = [
        _confident_page(1, "Life Insurance Form", extracted_fields={"signature_present": True}),
        _confident_page(2, "Property Insurance Form", extracted_fields={}),
    ]

    anomalies = run_checks(pages, {}, {}, "LAP")

    assert any(
        item.get("s_no") == 22
        and item.get("document_type") == "Property Insurance Form"
        and item.get("rule_id") == "FIELD_UNVERIFIABLE_S22"
        for item in anomalies
    )


def test_ach_not_registered_physical_nach_and_bsr_remain_manual() -> None:
    pages = [
        _confident_page(1, "ACH Approval Document"),
        _confident_page(2, "Bank Signature Verification"),
        _confident_page(3, "NACH Form"),
        _confident_page(4, "NACH Form"),
    ]
    system_data = {"nach_registered": False}
    anomalies = run_checks(pages, system_data, system_data, "LAP")
    assert not any(item.get("s_no") == 42 for item in anomalies)
    manual = {item["s_no"]: item for item in get_human_review_items("LAP")}
    assert 42 in manual
    assert "physical NACH" in manual[42]["description"]


def test_negative_or_referred_fi_requires_approval_letter() -> None:
    pages = [_confident_page(1, "FI Report")]
    negative = {"loan_amount": 1500000, "fi_report_status": "negative"}
    anomalies = run_checks(pages, negative, negative, "LAP")
    assert any(
        item.get("s_no") == 23 and item.get("document_type") == "FI Approval Letter"
        for item in anomalies
    )

    positive = {"loan_amount": 1500000, "fi_report_status": "positive"}
    anomalies = run_checks(pages, positive, positive, "LAP")
    assert not any(
        item.get("s_no") == 23 and item.get("document_type") == "FI Approval Letter"
        for item in anomalies
    )


def test_utility_bill_age_is_not_cross_checked() -> None:
    old_date = (datetime.now() - timedelta(days=75)).date().isoformat()
    pages = [
        _confident_page(1, "Utility Bill", extracted_fields={"bill_date": old_date}),
        _confident_page(2, "Application Form"),
    ]
    anomalies = run_checks(pages, {}, {}, "LAP")
    assert not any(
        item["rule_id"] in {"DATE_CHECK_S6", "FIELD_VALUE_MISSING_S6"}
        for item in anomalies
    )


def test_coapplicant_presence_and_match_verifies_against_correct_person() -> None:
    """Ensure that a co-applicant's PAN is matched against their own reference data, not the primary applicant's."""
    pages = [
        _confident_page(
            1,
            "PAN Card",
            person_id="coapplicant_1",
            extracted_fields={"pan_number": "TSTBB0002T"},
        ),
        _confident_page(2, "Application Form"),
    ]

    system_data = {
        "pan_number": "TSTAA0001T",  # primary PAN
        "applicant_name": "Aarav Demoaq",
        "reference_data": {
            "primary": {
                "person_id": "primary",
                "applicant_name": "Aarav Demoaq",
                "pan_number": "TSTAA0001T",
            },
            "coapplicant_1": {
                "person_id": "coapplicant_1",
                "applicant_name": "Aarav Demoat",
                "pan_number": "TSTBB0002T",
            },
        },
    }

    # If the fix works:
    # 1. It checks the coapplicant_1 page against coapplicant_1 reference PAN ("TSTBB0002T") and finds a MATCH.
    # 2. No FIELD_MISMATCH anomaly should be produced.
    anomalies = run_checks(pages, system_data, system_data, "LAP")
    mismatch_anomalies = [
        item for item in anomalies if item.get("rule_id", "").startswith("FIELD_MISMATCH")
    ]
    assert not mismatch_anomalies, f"Found unexpected mismatch anomalies: {mismatch_anomalies}"
