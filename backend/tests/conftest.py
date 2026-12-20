"""pytest fixtures for the API tests (require fastapi + httpx from requirements-dev.txt)."""

import io
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

MINIMAL_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Count 0/Kids[]>>endobj\n"
    b"xref\n0 3\n0000000000 65535 f \ntrailer<</Size 3/Root 1 0 R>>\nstartxref\n9\n%%EOF\n"
)


def image_bytes(fmt: str) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "white").save(buffer, fmt)
    return buffer.getvalue()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from app import database
    from app.api import patient_record as patient_record_api

    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "medikiosk-test.db")
    monkeypatch.setattr(patient_record_api, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir()
    monkeypatch.setattr(
        patient_record_api,
        "extract_text_from_document",
        lambda _path: "Prescription\nMedicine: Test medicine\nDate: 2026-10-28",
    )
    database.initialize_database()

    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as test_client:  # lifespan initialises the (temporary) database
        yield test_client


def login(client, role, identifier):
    response = client.post("/api/v1/auth/demo-login", json={"role": role, "identifier": identifier})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_patient(client, patient_id):
    headers = login(client, "patient", patient_id)
    response = client.post(
        f"/api/v1/patients/{patient_id}",
        headers=headers,
        json={"name": f"Test {patient_id}", "age": 30, "sex": "Prefer not to say"},
    )
    assert response.status_code == 200, response.text
    return headers


def completed_session(client, headers, patient_id, complaint="Cough"):
    session = client.post("/api/v1/sessions", headers=headers, json={"language": "English", "patient_id": patient_id})
    assert session.status_code == 200, session.text
    session_id = session.json()["session_id"]
    assert client.post(f"/api/v1/sessions/{session_id}/consent", headers=headers, json={"purposes": ["x"]}).status_code == 200
    assert client.patch(f"/api/v1/sessions/{session_id}", headers=headers, json={"chief_complaint": complaint}).status_code == 200
    done = client.post(f"/api/v1/sessions/{session_id}/complete", headers=headers)
    assert done.status_code == 200, done.text
    return session_id


def submitted_case(client, patient_headers, patient_id, doctor_id="DOC-001", complaint="Cough"):
    session_id = completed_session(client, patient_headers, patient_id, complaint)
    response = client.post(f"/api/v1/sessions/{session_id}/submit-opd", headers=patient_headers, json={"doctor_id": doctor_id, "confirmed": True})
    assert response.status_code == 200, response.text
    return session_id


@pytest.fixture()
def helpers():
    class H:
        login = staticmethod(login)
        create_patient = staticmethod(create_patient)
        completed_session = staticmethod(completed_session)
        submitted_case = staticmethod(submitted_case)
        image_bytes = staticmethod(image_bytes)
        pdf = MINIMAL_PDF

    return H
