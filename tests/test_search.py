from fastapi.testclient import TestClient

from app.main import app


def test_searches_projects_and_tasks_by_title() -> None:
    user = {"username": "lee", "email": "lee@example.com", "password": "safe-password-123"}

    with TestClient(app) as client:
        assert client.post("/auth/register", json=user).status_code == 201
        token = client.post("/auth/login", json={"email": user["email"], "password": user["password"]}).json()
        headers = {"Authorization": f"Bearer {token['access_token']}"}
        organization_id = client.post("/organizations", json={"name": "Search Co"}, headers=headers).json()["id"]
        project_id = client.post(
            "/projects", json={"organization_id": organization_id, "title": "Marketing website"}, headers=headers
        ).json()["id"]
        client.post("/tasks", json={"project_id": project_id, "title": "Write marketing copy"}, headers=headers)
        client.post("/tasks", json={"project_id": project_id, "title": "Prepare release"}, headers=headers)

        projects = client.get("/search/projects?q=MARKETING", headers=headers)
        tasks = client.get("/search/tasks?q=copy", headers=headers)

    assert [project["title"] for project in projects.json()] == ["Marketing website"]
    assert [task["title"] for task in tasks.json()] == ["Write marketing copy"]
