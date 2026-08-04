from services.checklist_engine import run_checks
from services.consistency_checks import run_consistency_checks
from services.field_verification import verify_address
from services.page_quality import is_confident_document_match


def _anomaly_text(anomalies: list[dict]) -> str:
    return repr(anomalies)


def test_name_consistency_ignores_honorifics() -> None:
    pages = [{
        "page_number": 1,
        "document_type": "Bank Statement",
        "person_id": "primary",
        "extracted_fields": {"account_holder_name": "Mr. Aarav Demoaq"},
    }]
    trusted = {"people": {"primary": {"applicant_name": "Aarav Demoaq"}}}
    assert not [
        item for item in run_consistency_checks(pages, trusted)
        if item["rule_id"].startswith(("TRUSTED_", "CROSS_DOCUMENT_"))
        and "NAME_MISMATCH" in item["rule_id"]
    ]


def test_address_consistency_tolerates_minor_ocr_spellings_with_same_pin() -> None:
    pages = [
        {
            "page_number": 1,
            "document_type": "CAM",
            "person_id": "coapplicant_2",
            "extracted_fields": {
                "address": "W/O: Ukar Lal, semah bakhta, Semlibakta, Jhalawar, Suilia, Rajasthan, 326502"
            },
        },
        {
            "page_number": 2,
            "document_type": "Aadhaar",
            "person_id": "coapplicant_2",
            "extracted_fields": {
                "address": "W/O: Ukar Lal, semali bakhta, Semlibakta, Jhalawar, Sulia, Rajasthan, 326502"
            },
        },
    ]
    trusted = {
        "people": {
            "coapplicant_2": {
                "applicant_name": "Aarav Demoar",
                "address": "W/O: Ukar Lal",
            }
        }
    }
    assert not [
        item for item in run_consistency_checks(pages, trusted)
        if "ADDRESS_MISMATCH" in item["rule_id"]
    ]


def test_short_trusted_relationship_address_matches_ocr_variant() -> None:
    result = verify_address(
        "S/O KANMA MEHAR SEMLI BAKTA SEMLI",
        "S/O: Kanha",
    )
    assert result.match is True


def page(number: int, document_type: str, person_id: str | None = None, **fields):
    return {
        "page_number": number,
        "document_type": document_type,
        "page_type": "digital",
        "classification_confidence": 0.99,
        "person_id": person_id,
        "extracted_fields": fields,
    }


def test_normal_case_does_not_run_bt_rows() -> None:
    anomalies = run_checks(
        [page(1, "Application Form"), page(2, "Bank Statement")],
        {"case_type": "Normal Case"},
        {"case_type": "Normal Case"},
        "LAP",
    )
    assert not any(item.get("s_no") in {25, 26, 36} for item in anomalies)


def test_bt_case_runs_all_bt_rows() -> None:
    anomalies = run_checks(
        [page(1, "Application Form"), page(2, "Bank Statement")],
        {"case_type": "BT Case"},
        {"case_type": "BT Case"},
        "LAP",
    )
    assert {25, 26, 36}.issubset({item.get("s_no") for item in anomalies})


def test_pdc_count_is_enforced_for_each_qualifying_person() -> None:
    trusted = {
        "nach_registered": True,
        "people": {
            "primary": {"role": "primary", "applicant_name": "A"},
            "coapplicant_1": {"role": "coapplicant", "applicant_name": "B", "income_earner": True},
        },
    }
    pages = [page(number, "PDC", "coapplicant_1") for number in range(1, 3)]
    pages += [page(10, "Application Form"), page(11, "Bank Statement")]
    anomalies = run_checks(pages, trusted, trusted, "LAP")
    assert any(item.get("s_no") == 43 and item.get("person_id") == "coapplicant_1" for item in anomalies)


