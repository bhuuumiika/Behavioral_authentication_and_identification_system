from __future__ import annotations


def test_health_check(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_user(client):
    response = client.post("/api/users", json={"username": "alice", "full_name": "Alice A."})
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "alice"
    assert body["status"] == "pending_enrollment"


def test_create_duplicate_username_returns_409(client):
    client.post("/api/users", json={"username": "bob"})
    response = client.post("/api/users", json={"username": "bob"})
    assert response.status_code == 409


def test_list_users(client):
    client.post("/api/users", json={"username": "carol"})
    client.post("/api/users", json={"username": "dave"})
    response = client.get("/api/users")
    assert response.status_code == 200
    usernames = {u["username"] for u in response.json()}
    assert {"carol", "dave"}.issubset(usernames)


def test_get_user_not_found(client):
    response = client.get("/api/users/9999")
    assert response.status_code == 404


def test_get_user_by_id(client):
    created = client.post("/api/users", json={"username": "erin"}).json()
    response = client.get(f"/api/users/{created['id']}")
    assert response.status_code == 200
    assert response.json()["username"] == "erin"
