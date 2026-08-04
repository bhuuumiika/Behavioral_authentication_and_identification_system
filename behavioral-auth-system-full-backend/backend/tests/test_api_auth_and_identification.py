from __future__ import annotations

import datetime as dt
import uuid


def _create_user(client, username="auth_api_user"):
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


def test_auth_tick_without_enrollment_has_no_signal(client):
    user = _create_user(client, "no_model_yet")
    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    session_id = f"tick-{uuid.uuid4()}"
    response = client.post(
        "/api/auth/tick",
        json={
            "user_id": user["id"],
            "session_id": session_id,
            "events": [_keystroke_event_dict(user["id"], session_id, now)],
            "window_end": now.isoformat(),
        },
    )
    assert response.status_code == 200
    assert response.json()["has_signal"] is False


def test_auth_tick_after_enrollment_produces_confidence(client):
    user = _create_user(client, "enrolled_auth_user")
    enroll_response = _enroll_keystroke(client, user["id"])
    assert enroll_response.json()["session_completed"] is True

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    session_id = f"auth-{uuid.uuid4()}"
    events = [
        _keystroke_event_dict(user["id"], session_id, now - dt.timedelta(seconds=(20 - i) * 0.2))
        for i in range(20)
    ]
    response = client.post(
        "/api/auth/tick",
        json={
            "user_id": user["id"],
            "session_id": session_id,
            "events": events,
            "window_end": now.isoformat(),
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["has_signal"] is True
    assert 0.0 <= body["fused_confidence"] <= 1.0
    assert body["risk_level"] in {"low", "medium", "high", "critical"}


def test_get_current_authentication_state_not_found(client):
    user = _create_user(client, "never_ticked")
    response = client.get(f"/api/auth/current/{user['id']}")
    assert response.status_code == 404


def test_get_current_authentication_state_after_tick(client):
    user = _create_user(client, "state_check_user")
    _enroll_keystroke(client, user["id"])

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    session_id = f"auth-{uuid.uuid4()}"
    events = [
        _keystroke_event_dict(user["id"], session_id, now - dt.timedelta(seconds=(20 - i) * 0.2))
        for i in range(20)
    ]
    client.post(
        "/api/auth/tick",
        json={
            "user_id": user["id"],
            "session_id": session_id,
            "events": events,
            "window_end": now.isoformat(),
        },
    )

    response = client.get(f"/api/auth/current/{user['id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["predicted_user_id"] == user["id"]


def test_identify_endpoint_with_no_enrolled_users(client):
    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    session_id = f"ident-{uuid.uuid4()}"
    response = client.post(
        "/api/identification/identify",
        json={
            "session_id": session_id,
            "events": [_keystroke_event_dict(0, session_id, now)],
            "window_end": now.isoformat(),
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["is_unknown"] is True
    assert body["most_likely_user_id"] is None


def test_identify_endpoint_finds_enrolled_user(client):
    user = _create_user(client, "identifiable_user")
    _enroll_keystroke(client, user["id"], spacing=0.15)

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    session_id = f"ident-{uuid.uuid4()}"
    events = [
        _keystroke_event_dict(0, session_id, now - dt.timedelta(seconds=(20 - i) * 0.15))
        for i in range(20)
    ]
    response = client.post(
        "/api/identification/identify",
        json={
            "session_id": session_id,
            "events": events,
            "window_end": now.isoformat(),
            "unknown_threshold": 0.0,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["most_likely_user_id"] == user["id"]
    assert len(body["ranked_candidates"]) == 1