def test_garbage_name_and_masked_dob_do_not_create_trusted_mismatches() -> None:
    trusted = {
        "people": {
            "primary": {
                "applicant_name": "Aarav Demoaq",
                "date_of_birth": "18-May-1994",
                "address": "S/O: Aarav Demoat",
            },
            "coapplicant_2": {
                "applicant_name": "Aarav Demoar",
                "date_of_birth": "01-January-1962",
            },
        }
    }
    anomalies = run_consistency_checks(
        [
            page(1, "Aadhaar", "primary", applicant_name="c/o , s/o", address="Landmark Locality City / District Pin Code"),
            page(2, "Voter ID", "coapplicant_2", date_of_birth="XX/XX/1963"),
            page(3, "CIBIL Report", "primary", applicant_name="Aarav Demoar"),
        ],
        trusted,
    )
    rules = {item["rule_id"] for item in anomalies}
    assert "TRUSTED_APPLICANT_NAME_MISMATCH" not in rules
    assert "TRUSTED_DATE_OF_BIRTH_MISMATCH" not in rules
    assert "TRUSTED_ADDRESS_MISMATCH" not in rules


def test_bilingual_application_form_skips_second_language_anomaly() -> None:
    anomalies = run_consistency_checks(
        [
            {
                "page_number": 1,
                "document_type": "Application Form",
                "ocr_text": "Loan Application Form आवेदक का नाम Aarav Demoaq",
                "extracted_fields": {"applicant_name": "Aarav Demoaq"},
            }
        ],
        {"people": {"primary": {"applicant_name": "Aarav Demoaq"}}},
    )
    assert not any(item["rule_id"] == "APPLICATION_SECOND_LANGUAGE_MISSING" for item in anomalies)


def test_name_address_and_bureau_score_consistency() -> None:
    trusted = {
        "people": {
            "primary": {
                "applicant_name": "Aarav Demoaq",
                "address": "Ward 2 Jhalawar Rajasthan 326001",
            }
        }
    }
    anomalies = run_consistency_checks(
        [
            page(1, "Aadhaar", "primary", applicant_name="Aarav Demoaq", address="Ward 2 Jhalawar Rajasthan 326001"),
            page(2, "Bank Statement", "primary", account_holder_name="Piru Lal", address="Ward 9 Kota Rajasthan 324001"),
            page(3, "CIBIL Report", "primary", applicant_name="Aarav Demoaq", credit_score="950"),
        ],
        trusted,
    )
    rules = {item["rule_id"] for item in anomalies}
    assert "TRUSTED_APPLICANT_NAME_MISMATCH" in rules
    assert "AADHAAR_ADDRESS_MISMATCH" in rules
    assert "BUREAU_SCORE_MISSING" in rules


def test_bureau_valid_first_page_suppresses_continuation_score_flags() -> None:
    trusted = {"people": {"primary": {"applicant_name": "Aarav Demoaq"}}}
    anomalies = run_consistency_checks(
        [
            {
                **page(1, "CRIF Report", "primary", applicant_name="Aarav Demoaq", credit_score="786"),
                "ocr_text": "CRIF Credit Information Report For Aarav Demoaq CRIF HM Score(S): SCORE NAME RANGE SCORE 786",
                "detected_page_number": 1,
            },
            {
                **page(2, "CRIF Report", "primary", credit_score="unknown"),
                "ocr_text": "Account Information continuation",
                "detected_page_number": 1,
            },
        ],
        trusted,
    )
    assert not any(item["rule_id"].startswith("BUREAU_SCORE") for item in anomalies)


def test_blank_bureau_score_table_emits_one_document_level_flag() -> None:
    trusted = {"people": {"primary": {"applicant_name": "Aarav Demoar"}}}
    anomalies = run_consistency_checks(
        [
            {
                **page(1, "CRIF Report", "primary", applicant_name="Aarav Demoar"),
                "ocr_text": "CRIF Credit Information Report For Aarav Demoar CRIF HM Score(S): SCORE NAME RANGE SCORE",
                "detected_page_number": 1,
            },
            {
                **page(2, "CRIF Report", "primary"),
                "ocr_text": "Appendix Section Code Description",
                "detected_page_number": 1,
            },
        ],
        trusted,
    )
    score_flags = [item for item in anomalies if item["rule_id"] == "BUREAU_SCORE_MISSING"]
    assert len(score_flags) == 1
    assert score_flags[0]["page_number"] == 1


def test_repayment_schedule_does_not_satisfy_bank_statement_rules() -> None:
    schedule = page(63, "Bank Statement", "primary")
    schedule["ocr_text"] = "Repayment Schedule under Equated Periodic Instalment EMI (In Rs.)"
    schedule["extracted_fields"] = {
        "statement_period_start": "3007.00",
        "statement_period_end": "238241",
    }
    assert is_confident_document_match(schedule, "Bank Statement") is False


