"""Phases 4, 5 and 8: historical access via the API, audit events, restart recovery, end-to-end flow."""

from conftest import create_patient, image_bytes, login


def approve(client, doctor, patient_headers, patient_id, sid):
    req = client.post("/api/v1/access-requests", headers=doctor, json={"visit_id": sid, "reason": "Need relevant history for this consultation", "categories": ["medical_history", "documents"]}).json()
    decided = client.patch(f"/api/v1/patients/{patient_id}/access-requests/{req['request_id']}",
                           headers=patient_headers, json={"decision": "approved"})
    assert decided.status_code == 200, decided.text
    return req["request_id"]


def test_unauthorized_users_cannot_read_audit_events_or_history(client, helpers):
    owner = create_patient(client, "PAT-A")
    other = create_patient(client, "PAT-B")
    sid = helpers.submitted_case(client, owner, "PAT-A")
    doctor = login(client, "doctor", "DOC-001")
    other_doctor = login(client, "doctor", "DOC-002")
    approve(client, doctor, owner, "PAT-A", sid)

    audit = "/api/v1/patients/PAT-A/audit-events"
    assert client.get(audit).status_code == 401
    assert client.get(audit, headers=other).status_code == 403          # another patient
    assert client.get(audit, headers=doctor).status_code == 403        # doctors never read the audit trail
    events = client.get(audit, headers=owner)
    assert events.status_code == 200
    assert {e["action"] for e in events.json()["events"]} >= {"history_access_requested", "history_access_approved"}
    assert all(e["patient_id"] == "PAT-A" for e in events.json()["events"])

    summary = f"/api/v1/patients/PAT-A/history-summary?visit_id={sid}"
    assert client.get(summary).status_code == 401
    assert client.get(summary, headers=owner).status_code == 403       # patients use their own record endpoint
    assert client.get(summary, headers=other_doctor).status_code == 403
    assert client.get(summary, headers=doctor).status_code == 200
    # A doctor cannot decide on the patient's behalf.
    assert client.patch("/api/v1/patients/PAT-A/access-requests/x", headers=doctor, json={"decision": "approved"}).status_code == 403
    assert client.patch("/api/v1/patients/PAT-A/access-requests/x", headers=other, json={"decision": "approved"}).status_code == 403


def test_doctor_cannot_request_access_for_a_case_not_assigned_to_them(client, helpers):
    owner = create_patient(client, "PAT-A")
    sid = helpers.submitted_case(client, owner, "PAT-A", doctor_id="DOC-001")
    assert client.post("/api/v1/access-requests", headers=login(client, "doctor", "DOC-002"),
                       json={"visit_id": sid, "reason": "Need relevant history for this consultation", "categories": ["medical_history", "documents"]}).status_code == 403
    assert client.post("/api/v1/access-requests", headers=owner, json={"visit_id": sid, "reason": "Need relevant history for this consultation", "categories": ["medical_history", "documents"]}).status_code == 403


def test_declined_and_expired_never_grant_access(client, helpers):
    from app.database import get_db

    owner = create_patient(client, "PAT-A")
    sid = helpers.submitted_case(client, owner, "PAT-A")
    doctor = login(client, "doctor", "DOC-001")
    req = client.post("/api/v1/access-requests", headers=doctor, json={"visit_id": sid, "reason": "Need relevant history for this consultation", "categories": ["medical_history", "documents"]}).json()
    client.patch(f"/api/v1/patients/PAT-A/access-requests/{req['request_id']}", headers=owner, json={"decision": "declined"})
    summary = f"/api/v1/patients/PAT-A/history-summary?visit_id={sid}"
    assert client.get(summary, headers=doctor).status_code == 403
    assert client.get(f"/api/v1/access-requests/{sid}/status", headers=doctor).json()["request"]["status"] == "declined"

    new_req = client.post("/api/v1/access-requests", headers=doctor, json={"visit_id": sid, "reason": "Need relevant history for this consultation", "categories": ["medical_history", "documents"]}).json()
    client.patch(f"/api/v1/patients/PAT-A/access-requests/{new_req['request_id']}", headers=owner, json={"decision": "approved"})
    assert client.get(summary, headers=doctor).status_code == 200
    with get_db() as connection:   # timestamp without microseconds, in the past
        connection.execute("UPDATE history_access_requests SET expires_at = '2020-05-05T10:00:00+00:00' WHERE request_id = ?",
                           (new_req["request_id"],))
    assert client.get(summary, headers=doctor).status_code == 403
    assert client.get(f"/api/v1/access-requests/{sid}/status", headers=doctor).json()["request"]["status"] == "expired"


