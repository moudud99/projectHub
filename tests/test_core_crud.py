from fastapi.testclient import TestClient

from app.main import app


def test_organization_project_task_and_comment_crud() -> None:
    user = {"username": "maya", "email": "maya@example.com", "password": "safe-password-123"}

    with TestClient(app) as client:
        assert client.post("/auth/register", json=user).status_code == 201
        tokens = client.post("/auth/login", json={"email": user["email"], "password": user["password"]}).json()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}

        organization = client.post(
            "/organizations", json={"name": "Acme", "description": "A test organization"}, headers=headers
        )
        assert organization.status_code == 201
        organization_id = organization.json()["id"]

        project = client.post(
            "/projects",
            json={"organization_id": organization_id, "title": "Website", "description": "New site"},
            headers=headers,
        )
        assert project.status_code == 201
        project_id = project.json()["id"]

        task = client.post(
            "/tasks",
            json={"project_id": project_id, "title": "Create home page", "priority": "high"},
            headers=headers,
        )
        assert task.status_code == 201
        task_id = task.json()["id"]

        updated_task = client.patch("/tasks/" + task_id, json={"status": "in_progress"}, headers=headers)
        comment = client.post(
            "/tasks/" + task_id + "/comments", json={"content": "Started work."}, headers=headers
        )

        assert updated_task.status_code == 200
        assert updated_task.json()["status"] == "in_progress"
        assert comment.status_code == 201
        assert client.get("/organizations", headers=headers).json()[0]["id"] == organization_id
        assert client.get("/projects", headers=headers).json()[0]["id"] == project_id
        assert client.get("/tasks", headers=headers).json()[0]["id"] == task_id
        assert client.get("/tasks/" + task_id + "/comments", headers=headers).json()[0]["content"] == "Started work."

        assert client.delete("/tasks/" + task_id, headers=headers).status_code == 204
        assert client.delete("/projects/" + project_id, headers=headers).status_code == 204
        assert client.delete("/organizations/" + organization_id, headers=headers).status_code == 204
