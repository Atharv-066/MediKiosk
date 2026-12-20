"""Phase 3: upload hardening (type detection, size limit, OCR failure handling)."""

import pytest

from conftest import MINIMAL_PDF, create_patient, image_bytes

URL = "/api/v1/patients/{}/documents"


def upload(client, headers, patient_id, name, payload, mime="application/octet-stream"):
    return client.post(URL.format(patient_id), headers=headers,
                       files={"file": (name, payload, mime)}, data={"document_type": "Report"})


@pytest.mark.parametrize("name,fmt,expected_type", [
    ("scan.png", "PNG", "image/png"),
    ("photo.jpg", "JPEG", "image/jpeg"),
    ("photo.jpeg", "JPEG", "image/jpeg"),
])
def test_valid_images_are_accepted(client, name, fmt, expected_type):
    headers = create_patient(client, "PAT-U")
    response = upload(client, headers, "PAT-U", name, image_bytes(fmt), "text/plain")  # wrong client MIME is ignored
    assert response.status_code == 200, response.text
    document = response.json()["document"]
    assert document["ocr_status"] == "completed"
    assert document["content_type"] == expected_type
    assert "stored_file" not in document


def test_valid_pdf_is_accepted(client):
    headers = create_patient(client, "PAT-U")
    response = upload(client, headers, "PAT-U", "report.pdf", MINIMAL_PDF, "image/png")
    assert response.status_code == 200, response.text
    assert response.json()["document"]["content_type"] == "application/pdf"


@pytest.mark.parametrize("payload", [
    b"<script>alert(1)</script>",
    b"MZ\x90\x00 not really an exe",
    b"%PDF-1.4 truncated, no end marker",
    b"\x89PNG\r\n\x1a\n broken",
])
def test_fake_extension_and_malformed_files_are_rejected(client, payload):
    headers = create_patient(client, "PAT-U")
    for name in ("evil.png", "evil.pdf", "evil.jpg"):
        response = upload(client, headers, "PAT-U", name, payload, "image/png")
        assert response.status_code == 400, (name, response.text)


def test_real_png_renamed_with_a_wrong_extension_is_stored_by_its_real_type(client):
    headers = create_patient(client, "PAT-U")
    response = upload(client, headers, "PAT-U", "scan.pdf", image_bytes("PNG"), "application/pdf")
    assert response.status_code == 200
    assert response.json()["document"]["content_type"] == "image/png"


def test_empty_and_unsupported_formats(client):
    headers = create_patient(client, "PAT-U")
    assert upload(client, headers, "PAT-U", "a.png", b"").status_code == 400
    assert upload(client, headers, "PAT-U", "a.gif", b"GIF89a" + b"0" * 50).status_code == 400
    assert upload(client, headers, "PAT-U", "a.txt", b"plain text").status_code == 400


def test_oversized_upload_is_rejected_while_reading(client):
    headers = create_patient(client, "PAT-U")
    too_big = image_bytes("PNG") + b"\x00" * (10 * 1024 * 1024)
    response = upload(client, headers, "PAT-U", "big.png", too_big, "image/png")
    assert response.status_code == 413


def test_exactly_at_the_limit_is_not_rejected_for_size(client, monkeypatch):
    from app.api import patient_record as api

    monkeypatch.setattr(api, "MAX_DOCUMENT_SIZE", 1024 * 1024)
    headers = create_patient(client, "PAT-U")
    # Pad inside the PDF body so the %%EOF / startxref tail stays valid and the size is exact.
    payload = MINIMAL_PDF[:-30] + b" " * (1024 * 1024 - len(MINIMAL_PDF)) + MINIMAL_PDF[-30:]
    assert len(payload) == 1024 * 1024
    assert upload(client, headers, "PAT-U", "edge.pdf", payload).status_code != 413
    assert upload(client, headers, "PAT-U", "edge.pdf", payload + b" ").status_code == 413


def test_ocr_failure_returns_a_generic_message_and_no_internal_details(client, monkeypatch):
    from app.api import patient_record as api

    def boom(_path):
        raise RuntimeError("Tesseract crashed reading C:\\Users\\secret\\uploads\\x.png")

    monkeypatch.setattr(api, "extract_text_from_document", boom)
    headers = create_patient(client, "PAT-U")
    response = upload(client, headers, "PAT-U", "scan.png", image_bytes("PNG"), "image/png")
    assert response.status_code == 200
    body = response.text
    assert response.json()["document"]["ocr_status"] == "failed"
    for leaked in ("Tesseract crashed", "secret", "C:\\", "uploads/", "stored_file", "Traceback"):
        assert leaked not in body
    record = client.get("/api/v1/patients/PAT-U", headers=headers).text
    for leaked in ("Tesseract crashed", "secret", "C:\\", "stored_file", "ocr_error"):
        assert leaked not in record


def test_ocr_runs_off_the_event_loop(client, monkeypatch):
    import threading
    from app.api import patient_record as api

    seen = {}

    def record_thread(_path):
        seen["thread"] = threading.current_thread()
        return "text"

    monkeypatch.setattr(api, "extract_text_from_document", record_thread)
    headers = create_patient(client, "PAT-U")
    assert upload(client, headers, "PAT-U", "scan.png", image_bytes("PNG")).status_code == 200
    assert seen["thread"] is not threading.main_thread()


def test_stored_paths_are_relative_and_use_forward_slashes(client):
    from app.database import get_db

    headers = create_patient(client, "PAT-U")
    upload(client, headers, "PAT-U", "scan.png", image_bytes("PNG"))
    with get_db() as connection:
        stored = connection.execute("SELECT stored_file FROM documents").fetchone()[0]
    assert stored.startswith("uploads/medical_documents/") and "\\" not in stored and ":" not in stored
