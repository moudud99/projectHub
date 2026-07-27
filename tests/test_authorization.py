from fastapi.testclient import TestClient

from app.main import app


def _register_and_login(client: TestClient, username: str) -> dict[str, str]:
    email = f"{username}@example.com"
    assert client.post(
        "/auth/register", json={"username": username, "email": email, "password": "safe-password-123"}
    ).status_code == 201
    token = client.post("/auth/login", json={"email": email, "password": "safe-password-123"}).json()
    return {"Authorization": f"Bearer {token['access_token']}"}


def test_user_cannot_access_another_organization_data() -> None:
    with TestClient(app) as client:
        owner_headers = _register_and_login(client, "owner")
        outsider_headers = _register_and_login(client, "outsider")
        organization_id = client.post("/organizations", json={"name": "Private"}, headers=owner_headers).json()["id"]
        project_id = client.post(
            "/projects", json={"organization_id": organization_id, "title": "Secret project"}, headers=owner_headers
        ).json()["id"]
        task_id = client.post(
            "/tasks", json={"project_id": project_id, "title": "Secret task"}, headers=owner_headers
        ).json()["id"]

        organization_response = client.get("/organizations/" + organization_id, headers=outsider_headers)
        project_response = client.get("/projects/" + project_id, headers=outsider_headers)
        task_response = client.get("/tasks/" + task_id, headers=outsider_headers)
        search_response = client.get("/search/projects?q=Secret", headers=outsider_headers)

    assert organization_response.status_code == 403
    assert project_response.status_code == 403
    assert task_response.status_code == 403
    assert search_response.json() == []