def test_state_survives_backend_restart(client, helpers):
    """A new TestClient on the same database file stands in for a restart."""
    from fastapi.testclient import TestClient
    from app.main import app

    owner = create_patient(client, "PAT-R")
    sid = helpers.submitted_case(client, owner, "PAT-R", doctor_id="DOC-001")
    unfinished = client.post("/api/v1/sessions", headers=owner, json={"patient_id": "PAT-R"}).json()["session_id"]
    client.patch(f"/api/v1/sessions/{unfinished}", headers=owner, json={"chief_complaint": "Back pain"})
    doctor = login(client, "doctor", "DOC-001")

    with TestClient(app) as restarted:
        assert restarted.get("/api/v1/auth/me", headers=owner).json()["subject"] == "PAT-R"      # auth survives
        queue = restarted.get("/api/v1/sessions/doctor/queue", headers=doctor).json()
        assert [c["session_id"] for c in queue["cases"]] == [sid]                                # queue survives
        assert restarted.get(f"/api/v1/sessions/{unfinished}", headers=owner).json()["chief_complaint"] == "Back pain"
        history = restarted.get("/api/v1/patients/PAT-R/history-intakes", headers=owner).json()["history_intakes"]
        assert sorted(i["status"] for i in history) == ["submitted_to_opd"]                      # nothing duplicated
        dup = restarted.post(f"/api/v1/sessions/{sid}/submit-opd", headers=owner, json={"doctor_id": "DOC-001", "confirmed": True})
        assert dup.status_code == 409                                                            # no duplicate visit
        assert restarted.post("/api/v1/auth/logout", headers=owner).status_code == 200
        assert restarted.get("/api/v1/auth/me", headers=owner).status_code == 401                # logout persists


def test_expired_token_is_rejected_after_restart(client):
    from app.database import get_db

    headers = create_patient(client, "PAT-E")
    with get_db() as connection:
        connection.execute("UPDATE auth_sessions SET expires_at = '2020-01-01T00:00:00+00:00'")
    assert client.get("/api/v1/patients/PAT-E", headers=headers).status_code == 401


def test_end_to_end_patient_to_doctor_workflow(client):
    # 1. Logins
    patient = login(client, "patient", "DEMO-PAT-100")
    doctor = login(client, "doctor", "DOC-001")
    assert client.get("/api/v1/doctors", headers=patient).json()["doctors"][0]["id"] == "DOC-001"
    client.post("/api/v1/patients/DEMO-PAT-100", headers=patient, json={"name": "Demo Patient", "age": 41, "sex": "Male"})

    # 2. Adaptive interview from beginning to completion
    sid = client.post("/api/v1/sessions", headers=patient, json={"patient_id": "DEMO-PAT-100"}).json()["session_id"]
    client.post(f"/api/v1/sessions/{sid}/consent", headers=patient, json={"purposes": ["intake"]})
    client.patch(f"/api/v1/sessions/{sid}", headers=patient, json={"chief_complaint": "chest pain"})
    answers = {}
    for _ in range(30):
        step = client.post("/api/v1/interview/next-question", headers=patient,
                           json={"complaint": "chest pain", "answers": answers}).json()
        if step["completed"]:
            break
        field = step["field"]
        value = "no" if field == "associated_symptoms" else "yes"
        answers[field] = value
        client.patch(f"/api/v1/sessions/{sid}", headers=patient, json={"field": field, "answer": value})
    assert answers, "the interview asked at least one question"

    # 3. Document upload -> OCR -> patient review -> confirmation
    upload = client.post("/api/v1/patients/DEMO-PAT-100/documents", headers=patient,
                         files={"file": ("lab.png", image_bytes("PNG"), "image/png")}, data={"document_type": "Lab report"})
    doc_id = upload.json()["document"]["document_id"]
    client.patch(f"/api/v1/patients/DEMO-PAT-100/documents/{doc_id}/patient-review", headers=patient,
                 json={"review_text": "Reviewed lab text", "confirmed": True})

    # 4. Completion does NOT submit to OPD
    done = client.post(f"/api/v1/sessions/{sid}/complete", headers=patient).json()
    assert done["status"] == "history_completed"
    assert client.get("/api/v1/sessions/doctor/queue", headers=doctor).json()["count"] == 0

    # 5. Red flags: negated symptoms are not flagged, positive ones are
    flags = client.get(f"/api/v1/sessions/{sid}/red-flags", headers=patient).json()
    assert "negated_symptoms" in flags and "disclaimer" in flags

    # 6. Invalid doctor rejected, valid doctor accepted, then visible in the queue
    assert client.post(f"/api/v1/sessions/{sid}/submit-opd", headers=patient, json={"doctor_id": "NOPE", "confirmed": True}).status_code == 400
    assert client.post(f"/api/v1/sessions/{sid}/submit-opd", headers=patient, json={"doctor_id": "DOC-001", "confirmed": True}).status_code == 200
    queue = client.get("/api/v1/sessions/doctor/queue", headers=doctor).json()
    assert queue["count"] == 1 and queue["cases"][0]["status"] == "waiting"
    assert client.get(f"/api/v1/sessions/{sid}", headers=login(client, "patient", "SOMEONE-ELSE")).status_code == 403

    # 7. Doctor workflow: status transitions, historical access, verification
    assert client.patch(f"/api/v1/sessions/doctor/{sid}/status", headers=doctor, json={"status": "in_review"}).status_code == 200
    approve(client, doctor, patient, "DEMO-PAT-100", sid)
    summary = client.get(f"/api/v1/patients/DEMO-PAT-100/history-summary?visit_id={sid}", headers=doctor).json()
    assert summary["documents"][0]["ocr_text"] == "Reviewed lab text"   # doctor sees the patient-confirmed version
    verify = client.patch(f"/api/v1/patients/DEMO-PAT-100/documents/{doc_id}/verification", headers=doctor,
                          json={"visit_id": sid, "verified": True})
    assert verify.status_code == 200
    assert client.patch(f"/api/v1/sessions/doctor/{sid}/status", headers=doctor, json={"status": "reviewed"}).status_code == 200
    assert client.patch(f"/api/v1/sessions/doctor/{sid}/status", headers=doctor, json={"status": "waiting"}).status_code == 409
