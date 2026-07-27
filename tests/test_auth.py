from fastapi.testclient import TestClient

from app.main import app


def test_register_login_refresh_and_get_current_user() -> None:
    registration = {"username": "sarah", "email": "sarah@example.com", "password": "safe-password-123"}

    with TestClient(app) as client:
        register_response = client.post("/auth/register", json=registration)
        login_response = client.post(
            "/auth/login", json={"email": registration["email"], "password": registration["password"]}
        )

        assert register_response.status_code == 201
        assert login_response.status_code == 200
        tokens = login_response.json()
        assert tokens["token_type"] == "bearer"

        me_response = client.get(
            "/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
        )
        refresh_response = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})

    assert me_response.status_code == 200
    assert me_response.json()["email"] == registration["email"]
    assert refresh_response.status_code == 200
    assert refresh_response.json()["access_token"]


def test_login_rejects_invalid_password() -> None:
    with TestClient(app) as client:
        response = client.post("/auth/login", json={"email": "missing@example.com", "password": "wrong"})

    assert response.status_code == 401


def test_access_token_rejects_refresh_token() -> None:
    user = {"username": "olivia", "email": "olivia@example.com", "password": "safe-password-123"}

    with TestClient(app) as client:
        assert client.post("/auth/register", json=user).status_code == 201
        tokens = client.post("/auth/login", json={"email": user["email"], "password": user["password"]}).json()
        response = client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})

    assert response.status_code == 401