def test_multi_person_cam_rows_are_compared_to_the_correct_people() -> None:
    trusted = {
        "people": {
            "primary": {"applicant_name": "Aarav Demoaq", "phone_number": "9000000001"},
            "coapplicant_1": {"applicant_name": "Aarav Demoat", "phone_number": "9000000002"},
            "coapplicant_2": {"applicant_name": "Aarav Demoar", "phone_number": "9000000003"},
        }
    }
    anomalies = run_consistency_checks(
        [
            page(
                1,
                "CAM",
                "primary",
                person_records=[
                    {"applicant_name": "Aarav Demoaq", "phone_number": "9000000001"},
                    {"applicant_name": "Aarav Demoat", "phone_number": "9000000002"},
                    {"applicant_name": "Aarav Demoar", "phone_number": "9000000002"},
                ],
            )
        ],
        trusted,
    )
    phone_flags = [item for item in anomalies if item["rule_id"] == "TRUSTED_PHONE_NUMBER_MISMATCH"]
    assert len(phone_flags) == 1
    assert phone_flags[0]["person_id"] == "coapplicant_2"


def test_parent_spouse_relationship_chain_is_consistent() -> None:
    trusted = {
        "people": {
            "primary": {"applicant_name": "Child", "relationship": "self"},
            "coapplicant_1": {"applicant_name": "Mother", "relationship": "mother"},
        }
    }
    anomalies = run_consistency_checks(
        [
            page(1, "Aadhaar", "primary", relationship_qualifier="S/O", related_person_name="Father"),
            page(2, "Aadhaar", "coapplicant_1", relationship_qualifier="W/O", related_person_name="Father"),
        ],
        trusted,
    )
    assert not any(item["rule_id"] == "RELATIONSHIP_QUALIFIER_MISMATCH" for item in anomalies)


def test_short_trusted_address_prefix_matches_full_aadhaar_address() -> None:
    trusted = {
        "people": {"primary": {"applicant_name": "Aarav Demoaq", "address": "S/O: Aarav Demoat"}}
    }
    anomalies = run_consistency_checks(
        [page(1, "Aadhaar", "primary", address="S/O: Aarav Demoat, Semlibakta, Rajasthan 326502")],
        trusted,
    )
    assert not any(item["rule_id"] == "TRUSTED_ADDRESS_MISMATCH" for item in anomalies)


def test_address_relationship_qualifier_spacing_is_equivalent() -> None:
    trusted = {
        "people": {"primary": {"applicant_name": "Aarav Demoar", "address": "W/O: Ukar Lal"}}
    }
    anomalies = run_consistency_checks(
        [
            page(
                1,
                "Aadhaar",
                "primary",
                address="WO: Ukar Lal, semali bakhta, Semlibakta, Jhalawar, Sulia, Rajasthan, 326502",
            ),
            page(
                2,
                "Application Form",
                "primary",
                address="W/O: Ukar Lal, semali bakhta, Semlibakta, Sulia, Pachpahar, Jhalawar, Rajasthan, India, 326502",
            ),
        ],
        trusted,
    )
    assert not any(item["rule_id"] == "AADHAAR_ADDRESS_MISMATCH" for item in anomalies)


def test_application_names_are_verified_from_visible_form_text() -> None:
    trusted = {
        "people": {
            "primary": {"applicant_name": "Aarav Demoaq"},
            "coapplicant_1": {"applicant_name": "Aarav Demoat"},
            "coapplicant_2": {"applicant_name": "Aarav Demoar"},
        }
    }
    form = page(1, "Application Form", "primary", applicant_name="bad OCR label")
    form["ocr_text"] = "Applicant: Aarav Demoaq\nCo-applicants: Aarav Demoat, Aarav Demoar"
    anomalies = run_consistency_checks([form], trusted)
    assert not any(item["rule_id"] == "APPLICATION_NAME_MISMATCH" for item in anomalies)


