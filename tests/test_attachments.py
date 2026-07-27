from fastapi.testclient import TestClient

from app.main import app


def test_upload_and_download_attachment() -> None:
    user = {"username": "noah", "email": "noah@example.com", "password": "safe-password-123"}

    with TestClient(app) as client:
        assert client.post("/auth/register", json=user).status_code == 201
        token = client.post("/auth/login", json={"email": user["email"], "password": user["password"]}).json()
        headers = {"Authorization": f"Bearer {token['access_token']}"}
        organization_id = client.post("/organizations", json={"name": "Files"}, headers=headers).json()["id"]
        project_id = client.post(
            "/projects", json={"organization_id": organization_id, "title": "Upload tests"}, headers=headers
        ).json()["id"]
        task_id = client.post("/tasks", json={"project_id": project_id, "title": "Attach spec"}, headers=headers).json()["id"]

        uploaded = client.post(
            "/tasks/" + task_id + "/attachments",
            headers=headers,
            files={"file": ("spec.txt", b"attachment contents", "text/plain")},
        )

        assert uploaded.status_code == 201
        assert uploaded.json()["filename"] == "spec.txt"
        downloaded = client.get("/attachments/" + uploaded.json()["id"], headers=headers)

    assert downloaded.status_code == 200
    assert downloaded.content == b"attachment contents"
