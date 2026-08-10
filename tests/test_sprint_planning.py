import json
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models.sprint import Sprint, SprintPlan, SprintPlanTask
from app.services.ollama import OllamaUnavailableError


def _today() -> date:
    return datetime.now(UTC).date()


def _register_and_login(client: TestClient, username: str) -> tuple[dict[str, str], str]:
    email = f"{username}@example.com"
    assert client.post(
        "/auth/register",
        json={"username": username, "email": email, "password": "safe-password-123"},
    ).status_code == 201
    token = client.post("/auth/login", json={"email": email, "password": "safe-password-123"}).json()
    headers = {"Authorization": f"Bearer {token['access_token']}"}
    return headers, client.get("/auth/me", headers=headers).json()["id"]


def _create_project(client: TestClient, headers: dict[str, str], name: str) -> str:
    organization_id = client.post("/organizations", json={"name": name}, headers=headers).json()["id"]
    return client.post(
        "/projects", json={"organization_id": organization_id, "title": f"{name} project"}, headers=headers
    ).json()["id"]


def _create_task(client: TestClient, headers: dict[str, str], project_id: str, title: str) -> str:
    return client.post("/tasks", json={"project_id": project_id, "title": title}, headers=headers).json()["id"]


def _save_plan(
    project_id: str,
    user_id: str,
    recommended_task_ids: list[str],
    deferred_task_ids: list[str] | None = None,
    *,
    status: str = "draft",
) -> str:
    plan = SprintPlan(
        project_id=UUID(project_id),
        created_by=UUID(user_id),
        goal="Complete the important work",
        summary="Focus on the most valuable unfinished tasks.",
        risks=["A dependency may take longer than expected."],
        status=status,
        max_tasks_per_assignee=5,
    )
    plan.tasks = [
        SprintPlanTask(
            task_id=UUID(task_id), disposition="recommended", position=position, reason="High priority"
        )
        for position, task_id in enumerate(recommended_task_ids)
    ]
    plan.tasks.extend(
        SprintPlanTask(
            task_id=UUID(task_id), disposition="deferred", position=position, reason="Can wait"
        )
        for position, task_id in enumerate(deferred_task_ids or [])
    )
    with SessionLocal() as db:
        db.add(plan)
        db.commit()
        return str(plan.id)


def test_member_can_list_edit_and_reject_a_draft_sprint_plan() -> None:
    with TestClient(app) as client:
        headers, user_id = _register_and_login(client, "sprintplaneditor")
        project_id = _create_project(client, headers, "Sprint Planning Edit")
        recommended_task_id = _create_task(client, headers, project_id, "Draft API")
        deferred_task_id = _create_task(client, headers, project_id, "Write documentation")
        plan_id = _save_plan(project_id, user_id, [recommended_task_id], [deferred_task_id])

        listed = client.get(f"/projects/{project_id}/sprint-plans", headers=headers)
        updated = client.patch(
            f"/sprint-plans/{plan_id}",
            json={
                "goal": "Deliver the API lifecycle",
                "recommended_tasks": [
                    {"task_id": deferred_task_id, "reason": "Unblocks the next milestone"}
                ],
                "deferred_tasks": [],
            },
            headers=headers,
        )
        rejected = client.post(f"/sprint-plans/{plan_id}/reject", headers=headers)
        update_rejected = client.patch(
            f"/sprint-plans/{plan_id}", json={"summary": "Try again"}, headers=headers
        )

    assert listed.status_code == 200
    assert listed.json()[0]["id"] == plan_id
    assert updated.status_code == 200
    assert updated.json()["goal"] == "Deliver the API lifecycle"
    assert [task["task_id"] for task in updated.json()["recommended_tasks"]] == [deferred_task_id]
    assert updated.json()["deferred_tasks"] == []
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert update_rejected.status_code == 409


