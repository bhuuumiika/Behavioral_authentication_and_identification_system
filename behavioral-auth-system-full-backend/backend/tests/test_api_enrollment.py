from __future__ import annotations

import datetime as dt
import uuid


def _create_user(client, username="frank"):
    return client.post("/api/users", json={"username": username}).json()


def _keystroke_event(user_id: int, session_id: str, t: dt.datetime, is_error: bool = False) -> dict:
    return {
        "user_id": user_id,
        "session_id": session_id,
        "timestamp": t.isoformat(),
        "modality": "keystroke",
        "event_type": "key_down",
        "key_category": "letter",
        "is_error_correction": is_error,
    }


def test_start_enrollment_session(client):
    user = _create_user(client)
    response = client.post(
        "/api/enrollment/start", json={"user_id": user["id"], "modality": "keystroke"}
    )
    assert response.status_code == 201
    body = response.json()
    assert body["modality"] == "keystroke"
    assert body["status"] == "in_progress"


def test_start_enrollment_is_idempotent(client):
    user = _create_user(client)
    first = client.post(
        "/api/enrollment/start", json={"user_id": user["id"], "modality": "mouse"}
    ).json()
    second = client.post(
        "/api/enrollment/start", json={"user_id": user["id"], "modality": "mouse"}
    ).json()
    assert first["enrollment_session_id"] == second["enrollment_session_id"]


def test_ingest_events_without_starting_returns_404(client):
    user = _create_user(client)
    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    session_id = f"es-{uuid.uuid4()}"
    response = client.post(
        "/api/enrollment/events",
        json={
            "user_id": user["id"],
            "session_id": session_id,
            "modality": "keystroke",
            "events": [_keystroke_event(user["id"], session_id, now)],
        },
    )
    assert response.status_code == 404


def test_ingest_events_completes_session_and_trains_model(client):
    user = _create_user(client, "grace")
    client.post(
        "/api/enrollment/start",
        json={"user_id": user["id"], "modality": "keystroke", "target_sample_count": 1},
    )

    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    session_id = f"es-{uuid.uuid4()}"
    events = [
        _keystroke_event(user["id"], session_id, now - dt.timedelta(seconds=(20 - i) * 0.2))
        for i in range(20)
    ]

    response = client.post(
        "/api/enrollment/events",
        json={
            "user_id": user["id"],
            "session_id": session_id,
            "modality": "keystroke",
            "events": events,
            "window_end": now.isoformat(),
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["session_completed"] is True
    assert body["training_metrics"] is not None


def test_enrollment_status_reflects_progress(client):
    user = _create_user(client, "henry")
    client.post(
        "/api/enrollment/start",
        json={"user_id": user["id"], "modality": "keystroke", "target_sample_count": 1000},
    )

    response = client.get(f"/api/enrollment/status/{user['id']}")
    assert response.status_code == 200
    body = response.json()
    assert "keystroke" in body["modalities"]
    assert body["modalities"]["keystroke"]["in_progress"] is True
    assert body["modalities"]["keystroke"]["target_sample_count"] == 1000


def test_abandon_enrollment_session(client):
    user = _create_user(client, "irene")
    start_response = client.post(
        "/api/enrollment/start", json={"user_id": user["id"], "modality": "gui_interaction"}
    ).json()

    response = client.post(f"/api/enrollment/abandon/{start_response['enrollment_session_id']}")
    assert response.status_code == 204

    status_response = client.get(f"/api/enrollment/status/{user['id']}").json()
    assert status_response["modalities"]["gui_interaction"]["in_progress"] is False


def test_missing_api_key_rejected(tmp_path, monkeypatch):
    """Verify the API key dependency actually enforces auth when not overridden."""
    from fastapi.testclient import TestClient

    from app.api.main import create_app
    from app.core.config import get_settings

    monkeypatch.setenv("BBA_DATABASE_DIR", str(tmp_path / "db2"))
    monkeypatch.setenv("BBA_MODEL_STORAGE_DIR", str(tmp_path / "models2"))
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as unauth_client:
        response = unauth_client.get("/api/users")

    get_settings.cache_clear()
    assert response.status_code == 401
