from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

import database.db as db
import routes.review as review
import services.reprocessing as reprocessing
from database.db import get_connection, init_db
from main import app
from services.progress_tracker import get_progress, start_tracking


def _seed_pdf_application(tmp_path: Path, *, progress_status: str = "failed") -> tuple[int, Path]:
    init_db()
    pdf_path = tmp_path / "source.pdf"
    import fitz

    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Evidence page for operational review")
    document.save(pdf_path)
    document.close()
    with get_connection() as connection:
        application_id = int(
            connection.execute(
                """
                INSERT INTO applications (loan_id, applicant_name, product_type, branch, status)
                VALUES (?, ?, ?, ?, ?)
                RETURNING id
                """,
                ("OPS-001", "Ramesh Kumar", "LAP", "Delhi", "pipeline_failed"),
            ).fetchone()["id"]
        )
        connection.execute(
            """
            INSERT INTO uploaded_files (
                application_id, file_path, original_filename, total_pages, digital_pages, scanned_pages
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (application_id, str(pdf_path), "source.pdf", 1, 1, 0),
        )
    start_tracking(application_id, total_pages=1, digital_pages=1)
    with get_connection() as connection:
        connection.execute(
            "UPDATE pipeline_progress SET status = ?, stage = ? WHERE application_id = ?",
            (progress_status, progress_status, application_id),
        )
    return application_id, pdf_path


def test_progress_marks_old_processing_job_stale(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "dmef.db")
    application_id, _ = _seed_pdf_application(tmp_path, progress_status="processing")
    old_time = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    with get_connection() as connection:
        connection.execute(
            "UPDATE pipeline_progress SET updated_at = ? WHERE application_id = ?",
            (old_time, application_id),
        )

    progress = get_progress(application_id)

    assert progress is not None
    assert progress["operational_status"] == "stale"
    assert progress["is_stale"] is True
    assert progress["retryable"] is True


def test_source_pdf_endpoint_returns_inline_evidence(tmp_path, monkeypatch, auth_headers) -> None:
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "dmef.db")
    application_id, pdf_path = _seed_pdf_application(tmp_path)
    client = TestClient(app)

    response = client.get(
        f"/review/applications/{application_id}/source-pdf", headers=auth_headers
    )

    assert response.status_code == 200
    assert response.content == pdf_path.read_bytes()
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")


def test_source_pdf_cache_avoids_repeated_object_store_download(monkeypatch) -> None:
    source = b"cached-pdf"
    calls = 0

    class _Store:
        def get(self, key: str) -> bytes:
            nonlocal calls
            calls += 1
            assert key == "applications/9/source/source.pdf"
            return source

    monkeypatch.setattr(
        "services.storage.refs.get_ref",
        lambda owner_table, owner_id, purpose: {
            "storage_key": "applications/9/source/source.pdf",
            "created_at": "2026-10-07T00:00:00+00:00",
            "size_bytes": len(source),
        },
    )
    monkeypatch.setattr("services.storage.get_store", lambda: _Store())
    monkeypatch.setattr(
        review,
        "load_latest_uploaded_file",
        lambda application_id: {"original_filename": "source.pdf"},
    )
    review._SOURCE_CACHE.clear()

    first = review._application_source_bytes(9)
    second = review._application_source_bytes(9)

    assert first == second == (source, "source.pdf", "2026-10-07T00:00:00+00:00")
    assert calls == 1


def test_source_page_serves_persisted_preview_without_loading_source_pdf(monkeypatch) -> None:
    class _Store:
        def get(self, key: str) -> bytes:
            assert key == "preview-key"
            return b"\x89PNG persisted-preview"

    monkeypatch.setattr("services.evidence_previews.source_version", lambda application_id: "v1")
    monkeypatch.setattr(
        "services.evidence_previews.preview_key",
        lambda application_id, version, page_number: "preview-key",
    )
    monkeypatch.setattr("services.storage.get_store", lambda: _Store())

    response = review.get_application_source_page(9, 1, dpi=150)

    assert response.body == b"\x89PNG persisted-preview"
    assert response.headers["cache-control"] == "private, max-age=3600"


def test_source_page_endpoint_renders_exact_page_image(tmp_path, monkeypatch, auth_headers) -> None:
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "dmef.db")
    application_id, _ = _seed_pdf_application(tmp_path)
    client = TestClient(app)

    response = client.get(
        f"/review/applications/{application_id}/source-page/1", headers=auth_headers
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")
    assert (
        client.get(
            f"/review/applications/{application_id}/source-page/2", headers=auth_headers
        ).status_code
        == 404
    )


def test_failed_application_can_be_queued_for_reprocess(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "dmef.db")
    application_id, _ = _seed_pdf_application(tmp_path)
    submitted = []
    monkeypatch.setattr(reprocessing, "submit_job", lambda *args: submitted.append(args))

    result = reprocessing.queue_application_reprocess(application_id)

    assert result["pipeline_status"] == "queued"
    assert result["previous_pipeline_status"] == "failed"
    assert submitted
    with get_connection() as connection:
        job = connection.execute(
            "SELECT job_type, status FROM pipeline_jobs WHERE id = ?", (result["job_id"],)
        ).fetchone()
        audit = connection.execute(
            "SELECT action FROM audit_log WHERE application_id = ? ORDER BY id DESC LIMIT 1",
            (application_id,),
        ).fetchone()
    assert dict(job) == {"job_type": "pdf_reprocess", "status": "queued"}
    assert audit["action"] == "pipeline_reprocess_queued"


def test_explicit_restart_can_reprocess_a_completed_application(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "dmef.db")
    application_id, _ = _seed_pdf_application(tmp_path, progress_status="completed")
    submitted = []
    monkeypatch.setattr(reprocessing, "submit_job", lambda *args: submitted.append(args))

    result = reprocessing.restart_application(
        application_id,
        from_checkpoint=True,
        refresh_cached_ocr=True,
    )

    assert result["previous_pipeline_status"] == "completed"
    assert result["resume_from_checkpoint"] is True
    assert result["refresh_cached_ocr"] is True
    assert submitted


def test_source_document_resolves_original_member_within_one_case(tmp_path, monkeypatch, auth_headers):
    from zipfile import ZipFile

    import fitz

    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "dmef.db")
    app_id, merged = _seed_pdf_application(tmp_path)
    archive_path = tmp_path / "submission.zip"
    with fitz.open() as member:
        member.new_page().insert_text((72, 72), "Original statement")
        original = member.tobytes()
    with ZipFile(archive_path, "w") as archive:
        archive.writestr("Statements/Bank.pdf", original)
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO intake_packages(package_id,application_id,source_filename,source_zip_path,"
            "normalized_pdf_path,total_files,total_pages) VALUES (?,?,?,?,?,?,?)",
            ("package-one", app_id, "submission.zip", str(archive_path), str(merged), 1, 1),
        )
        conn.execute(
            "INSERT INTO intake_documents(package_id,source_document_id,original_filename,file_type,"
            "source_size_bytes,page_count,internal_page_start,internal_page_end) VALUES(?,?,?,?,?,1,1,1)",
            ("package-one", "file-0001", "Statements/Bank.pdf", "pdf", len(original)),
        )
    client = TestClient(app)
    def fetch(case, page):
        return client.get(f"/review/applications/{case}/source-document/{page}", headers=auth_headers)
    assert fetch(app_id, 1).content == original
    assert fetch(app_id, 2).status_code == 404
    assert fetch(app_id + 1, 1).status_code == 404
    archive_path.unlink()
    with fitz.open(stream=fetch(app_id, 1).content, filetype="pdf") as restored:
        assert restored.page_count == 1
        assert "Evidence page" in restored[0].get_text()