def test_accepting_a_plan_closes_active_sprint_and_omits_stale_tasks() -> None:
    with TestClient(app) as client:
        headers, user_id = _register_and_login(client, "sprintplanacceptor")
        project_id = _create_project(client, headers, "Sprint Planning Accept")
        valid_task_id = _create_task(client, headers, project_id, "Build sprint endpoint")
        stale_task_id = _create_task(client, headers, project_id, "Already completed task")
        old_plan_id = _save_plan(project_id, user_id, [], status="accepted")
        plan_id = _save_plan(project_id, user_id, [valid_task_id, stale_task_id])

        with SessionLocal() as db:
            old_sprint = Sprint(
                project_id=UUID(project_id),
                source_plan_id=UUID(old_plan_id),
                goal="Previous sprint",
                start_date=_today() - timedelta(days=14),
                end_date=_today() - timedelta(days=1),
                status="active",
            )
            db.add(old_sprint)
            db.commit()
            old_sprint_id = old_sprint.id

        assert client.patch(f"/tasks/{stale_task_id}", json={"status": "done"}, headers=headers).status_code == 200
        accepted = client.post(f"/sprint-plans/{plan_id}/accept", headers=headers)

    assert accepted.status_code == 200
    body = accepted.json()
    assert body["status"] == "active"
    assert body["end_date"] == str(_today() + timedelta(days=13))
    assert [task["task_id"] for task in body["tasks"]] == [valid_task_id]

    with SessionLocal() as db:
        assert db.get(Sprint, old_sprint_id).status == "completed"
        assert db.get(SprintPlan, UUID(plan_id)).status == "accepted"


def test_non_member_cannot_view_a_sprint_plan() -> None:
    with TestClient(app) as client:
        owner_headers, owner_id = _register_and_login(client, "sprintplanowner")
        outsider_headers, _ = _register_and_login(client, "sprintplanoutsider")
        project_id = _create_project(client, owner_headers, "Private Sprint Planning")
        task_id = _create_task(client, owner_headers, project_id, "Private task")
        plan_id = _save_plan(project_id, owner_id, [task_id])
        response = client.get(f"/sprint-plans/{plan_id}", headers=outsider_headers)

    assert response.status_code == 403


def test_generate_sprint_plan_saves_a_valid_ollama_proposal(monkeypatch) -> None:
    with TestClient(app) as client:
        headers, _ = _register_and_login(client, "sprintplangenerator")
        project_id = _create_project(client, headers, "Sprint Planning Generate")
        task_id = _create_task(client, headers, project_id, "Create the Ollama adapter")

        class FakeOllamaClient:
            def generate_structured(self, prompt: str, response_schema: dict[str, object]) -> str:
                assert project_id in prompt
                assert "recommended_tasks" in response_schema["properties"]
                return json.dumps(
                    {
                        "goal": "Generate a useful sprint plan",
                        "summary": "Focus on the local AI integration.",
                        "risks": ["The local model may not be running."],
                        "recommended_tasks": [{"task_id": task_id, "reason": "Core feature work"}],
                        "deferred_tasks": [],
                    }
                )

        monkeypatch.setattr("app.services.sprint_planning.OllamaClient", FakeOllamaClient)
        response = client.post(
            f"/projects/{project_id}/sprint-plans",
            json={"max_tasks_per_assignee": 3},
            headers=headers,
        )

    assert response.status_code == 201
    assert response.json()["status"] == "draft"
    assert response.json()["max_tasks_per_assignee"] == 3
    assert response.json()["recommended_tasks"][0]["task_id"] == task_id


def test_generate_sprint_plan_rejects_invalid_or_unavailable_ollama(monkeypatch) -> None:
    with TestClient(app) as client:
        headers, _ = _register_and_login(client, "sprintplanfailure")
        project_id = _create_project(client, headers, "Sprint Planning Failure")
        _create_task(client, headers, project_id, "Valid context task")

        class InvalidOllamaClient:
            def generate_structured(self, prompt: str, response_schema: dict[str, object]) -> str:
                return json.dumps(
                    {
                        "goal": "Invalid proposal",
                        "summary": "Uses an unknown task.",
                        "risks": [],
                        "recommended_tasks": [
                            {"task_id": str(uuid4()), "reason": "This should be rejected"}
                        ],
                        "deferred_tasks": [],
                    }
                )

        monkeypatch.setattr("app.services.sprint_planning.OllamaClient", InvalidOllamaClient)
        invalid_response = client.post(f"/projects/{project_id}/sprint-plans", json={}, headers=headers)

        class UnavailableOllamaClient:
            def generate_structured(self, prompt: str, response_schema: dict[str, object]) -> str:
                raise OllamaUnavailableError("Ollama is offline")

        monkeypatch.setattr("app.services.sprint_planning.OllamaClient", UnavailableOllamaClient)
        unavailable_response = client.post(f"/projects/{project_id}/sprint-plans", json={}, headers=headers)
        plans = client.get(f"/projects/{project_id}/sprint-plans", headers=headers)

    assert invalid_response.status_code == 502
    assert unavailable_response.status_code == 503
    assert plans.json() == []
