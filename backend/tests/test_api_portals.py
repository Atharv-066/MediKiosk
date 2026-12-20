"""HTTP-level tests for the four portals (FastAPI TestClient; needs the real dependencies).

These mirror the service/handler tests in test_portals_opd_access_admin.py but go through
routing, request validation and dependency injection. Run with: pytest tests/test_api_portals.py
"""

from conftest import completed_session, create_patient, login


def admin_login(client, pin="admin-demo", identifier="ADM-001"):
    return client.post("/api/v1/auth/demo-login", json={"role": "admin", "identifier": identifier, "pin": pin})


def test_admin_login_requires_pin_and_registration(client):
    assert admin_login(client, pin="nope").status_code == 401
    assert admin_login(client, identifier="ADM-404").status_code == 400
    assert admin_login(client).status_code == 200


def test_admin_routes_reject_patient_and_doctor_tokens(client):
    patient = login(client, "patient", "P-1")
    doctor = login(client, "doctor", "DOC-001")
    for headers in (patient, doctor, {}):
        for path in ("/api/v1/admin/dashboard", "/api/v1/admin/accounts/patients", "/api/v1/admin/audit-events"):
            assert client.get(path, headers=headers).status_code in (401, 403)


def test_admin_dashboard_has_stats_but_no_clinical_text(client):
    patient = create_patient(client, "P-1")
    completed_session(client, patient, "P-1", complaint="UNIQUE-COMPLAINT-TEXT")
    token = admin_login(client).json()["access_token"]
    body = client.get("/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {token}"})
    assert body.status_code == 200
    assert body.json()["stats"]["history_intakes"]["completed_total"] == 1
    assert "UNIQUE-COMPLAINT-TEXT" not in body.text


def test_opd_submission_requires_confirmation_and_is_isolated(client):
    patient = create_patient(client, "P-1")
    sid = completed_session(client, patient, "P-1", complaint="Cough")
    assert client.post(f"/api/v1/opd/{sid}/submit", headers=patient, json={"doctor_id": "DOC-001"}).status_code == 400
    ok = client.post(f"/api/v1/opd/{sid}/submit", headers=patient, json={"doctor_id": "DOC-001", "confirmed": True})
    assert ok.status_code == 200
    doc1 = login(client, "doctor", "DOC-001")
    doc2 = login(client, "doctor", "DOC-002")
    assert len(client.get("/api/v1/opd/doctor/cases", headers=doc1).json()["cases"]) == 1
    assert client.get("/api/v1/opd/doctor/cases", headers=doc2).json()["cases"] == []
    assert client.get(f"/api/v1/opd/doctor/cases/{sid}", headers=doc2).status_code == 403
    assert client.get(f"/api/v1/patients/P-1/history-summary?visit_id={sid}", headers=doc1).status_code == 403


def test_access_request_flow_over_http(client):
    patient = create_patient(client, "P-1")
    client.post("/api/v1/patients/P-1/allergies", headers=patient, json={"text": "Penicillin"})
    sid = completed_session(client, patient, "P-1")
    client.post(f"/api/v1/opd/{sid}/submit", headers=patient, json={"doctor_id": "DOC-001", "confirmed": True})
    doc = login(client, "doctor", "DOC-001")
    assert client.post("/api/v1/access-requests", headers=doc, json={"visit_id": sid, "reason": "x", "categories": ["nope"]}).status_code in (400, 422)
    req = client.post("/api/v1/access-requests", headers=doc, json={"visit_id": sid, "reason": "Check allergies", "categories": ["allergies"]}).json()
    assert client.patch(f"/api/v1/patients/P-1/access-requests/{req['request_id']}", headers=patient, json={"decision": "approved"}).status_code == 200
    summary = client.get(f"/api/v1/patients/P-1/history-summary?visit_id={sid}", headers=doc)
    assert summary.status_code == 200 and "medications" not in summary.json()
    assert client.post(f"/api/v1/patients/P-1/access-requests/{req['request_id']}/withdraw", headers=patient).status_code == 200
    assert client.get(f"/api/v1/patients/P-1/history-summary?visit_id={sid}", headers=doc).status_code == 403


def test_profile_endpoints_enforce_ownership_and_keep_states_distinct(client):
    owner = create_patient(client, "P-1")
    other = create_patient(client, "P-2")
    body = {"entries": [{"condition": "diabetes", "status": "yes", "relatives": [{"relative": "mother"}]},
                        {"condition": "hypertension", "status": "no"}, {"condition": "heart_disease", "status": "unknown"}]}
    assert client.put("/api/v1/patients/P-1/profile/family-history", headers=other, json=body).status_code == 403
    assert client.put("/api/v1/patients/P-1/profile/family-history", headers=owner, json=body).status_code == 200
    profile = client.get("/api/v1/patients/P-1/profile", headers=owner).json()
    states = {c["condition"]: c["status"] for c in profile["family_history"]["conditions"]}
    assert states == {"diabetes": "yes", "hypertension": "no", "heart_disease": "unknown", "cancer": "not_provided"}
    assert client.get("/api/v1/patients/P-1/profile", headers=other).status_code == 403
    bad = {"entries": [{"condition": "diabetes", "status": "maybe"}]}
    assert client.put("/api/v1/patients/P-1/profile/family-history", headers=owner, json=bad).status_code in (400, 422)
    assert client.put("/api/v1/patients/P-1/profile/personal-history", headers=owner, json={"diet": {"value": "mixed"}}).status_code == 200
    assert client.put("/api/v1/patients/P-1/profile/personal-history", headers=owner, json={"sleep": {"value": "normal"}}).status_code == 200
    fields = client.get("/api/v1/patients/P-1/profile", headers=owner).json()["personal_history"]["fields"]
    assert (fields["diet"]["value"], fields["sleep"]["value"], fields["tobacco"]["value"]) == ("mixed", "normal", "not_provided")
