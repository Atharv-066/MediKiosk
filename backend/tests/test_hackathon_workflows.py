"""Original hackathon integration tests, updated for persistent sessions and validated uploads."""

from conftest import create_patient, login, image_bytes


def test_patient_record_requires_identity_and_patient_ownership(client):
    assert client.get("/api/v1/patients/PAT-A").status_code == 401
    patient_a = create_patient(client, "PAT-A")
    create_patient(client, "PAT-B")
    assert client.get("/api/v1/patients/PAT-A", headers=patient_a).status_code == 200
    assert client.get("/api/v1/patients/PAT-B", headers=patient_a).status_code == 403
    assert client.post(
        "/api/v1/patients/PAT-B/documents",
        headers=patient_a,
        files={"file": ("attempt.png", image_bytes("PNG"), "image/png")},
        data={"document_type": "Prescription"},
    ).status_code == 403


def test_patient_can_upload_review_and_confirm_ocr_text(client):
    patient_headers = create_patient(client, "PAT-OCR")
    upload = client.post(
        "/api/v1/patients/PAT-OCR/documents",
        headers=patient_headers,
        files={"file": ("prescription.png", image_bytes("PNG"), "image/png")},
        data={"document_type": "Prescription"},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["document"]["document_id"]
    record = client.get("/api/v1/patients/PAT-OCR", headers=patient_headers).json()
    document = next(item for item in record["documents"] if item["document_id"] == document_id)
    assert document["ocr_status"] == "completed"
    assert document["patient_confirmed"] is False
    assert "stored_file" not in document

    review = client.patch(
        f"/api/v1/patients/PAT-OCR/documents/{document_id}/patient-review",
        headers=patient_headers,
        json={"review_text": "Patient-reviewed prescription text", "confirmed": True},
    )
    assert review.status_code == 200, review.text
    updated = client.get("/api/v1/patients/PAT-OCR", headers=patient_headers).json()
    document = next(item for item in updated["documents"] if item["document_id"] == document_id)
    assert document["patient_confirmed"] is True
    assert document["patient_review_text"] == "Patient-reviewed prescription text"
    assert document["ocr_text"].startswith("Prescription")  # raw OCR kept separately


def test_history_completion_does_not_submit_to_opd_until_patient_chooses(client):
    patient_headers = create_patient(client, "PAT-OPD")
    session_response = client.post(
        "/api/v1/sessions", headers=patient_headers, json={"language": "English", "patient_id": "PAT-OPD"}
    )
    assert session_response.status_code == 200, session_response.text
    session_id = session_response.json()["session_id"]
    assert client.patch(
        f"/api/v1/sessions/{session_id}", headers=patient_headers, json={"chief_complaint": "Fever for two days"}
    ).status_code == 200
    complete = client.post(f"/api/v1/sessions/{session_id}/complete", headers=patient_headers)
    assert complete.status_code == 200, complete.text
    assert complete.json()["status"] == "history_completed"
    assert complete.json()["history_saved"] is True
    saved = client.get("/api/v1/patients/PAT-OPD/history-intakes", headers=patient_headers)
    assert saved.json()["history_intakes"][0]["status"] == "history_completed"

    doctor_headers = login(client, "doctor", "DOC-001")
    assert client.get("/api/v1/sessions/doctor/queue", headers=doctor_headers).json()["count"] == 0

    submitted = client.post(
        f"/api/v1/sessions/{session_id}/submit-opd", headers=patient_headers, json={"doctor_id": "DOC-001", "confirmed": True}
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["session"]["status"] == "waiting"
    duplicate = client.post(
        f"/api/v1/sessions/{session_id}/submit-opd", headers=patient_headers, json={"doctor_id": "DOC-001", "confirmed": True}
    )
    assert duplicate.status_code == 409
    intakes = client.get("/api/v1/patients/PAT-OPD/history-intakes", headers=patient_headers).json()["history_intakes"]
    assert intakes[0]["status"] == "submitted_to_opd"

    queue = client.get("/api/v1/sessions/doctor/queue", headers=doctor_headers).json()
    assert queue["count"] == 1
    case = queue["cases"][0]
    assert case["session_id"] == session_id
    assert "medical_history" not in case and "documents" not in case
    other_doctor = login(client, "doctor", "DOC-002")
    assert client.get("/api/v1/sessions/doctor/queue", headers=other_doctor).json()["count"] == 0


def test_doctor_history_requires_patient_approval_and_is_case_scoped(client, helpers):
    patient_headers = create_patient(client, "PAT-CONSENT")
    client.post("/api/v1/patients/PAT-CONSENT/medical-history", headers=patient_headers,
                json={"text": "Patient reports a prior allergy"})
    session_id = helpers.submitted_case(client, patient_headers, "PAT-CONSENT", complaint="Cough")

    doctor_headers = login(client, "doctor", "DOC-001")
    assert client.get("/api/v1/patients/PAT-CONSENT", headers=doctor_headers).status_code == 403
    request = client.post("/api/v1/access-requests", headers=doctor_headers, json={"visit_id": session_id, "reason": "Need relevant history for this consultation", "categories": ["medical_history"]})
    assert request.status_code == 200, request.text
    request_id = request.json()["request_id"]
    assert client.get(f"/api/v1/patients/PAT-CONSENT/history-summary?visit_id={session_id}",
                      headers=doctor_headers).status_code == 403

    pending = client.get("/api/v1/patients/PAT-CONSENT/access-requests", headers=patient_headers).json()["requests"]
    assert any(item["request_id"] == request_id and item["status"] == "pending" for item in pending)
    assert client.patch(f"/api/v1/patients/PAT-CONSENT/access-requests/{request_id}",
                        headers=patient_headers, json={"decision": "approved"}).status_code == 200
    allowed = client.get(f"/api/v1/patients/PAT-CONSENT/history-summary?visit_id={session_id}", headers=doctor_headers)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["medical_history"][0]["text"] == "Patient reports a prior allergy"

    from app.database import get_db
    with get_db() as connection:
        connection.execute("UPDATE history_access_requests SET expires_at = '2000-01-01T00:00:00+00:00' WHERE request_id = ?",
                           (request_id,))
    assert client.get(f"/api/v1/patients/PAT-CONSENT/history-summary?visit_id={session_id}",
                      headers=doctor_headers).status_code == 403

    second_id = helpers.submitted_case(client, patient_headers, "PAT-CONSENT", complaint="Headache")
    second = client.post("/api/v1/access-requests", headers=doctor_headers, json={"visit_id": second_id, "reason": "Need relevant history for this consultation", "categories": ["medical_history"]})
    assert client.patch(f"/api/v1/patients/PAT-CONSENT/access-requests/{second.json()['request_id']}",
                        headers=patient_headers, json={"decision": "declined"}).status_code == 200
    assert client.get(f"/api/v1/patients/PAT-CONSENT/history-summary?visit_id={second_id}",
                      headers=doctor_headers).status_code == 403
    other_doctor = login(client, "doctor", "DOC-002")
    assert client.get(f"/api/v1/patients/PAT-CONSENT/history-summary?visit_id={session_id}",
                      headers=other_doctor).status_code == 403
