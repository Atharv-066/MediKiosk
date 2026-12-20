"""One regression test per Phase 1 defect (items 1-7), through the HTTP API."""

from conftest import create_patient, login, image_bytes

CLINICAL_BODY = {
    "patient": {"name": "Asha Demo", "age": 34},
    "chief_complaint": {"complaint": "Fever", "severity": 3},
}


def test_1_status_transitions_follow_the_lifecycle(client, helpers):
    headers = create_patient(client, "PAT-1")
    created = client.post("/api/v1/sessions", headers=headers, json={"patient_id": "PAT-1"}).json()
    sid = created["session_id"]
    assert created["status"] == "created"
    assert client.post(f"/api/v1/sessions/{sid}/consent", headers=headers, json={"purposes": ["x"]}).json()["status"] == "consented"
    assert client.patch(f"/api/v1/sessions/{sid}", headers=headers, json={"chief_complaint": "Cough"}).json()["status"] == "interview_started"
    assert client.patch(f"/api/v1/sessions/{sid}", headers=headers, json={"field": "onset", "answer": "2d"}).json()["status"] == "interview_in_progress"
    assert client.post(f"/api/v1/sessions/{sid}/complete", headers=headers).json()["status"] == "history_completed"


def test_2_completed_and_submitted_cases_cannot_be_reverted(client, helpers):
    headers = create_patient(client, "PAT-2")
    sid = helpers.completed_session(client, headers, "PAT-2")
    assert client.patch(f"/api/v1/sessions/{sid}", headers=headers, json={"field": "onset", "answer": "x"}).status_code == 409
    assert client.post(f"/api/v1/sessions/{sid}/consent", headers=headers, json={"purposes": ["late"]}).json()["status"] == "history_completed"
    client.post(f"/api/v1/sessions/{sid}/submit-opd", headers=headers, json={"doctor_id": "DOC-001", "confirmed": True})
    assert client.post(f"/api/v1/sessions/{sid}/complete", headers=headers).status_code == 409
    assert client.patch(f"/api/v1/sessions/{sid}", headers=headers, json={"field": "onset", "answer": "x"}).status_code == 409
    assert client.post(f"/api/v1/sessions/{sid}/consent", headers=headers, json={"purposes": ["again"]}).json()["status"] == "waiting"
    assert client.get(f"/api/v1/sessions/{sid}", headers=headers).json()["status"] == "waiting"


def test_3_submitted_case_stays_in_the_right_doctors_queue(client, helpers):
    headers = create_patient(client, "PAT-3")
    sid = helpers.submitted_case(client, headers, "PAT-3", doctor_id="DOC-002")
    doc1, doc2 = login(client, "doctor", "DOC-001"), login(client, "doctor", "DOC-002")
    assert client.get("/api/v1/sessions/doctor/queue", headers=doc1).json()["count"] == 0
    for _ in range(2):  # repeated reads never lose or duplicate the case
        queue = client.get("/api/v1/sessions/doctor/queue", headers=doc2).json()
        assert [c["session_id"] for c in queue["cases"]] == [sid]
        assert queue["cases"][0]["status"] == "waiting"


def test_4_invalid_doctor_ids_are_rejected(client, helpers):
    headers = create_patient(client, "PAT-4")
    sid = helpers.completed_session(client, headers, "PAT-4")
    for bad in ("DOC-999", "", "   ", "' OR 1=1 --"):
        response = client.post(f"/api/v1/sessions/{sid}/submit-opd", headers=headers, json={"doctor_id": bad, "confirmed": True})
        assert response.status_code == 400, (bad, response.text)
    assert client.get(f"/api/v1/sessions/{sid}", headers=headers).json()["status"] == "history_completed"
    assert client.post("/api/v1/auth/demo-login", json={"role": "doctor", "identifier": "DOC-999"}).status_code == 400
    assert client.post(f"/api/v1/sessions/{sid}/submit-opd", headers=headers, json={"doctor_id": "doc-001", "confirmed": True}).status_code == 200


def test_5_formerly_open_endpoints_require_authentication(client, helpers):
    bodies = {
        "/api/v1/translation/translate": {"text": "hello", "target_language": "Hindi"},
        "/api/v1/interview/next-question": {"complaint": "fever", "answers": {}},
        "/api/v1/clinical/validate": CLINICAL_BODY,
    }
    patient = create_patient(client, "PAT-5")
    doctor = login(client, "doctor", "DOC-001")
    for url, body in bodies.items():
        assert client.post(url, json=body).status_code == 401, url                                   # missing
        assert client.post(url, json=body, headers={"Authorization": "Bearer nope"}).status_code == 401  # invalid
        assert client.post(url, json=body, headers={"Authorization": "Basic abc"}).status_code == 401    # malformed
        assert client.post(url, json=body, headers=patient).status_code == 200, url                  # valid (patient)
        assert client.post(url, json=body, headers=doctor).status_code == 200, url                   # valid (doctor)
    client.post("/api/v1/auth/logout", headers=patient)
    assert client.post("/api/v1/clinical/validate", json=CLINICAL_BODY, headers=patient).status_code == 401  # revoked