def test_missing_application_name_is_flagged_when_not_on_form() -> None:
    trusted = {
        "people": {
            "primary": {"applicant_name": "Aarav Demoaq"},
            "coapplicant_1": {"applicant_name": "Aarav Demoat"},
        }
    }
    form = page(1, "Application Form", "primary", applicant_name="Aarav Demoaq")
    form["ocr_text"] = "Customer Application Form\nApplicant: Aarav Demoaq"
    anomalies = run_consistency_checks([form], trusted)
    mismatches = [item for item in anomalies if item["rule_id"] == "APPLICATION_NAME_MISMATCH"]
    assert len(mismatches) == 1
    assert mismatches[0]["person_id"] == "coapplicant_1"
    assert mismatches[0]["expected_value"] == "Aarav Demoat"
    assert mismatches[0]["found_value"] == "Aarav Demoaq"


def test_missing_application_names_flag_when_form_has_no_extracted_names() -> None:
    trusted = {
        "people": {
            "primary": {"applicant_name": "Aarav Demoaq"},
            "coapplicant_1": {"applicant_name": "Aarav Demoat"},
        }
    }
    form = page(1, "Application Form", "primary")
    form["ocr_text"] = "Customer Application Form\nSourcing Details\nLoan Product Group"
    anomalies = run_consistency_checks([form], trusted)
    mismatches = [item for item in anomalies if item["rule_id"] == "APPLICATION_NAME_MISMATCH"]
    assert {item["person_id"] for item in mismatches} == {"primary", "coapplicant_1"}
    assert all(item["found_value"] == "Name not extracted" for item in mismatches)


def test_unkar_onkar_name_variant_is_not_a_trusted_mismatch() -> None:
    trusted = {
        "people": {
            "coapplicant_1": {"applicant_name": "Aarav Demoat", "address": "S/O: Kanha"},
        }
    }
    anomalies = run_consistency_checks(
        [page(1, "Utility Bill", "coapplicant_1", applicant_name="ONKAR LAL")],
        trusted,
    )
    assert not any("NAME_MISMATCH" in item["rule_id"] for item in anomalies)


def test_glued_ukarlal_address_prefix_matches() -> None:
    result = verify_address(
        "Wo: UkarLal, semali bakhta, Semlibakta, Jhalawar, Sulia, Rajasthan, 326502",
        "W/O : Ukar Lal",
    )
    assert result.match is True


def test_bureau_phone_is_not_compared_to_trusted_phone() -> None:
    trusted = {
        "people": {
            "coapplicant_2": {
                "applicant_name": "Aarav Demoar",
                "phone_number": "9000000003",
            }
        }
    }
    anomalies = run_consistency_checks(
        [page(1, "CRIF Report", "coapplicant_2", applicant_name="Aarav Demoar", phone_number="9000000002")],
        trusted,
    )
    assert not any("PHONE" in item["rule_id"] for item in anomalies)


def test_cersai_dob_noise_is_not_a_trusted_mismatch() -> None:
    trusted = {
        "people": {
            "primary": {
                "applicant_name": "Aarav Demoaq",
                "date_of_birth": "18-May-1994",
                "pan_number": "TSTAA0001T",
            }
        }
    }
    anomalies = run_consistency_checks(
        [page(1, "CERSAI Report", "primary", applicant_name="Aarav Demoaq", pan_number="TSTAA0001T", date_of_birth="1994-12-05")],
        trusted,
    )
    assert not any("DATE_OF_BIRTH" in item["rule_id"] for item in anomalies)


def test_bureau_apr_month_and_branch_id_are_not_compared_to_loan_data() -> None:
    trusted = {
        "apr": "29.82",
        "branch": "JHALAWAR",
        "people": {"primary": {"applicant_name": "Aarav Demoaq"}},
    }
    anomalies = run_consistency_checks(
        [page(1, "CIBIL Report", "primary", applicant_name="Aarav Demoaq", apr="MAR", branch="ID")],
        trusted,
    )
    assert not any("APR" in item["rule_id"] or "BRANCH" in item["rule_id"] for item in anomalies)


def test_address_like_name_candidate_does_not_create_high_name_mismatch() -> None:
    trusted = {"people": {"primary": {"applicant_name": "Aarav Demoaq"}}}
    anomalies = run_consistency_checks(
        [page(1, "Application Form", "primary", applicant_name="Semali Bakhata")],
        trusted,
    )
    assert not [
        item for item in anomalies
        if item["severity"] == "HIGH" and "NAME" in item["rule_id"]
    ]
    assert "Semali Bakhata" not in _anomaly_text(anomalies)
    assert not any("NAME_EXTRACTION" in item["rule_id"] for item in anomalies)


