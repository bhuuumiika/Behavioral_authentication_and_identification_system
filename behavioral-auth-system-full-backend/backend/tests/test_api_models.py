from __future__ import annotations

import datetime as dt
import uuid


def _create_user(client, username="model_api_user"):
    return client.post("/api/users", json={"username": username}).json()


def _keystroke_event_dict(user_id: int, session_id: str, t: dt.datetime) -> dict:
    return {
        "user_id": user_id,
        "session_id": session_id,
        "timestamp": t.isoformat(),
        "modality": "keystroke",
        "event_type": "key_down",
        "key_category": "letter",
        "is_error_correction": False,
    }


def _enroll_keystroke(client, user_id: int, spacing: float = 0.2, n: int = 20):
    client.post(
        "/api/enrollment/start",
        json={"user_id": user_id, "modality": "keystroke", "target_sample_count": 1},
    )
    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    session_id = f"enroll-{uuid.uuid4()}"
    events = [
        _keystroke_event_dict(user_id, session_id, now - dt.timedelta(seconds=(n - i) * spacing))
        for i in range(n)
    ]
    return client.post(
        "/api/enrollment/events",
        json={
            "user_id": user_id,
            "session_id": session_id,
            "modality": "keystroke",
            "events": events,
            "window_end": now.isoformat(),
        },
    )


def test_list_model_versions_empty_before_enrollment(client):
    user = _create_user(client, "no_versions_yet")
    response = client.get(f"/api/models/{user['id']}/keystroke/versions")
    assert response.status_code == 200
    assert response.json() == []


def test_list_model_versions_after_enrollment(client):
    user = _create_user(client, "has_version")
    _enroll_keystroke(client, user["id"])

    response = client.get(f"/api/models/{user['id']}/keystroke/versions")
    assert response.status_code == 200
    versions = response.json()
    assert len(versions) == 1
    assert versions[0]["version"] == 1
    assert versions[0]["active"] is True


def test_retrain_with_no_data_returns_400(client):
    user = _create_user(client, "cannot_retrain")
    response = client.post(f"/api/models/{user['id']}/keystroke/retrain", json={})
    assert response.status_code == 400


def test_retrain_creates_new_version(client):
    user = _create_user(client, "retrainable")
    _enroll_keystroke(client, user["id"])

    response = client.post(f"/api/models/{user['id']}/keystroke/retrain", json={})
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 2
    assert body["active"] is True

    versions = client.get(f"/api/models/{user['id']}/keystroke/versions").json()
    assert len(versions) == 2


def test_retrain_including_live_data(client):
    user = _create_user(client, "retrain_with_live")
    _enroll_keystroke(client, user["id"])

    # Generate some live-tagged feature vectors via an auth tick.
    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    session_id = f"auth-{uuid.uuid4()}"
    events = [
        _keystroke_event_dict(user["id"], session_id, now - dt.timedelta(seconds=(20 - i) * 0.2))
        for i in range(20)
    ]
    client.post(
        "/api/auth/tick",
        json={"user_id": user["id"], "session_id": session_id, "events": events, "window_end": now.isoformat()},
    )

    response = client.post(
        f"/api/models/{user['id']}/keystroke/retrain", json={"include_live_data": True}
    )
    assert response.status_code == 200
    # Training sample count should reflect enrollment + live vectors combined.
    assert response.json()["training_sample_count"] >= 2


def test_rollback_with_only_one_version_reports_not_rolled_back(client):
    user = _create_user(client, "single_version")
    _enroll_keystroke(client, user["id"])

    response = client.post(f"/api/models/{user['id']}/keystroke/rollback")
    assert response.status_code == 200
    body = response.json()
    assert body["rolled_back"] is False
    assert body["active_version"] == 1


def test_rollback_after_retrain_reactivates_previous_version(client):
    user = _create_user(client, "rollback_subject")
    _enroll_keystroke(client, user["id"])
    client.post(f"/api/models/{user['id']}/keystroke/retrain", json={})

    response = client.post(f"/api/models/{user['id']}/keystroke/rollback")
    assert response.status_code == 200
    body = response.json()
    assert body["rolled_back"] is True
    assert body["active_version"] == 1


def test_activate_specific_version(client):
    user = _create_user(client, "activate_subject")
    _enroll_keystroke(client, user["id"])
    client.post(f"/api/models/{user['id']}/keystroke/retrain", json={})  # now v1 and v2 exist, v2 active

    response = client.post(f"/api/models/{user['id']}/keystroke/activate", json={"version": 1})
    assert response.status_code == 200
    body = response.json()
    assert body["activated"] is True
    assert body["active_version"] == 1


def test_activate_nonexistent_version_returns_activated_false(client):
    user = _create_user(client, "bad_activate_subject")
    _enroll_keystroke(client, user["id"])

    response = client.post(f"/api/models/{user['id']}/keystroke/activate", json={"version": 999})
    assert response.status_code == 200
    body = response.json()
    assert body["activated"] is False
    assert body["active_version"] == 1  # unchanged