def test_6_doctor_verification_needs_ocr_and_patient_confirmation(client, helpers):
    headers = create_patient(client, "PAT-6")
    sid = helpers.submitted_case(client, headers, "PAT-6")
    upload = client.post("/api/v1/patients/PAT-6/documents", headers=headers,
                         files={"file": ("r.png", image_bytes("PNG"), "image/png")}, data={"document_type": "Report"})
    doc_id = upload.json()["document"]["document_id"]
    doctor = login(client, "doctor", "DOC-001")
    req = client.post("/api/v1/access-requests", headers=doctor, json={"visit_id": sid, "reason": "Need relevant history for this consultation", "categories": ["medical_history"]}).json()
    client.patch(f"/api/v1/patients/PAT-6/access-requests/{req['request_id']}", headers=headers, json={"decision": "approved"})
    url = f"/api/v1/patients/PAT-6/documents/{doc_id}/verification"

    unconfirmed = client.patch(url, headers=doctor, json={"visit_id": sid, "verified": True})
    assert unconfirmed.status_code == 409
    client.patch(f"/api/v1/patients/PAT-6/documents/{doc_id}/patient-review", headers=headers,
                 json={"review_text": "Confirmed text", "confirmed": True})
    assert client.patch(url, headers=doctor, json={"visit_id": sid, "verified": True}).status_code == 200
    # Editing the confirmed text invalidates the verification.
    client.patch(f"/api/v1/patients/PAT-6/documents/{doc_id}/patient-review", headers=headers,
                 json={"review_text": "Changed text", "confirmed": True})
    record = client.get("/api/v1/patients/PAT-6", headers=headers).json()
    assert next(d for d in record["documents"] if d["document_id"] == doc_id)["verified"] is False


def test_6b_verification_blocked_when_ocr_failed(client, helpers, monkeypatch):
    from app.api import patient_record as api

    def boom(_path):
        raise RuntimeError("tesseract exploded at C:\\secret\\path")

    monkeypatch.setattr(api, "extract_text_from_document", boom)
    headers = create_patient(client, "PAT-6B")
    sid = helpers.submitted_case(client, headers, "PAT-6B")
    upload = client.post("/api/v1/patients/PAT-6B/documents", headers=headers,
                         files={"file": ("r.png", image_bytes("PNG"), "image/png")})
    doc_id = upload.json()["document"]["document_id"]
    client.patch(f"/api/v1/patients/PAT-6B/documents/{doc_id}/patient-review", headers=headers,
                 json={"review_text": "typed", "confirmed": True})
    doctor = login(client, "doctor", "DOC-001")
    req = client.post("/api/v1/access-requests", headers=doctor, json={"visit_id": sid, "reason": "Need relevant history for this consultation", "categories": ["medical_history"]}).json()
    client.patch(f"/api/v1/patients/PAT-6B/access-requests/{req['request_id']}", headers=headers, json={"decision": "approved"})
    response = client.patch(f"/api/v1/patients/PAT-6B/documents/{doc_id}/verification", headers=doctor,
                            json={"visit_id": sid, "verified": True})
    assert response.status_code == 409


def test_7_clinical_validation_performs_real_checks(client):
    headers = create_patient(client, "PAT-7")
    good = client.post("/api/v1/clinical/validate", json=CLINICAL_BODY, headers=headers).json()
    assert good["valid"] is True and good["errors"] == []
    assert "red_flag_flag_consistent_with_content" in good["checks_performed"]
    assert "data" not in good  # the submitted history is no longer echoed back

    bad_body = {
        "patient": {"name": "   ", "age": 30},
        "chief_complaint": {"complaint": "  "},
        "review_of_systems": {"positive_symptoms": ["cough"], "negative_symptoms": ["Cough"]},
        "medical_history": {"allergies": [""]},
        "recorded_date": "2999-01-01",
    }
    bad = client.post("/api/v1/clinical/validate", json=bad_body, headers=headers).json()
    assert bad["valid"] is False
    fields = {e["field"] for e in bad["errors"]}
    assert {"patient.name", "chief_complaint.complaint", "review_of_systems", "medical_history.allergies", "recorded_date"} <= fields

    mismatch = client.post("/api/v1/clinical/validate", headers=headers, json={
        "patient": {"name": "A", "age": 40},
        "chief_complaint": {"complaint": "chest pain and sweating"},
        "red_flags": {"detected": False},
    }).json()
    assert any(w["field"] == "red_flags.detected" for w in mismatch["warnings"])