def test_relationship_label_name_candidate_does_not_create_cross_document_mismatch() -> None:
    trusted = {"people": {"primary": {"applicant_name": "Aarav Demoaq"}}}
    anomalies = run_consistency_checks(
        [
            page(1, "Aadhaar", "primary", applicant_name="Aarav Demoaq"),
            page(2, "Application Form", "primary", applicant_name="C/O"),
            page(3, "Bank Statement", "primary", account_holder_name="S/O"),
            page(4, "PAN", "primary", applicant_name="F/O"),
        ],
        trusted,
    )
    assert not any(item["rule_id"] == "CROSS_DOCUMENT_APPLICANT_NAME_MISMATCH" for item in anomalies)
    assert not any(item["rule_id"] == "TRUSTED_APPLICANT_NAME_MISMATCH" for item in anomalies)
    assert "C/O" not in _anomaly_text(anomalies)
    assert "S/O" not in _anomaly_text(anomalies)
    assert "F/O" not in _anomaly_text(anomalies)


def test_inherited_unknown_page_name_without_anchor_is_manual_review_not_high_mismatch() -> None:
    trusted = {"people": {"primary": {"applicant_name": "Sita Kumar"}}}
    anomalies = run_consistency_checks(
        [
            {
                "page_number": 2,
                "document_type": "Application Form",
                "person_id": "primary",
                "extracted_fields": {
                    "applicant_name": "Ramesh Kumar",
                    "_identity_extraction_reliable": False,
                },
            }
        ],
        trusted,
    )
    assert not any(item["severity"] == "HIGH" and "NAME" in item["rule_id"] for item in anomalies)
    assert "Ramesh Kumar" not in _anomaly_text(anomalies)
    assert not any("NAME_EXTRACTION" in item["rule_id"] for item in anomalies)


def test_duplicated_trusted_name_token_is_not_a_mismatch() -> None:
    # Trusted dumps sometimes repeat a token ("Aarav Demoak").
    trusted = {"people": {"primary": {"applicant_name": "Aarav Demoak"}}}
    anomalies = run_consistency_checks(
        [page(1, "Aadhaar", "primary", applicant_name="Kuldeep")],
        trusted,
    )
    assert not any("NAME_MISMATCH" in item["rule_id"] for item in anomalies)


def test_name_with_father_tokens_is_not_a_trusted_mismatch() -> None:
    # "Given + father's name + surname" identifies the same person under
    # Indian naming conventions as the trusted "Surname Given" form.
    trusted = {
        "people": {
            "primary": {
                "applicant_name": "Suthar Anupkumar",
                "father_name": "Chetanbhai Mohanlal Suthar",
            }
        }
    }
    anomalies = run_consistency_checks(
        [page(1, "PAN", "primary", applicant_name="Anupkumar Chetanbhai Suthar")],
        trusted,
    )
    assert not any("NAME_MISMATCH" in item["rule_id"] for item in anomalies)


def test_reordered_name_tokens_are_not_a_trusted_mismatch() -> None:
    trusted = {"people": {"primary": {"applicant_name": "Suthar Anupkumar"}}}
    anomalies = run_consistency_checks(
        [page(1, "PAN", "primary", applicant_name="Anupkumar Suthar")],
        trusted,
    )
    assert not any("NAME_MISMATCH" in item["rule_id"] for item in anomalies)


def test_unassigned_person_fields_skip_trusted_checks_in_single_person_manifest() -> None:
    # A guarantor's document left unassigned must not be compared against the
    # sole trusted person.
    trusted = {"people": {"primary": {"applicant_name": "Suthar Anupkumar"}}}
    guarantor_page = page(1, "Aadhaar", None, applicant_name="Solanki Jayesh Chamanbhai")
    guarantor_page["person_id"] = "unassigned"
    anomalies = run_consistency_checks([guarantor_page], trusted)
    assert not any(
        "TRUSTED_" in item["rule_id"] and "MISMATCH" in item["rule_id"]
        for item in anomalies
    )
