import json
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models.organization import OrganizationMember
from app.models.task import Task
from app.models.task_assignment import TaskAssignmentRun
from app.services import task_assignment_worker
from app.services.ollama import OllamaUnavailableError
from app.services.task_assignment import task_input_hash
from app.services.task_assignment_worker import TaskAssignmentWorker


def _register_and_login(
    client: TestClient, name: str
) -> tuple[dict[str, str], str]:
    username = f"{name}_{uuid4().hex[:8]}"
    email = f"{username}@example.com"
    registration = client.post(
        "/auth/register",
        json={
            "username": username,
            "email": email,
            "password": "safe-password-123",
        },
    )
    assert registration.status_code == 201
    tokens = client.post(
        "/auth/login",
        json={"email": email, "password": "safe-password-123"},
    )
    assert tokens.status_code == 200
    return (
        {"Authorization": f"Bearer {tokens.json()['access_token']}"},
        registration.json()["id"],
    )


def _create_organization_and_project(
    client: TestClient,
    headers: dict[str, str],
    name: str,
) -> tuple[str, str]:
    organization = client.post(
        "/organizations",
        json={"name": f"{name} {uuid4().hex[:8]}"},
        headers=headers,
    )
    assert organization.status_code == 201
    organization_id = organization.json()["id"]

    project = client.post(
        "/projects",
        json={"organization_id": organization_id, "title": f"{name} project"},
        headers=headers,
    )
    assert project.status_code == 201
    return organization_id, project.json()["id"]


def _create_task(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    title: str,
    *,
    description: str | None = None,
    status: str = "todo",
    assignee_id: str | None = None,
) -> str:
    payload: dict[str, object] = {
        "project_id": project_id,
        "title": title,
        "status": status,
    }
    if description is not None:
        payload["description"] = description
    if assignee_id is not None:
        payload["assignee_id"] = assignee_id
    response = client.post("/tasks", json=payload, headers=headers)
    assert response.status_code == 201
    return response.json()["id"]


def _add_organization_members(organization_id: str, *user_ids: str) -> None:
    with SessionLocal() as db:
        db.add_all(
            OrganizationMember(
                organization_id=UUID(organization_id),
                user_id=UUID(user_id),
                role="member",
            )
            for user_id in user_ids
        )
        db.commit()


def _set_skills(
    client: TestClient,
    headers: dict[str, str],
    skills: list[str],
) -> None:
    response = client.put("/users/me/skills", json={"skills": skills}, headers=headers)
    assert response.status_code == 200


class _FakeOllamaClient:
    def __init__(self, *responses: dict[str, object]) -> None:
        self.responses = list(responses)
        self.call_count = 0
        self.prompts: list[str] = []

    def generate_structured(
        self,
        prompt: str,
        response_schema: Mapping[str, Any],
    ) -> str:
        self.call_count += 1
        self.prompts.append(prompt)
        assert prompt
        assert response_schema["type"] == "object"
        assert self.responses, "The worker made an unexpected Ollama request"
        return json.dumps(self.responses.pop(0))


def _run_worker(
    required_skills: list[str],
    matched_skills: list[str],
    *,
    unmatched_required_skills: list[str] | None = None,
) -> None:
    fake_client = _FakeOllamaClient(
        {
            "specialized_skills_required": bool(required_skills),
            "required_skills": required_skills,
            "summary": (
                "Specialized implementation skills are required."
                if required_skills
                else "No specialized skill is required."
            ),
        },
        {
            "matched_skills": matched_skills,
            "unmatched_required_skills": unmatched_required_skills or [],
        },
    )
    worker = TaskAssignmentWorker(
        SessionLocal,
        ollama_client_factory=lambda: fake_client,
    )

    assert worker.run_once(worker_id=f"assignment-test-{uuid4()}") is True
    assert fake_client.responses == []


def test_assignment_post_queues_and_get_returns_the_same_run() -> None:
    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(client, "assignment_queue_owner")
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Assignment Queue"
        )
        task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Analyze the queued task",
            description="Determine which implementation skills are required.",
        )

        queued = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        repeated = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        polled = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)

        assert queued.status_code == 202
        assert repeated.status_code == 202
        assert polled.status_code == 200
        assert queued.json()["id"] == repeated.json()["id"] == polled.json()["id"]
        assert queued.json()["task_id"] == task_id
        assert queued.json()["status"] == "queued"
        assert queued.json()["attempt_count"] == 0
        assert queued.json()["selected_assignee"] is None

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_concurrent_workers_cannot_claim_the_same_assignment_run() -> None:
    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(client, "assignment_claim_owner")
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Concurrent Assignment Claim"
        )
        task_id = _create_task(client, owner_headers, project_id, "Claim this once")
        queued = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert queued.status_code == 202
        run_id = UUID(queued.json()["id"])

        worker = TaskAssignmentWorker(SessionLocal)
        barrier = Barrier(2)

        def claim(worker_id: str) -> UUID | None:
            barrier.wait()
            return worker._claim_next(worker_id)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(claim, ("claim-worker-1", "claim-worker-2")))

        assert results.count(run_id) == 1
        assert results.count(None) == 1

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_outsider_cannot_request_or_poll_an_assignment() -> None:
    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(client, "assignment_private_owner")
        outsider_headers, _ = _register_and_login(client, "assignment_outsider")
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Private Assignment"
        )
        task_id = _create_task(client, owner_headers, project_id, "Private task")

        outsider_request = client.post(
            f"/tasks/{task_id}/assignment", headers=outsider_headers
        )
        owner_request = client.post(
            f"/tasks/{task_id}/assignment", headers=owner_headers
        )
        outsider_poll = client.get(
            f"/tasks/{task_id}/assignment", headers=outsider_headers
        )

        assert outsider_request.status_code == 403
        assert owner_request.status_code == 202
        assert outsider_poll.status_code == 403

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_assignment_request_returns_precise_conflicts() -> None:
    with TestClient(app) as client:
        owner_headers, owner_id = _register_and_login(
            client, "assignment_conflict_owner"
        )
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Assignment Conflicts"
        )
        assigned_task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Already assigned",
            assignee_id=owner_id,
        )
        done_task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Already done",
            status="done",
        )

        assigned_response = client.post(
            f"/tasks/{assigned_task_id}/assignment", headers=owner_headers
        )
        ineligible_response = client.post(
            f"/tasks/{done_task_id}/assignment", headers=owner_headers
        )

        assert assigned_response.status_code == 409
        assert assigned_response.json()["detail"]["code"] == "task_already_assigned"
        assert ineligible_response.status_code == 409
        assert ineligible_response.json()["detail"]["code"] == "task_not_assignable"

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_worker_prefers_skill_coverage_then_uses_global_workload_to_break_ties() -> None:
    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(client, "assignment_ranking_owner")
        expert_headers, expert_id = _register_and_login(client, "assignment_expert")
        peer_headers, peer_id = _register_and_login(client, "assignment_peer")

        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Assignment Ranking"
        )
        workload_organization_id, workload_project_id = _create_organization_and_project(
            client, owner_headers, "External Workload"
        )
        _add_organization_members(organization_id, expert_id, peer_id)
        _add_organization_members(workload_organization_id, expert_id)
        _set_skills(client, expert_headers, ["Python", "FastAPI"])
        _set_skills(client, peer_headers, ["Python"])

        _create_task(
            client,
            owner_headers,
            workload_project_id,
            "Expert's work in another organization",
            assignee_id=expert_id,
        )
        coverage_task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Build a Python FastAPI service",
        )
        queued_for_coverage = client.post(
            f"/tasks/{coverage_task_id}/assignment", headers=peer_headers
        )
        assert queued_for_coverage.status_code == 202

        _run_worker(["python", "fastapi"], ["python", "fastapi"])

        coverage_result = client.get(
            f"/tasks/{coverage_task_id}/assignment", headers=owner_headers
        )
        assert coverage_result.status_code == 200
        assert coverage_result.json()["status"] == "assigned"
        assert coverage_result.json()["selected_assignee"]["id"] == expert_id

        assert client.patch(
            f"/tasks/{coverage_task_id}",
            json={"status": "done"},
            headers=owner_headers,
        ).status_code == 200

        tie_task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Implement a Python utility",
        )
        queued_for_tie = client.post(
            f"/tasks/{tie_task_id}/assignment", headers=expert_headers
        )
        assert queued_for_tie.status_code == 202

        _run_worker(["python"], ["python"])

        tie_result = client.get(
            f"/tasks/{tie_task_id}/assignment", headers=owner_headers
        )
        task_result = client.get(f"/tasks/{tie_task_id}", headers=owner_headers)
        assert tie_result.status_code == 200
        assert tie_result.json()["status"] == "assigned"
        assert tie_result.json()["selected_assignee"]["id"] == peer_id
        assert task_result.json()["assignee"]["id"] == peer_id

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204
        assert client.delete(
            f"/organizations/{workload_organization_id}", headers=owner_headers
        ).status_code == 204


def test_worker_skips_skill_matching_and_uses_workload_for_a_general_task() -> None:
    with TestClient(app) as client:
        owner_headers, owner_id = _register_and_login(
            client, "assignment_general_owner"
        )
        member_headers, member_id = _register_and_login(
            client, "assignment_general_member"
        )
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "General Task Assignment"
        )
        workload_organization_id, workload_project_id = _create_organization_and_project(
            client, owner_headers, "General Task Workload"
        )
        _add_organization_members(organization_id, member_id)

        _create_task(
            client,
            owner_headers,
            workload_project_id,
            "Owner's work in another organization",
            assignee_id=owner_id,
        )
        task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Organize the weekly team notes",
        )
        queued = client.post(f"/tasks/{task_id}/assignment", headers=member_headers)
        assert queued.status_code == 202

        fake_client = _FakeOllamaClient(
            {
                "specialized_skills_required": False,
                "required_skills": [],
                "summary": "No specialized skill is required.",
            }
        )
        worker = TaskAssignmentWorker(
            SessionLocal,
            ollama_client_factory=lambda: fake_client,
        )
        assert worker.run_once(worker_id=f"assignment-test-{uuid4()}") is True

        result = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert fake_client.call_count == 1
        assert fake_client.responses == []
        assert result.status_code == 200
        assert result.json()["status"] == "assigned"
        assert result.json()["selected_assignee"]["id"] == member_id

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204
        assert client.delete(
            f"/organizations/{workload_organization_id}", headers=owner_headers
        ).status_code == 204


def test_no_matching_skill_is_a_successful_poll_result() -> None:
    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(client, "assignment_nomatch_owner")
        member_headers, member_id = _register_and_login(client, "assignment_sql_member")
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Assignment No Match"
        )
        _add_organization_members(organization_id, member_id)
        _set_skills(client, member_headers, ["SQL"])
        task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Write a Rust device driver",
        )
        queued = client.post(f"/tasks/{task_id}/assignment", headers=member_headers)
        assert queued.status_code == 202

        _run_worker(
            ["rust"],
            [],
            unmatched_required_skills=["rust"],
        )

        result = client.get(f"/tasks/{task_id}/assignment", headers=member_headers)
        task = client.get(f"/tasks/{task_id}", headers=member_headers)
        assert result.status_code == 200
        assert result.json()["status"] == "no_match"
        assert result.json()["reason_code"] == "no_matching_skill"
        assert result.json()["selected_assignee"] is None
        assert task.json()["assignee"] is None

        with SessionLocal() as db:
            assignment_run = db.scalar(
                select(TaskAssignmentRun).where(
                    TaskAssignmentRun.id == UUID(result.json()["id"])
                )
            )
            assert assignment_run is not None
            assert assignment_run.unmatched_required_skills == ["rust"]

        retry = client.post(f"/tasks/{task_id}/assignment", headers=member_headers)
        assert retry.status_code == 202
        assert retry.json()["status"] == "queued"
        assert retry.json()["id"] != result.json()["id"]

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_empty_member_skill_vocabulary_short_circuits_to_no_match() -> None:
    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(
            client, "assignment_empty_vocabulary_owner"
        )
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Assignment Empty Vocabulary"
        )
        task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Write a Rust device driver",
        )
        queued = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert queued.status_code == 202

        fake_client = _FakeOllamaClient(
            {
                "specialized_skills_required": True,
                "required_skills": ["rust"],
                "summary": "Rust is required.",
            }
        )
        worker = TaskAssignmentWorker(
            SessionLocal,
            ollama_client_factory=lambda: fake_client,
        )
        assert worker.run_once(worker_id=f"assignment-test-{uuid4()}") is True

        result = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert fake_client.call_count == 1
        assert fake_client.responses == []
        assert result.status_code == 200
        assert result.json()["status"] == "no_match"
        assert result.json()["reason_code"] == "no_matching_skill"

        with SessionLocal() as db:
            assignment_run = db.get(TaskAssignmentRun, UUID(result.json()["id"]))
            assert assignment_run is not None
            assert assignment_run.matched_skills == []
            assert assignment_run.unmatched_required_skills == ["rust"]

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_manual_assignment_supersedes_a_queued_agent_run() -> None:
    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(client, "assignment_manual_owner")
        member_headers, member_id = _register_and_login(client, "assignment_manual_member")
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Manual Assignment"
        )
        _add_organization_members(organization_id, member_id)
        _set_skills(client, member_headers, ["Python"])
        task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Task assigned while the agent is queued",
        )

        queued = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        manual_assignment = client.patch(
            f"/tasks/{task_id}",
            json={"assignee_id": member_id},
            headers=owner_headers,
        )
        assert queued.status_code == 202
        assert manual_assignment.status_code == 200

        result = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert result.status_code == 200
        assert result.json()["status"] == "superseded"
        assert result.json()["reason_code"] == "task_already_assigned"
        assert result.json()["selected_assignee"] is None

        def unexpected_client_factory() -> _FakeOllamaClient:
            raise AssertionError("Ollama must not run after a manual assignment")

        worker = TaskAssignmentWorker(
            SessionLocal,
            ollama_client_factory=unexpected_client_factory,
        )
        assert worker.run_once(worker_id=f"assignment-test-{uuid4()}") is False

        task = client.get(f"/tasks/{task_id}", headers=owner_headers)
        assert task.json()["assignee"]["id"] == member_id

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_worker_reclaims_and_processes_an_expired_running_lease() -> None:
    with TestClient(app) as client:
        owner_headers, owner_id = _register_and_login(
            client, "assignment_expired_lease_owner"
        )
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Expired Assignment Lease"
        )
        task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Organize the project notes",
        )
        queued = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert queued.status_code == 202
        run_id = UUID(queued.json()["id"])

        with SessionLocal() as db:
            run = db.get(TaskAssignmentRun, run_id)
            assert run is not None
            run.status = "running"
            run.attempt_count = 1
            run.worker_id = "expired-worker"
            run.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
            db.commit()

        fake_client = _FakeOllamaClient(
            {
                "specialized_skills_required": False,
                "required_skills": [],
                "summary": "No specialized skill is required.",
            }
        )
        worker = TaskAssignmentWorker(
            SessionLocal,
            ollama_client_factory=lambda: fake_client,
        )
        assert worker.run_once(worker_id="replacement-worker") is True

        result = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert fake_client.call_count == 1
        assert result.status_code == 200
        assert result.json()["status"] == "assigned"
        assert result.json()["attempt_count"] == 2
        assert result.json()["selected_assignee"]["id"] == owner_id

        with SessionLocal() as db:
            reclaimed_run = db.get(TaskAssignmentRun, run_id)
            assert reclaimed_run is not None
            assert reclaimed_run.worker_id is None
            assert reclaimed_run.lease_expires_at is None

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_worker_does_not_reclaim_an_expired_lease_after_max_attempts(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        task_assignment_worker.settings, "assignment_worker_max_attempts", 1
    )
    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(
            client, "assignment_exhausted_lease_owner"
        )
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Exhausted Assignment Lease"
        )
        task_id = _create_task(client, owner_headers, project_id, "Do not reclaim")
        queued = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert queued.status_code == 202
        run_id = UUID(queued.json()["id"])

        with SessionLocal() as db:
            run = db.get(TaskAssignmentRun, run_id)
            assert run is not None
            run.status = "running"
            run.attempt_count = 1
            run.worker_id = "expired-final-worker"
            run.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
            db.commit()

        def unexpected_client_factory():
            raise AssertionError("Ollama should not be called after the attempt limit")

        worker = TaskAssignmentWorker(
            SessionLocal,
            ollama_client_factory=unexpected_client_factory,
        )
        assert worker.run_once(worker_id="replacement-worker") is True

        result = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert result.status_code == 200
        assert result.json()["status"] == "failed"
        assert result.json()["reason_code"] == "worker_lease_expired"
        assert result.json()["error_category"] == "worker_error"
        assert result.json()["attempt_count"] == 1

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_task_content_change_requeues_before_ollama_and_refreshes_the_prompt() -> None:
    with TestClient(app) as client:
        owner_headers, owner_id = _register_and_login(
            client, "assignment_changed_task_owner"
        )
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Changed Assignment Task"
        )
        task_id = _create_task(
            client,
            owner_headers,
            project_id,
            "Outdated assignment title",
            description="Outdated assignment description.",
        )
        queued = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert queued.status_code == 202
        run_id = UUID(queued.json()["id"])

        with SessionLocal() as db:
            original_run = db.get(TaskAssignmentRun, run_id)
            assert original_run is not None
            original_hash = original_run.input_hash

        fresh_title = "Fresh assignment title"
        fresh_description = "Fresh assignment description for the agent."
        updated = client.patch(
            f"/tasks/{task_id}",
            json={"title": fresh_title, "description": fresh_description},
            headers=owner_headers,
        )
        assert updated.status_code == 200

        def unexpected_client_factory() -> _FakeOllamaClient:
            raise AssertionError("Ollama must not run with stale task content")

        stale_worker = TaskAssignmentWorker(
            SessionLocal,
            ollama_client_factory=unexpected_client_factory,
        )
        assert stale_worker.run_once(worker_id="stale-content-worker") is True

        requeued = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert requeued.status_code == 200
        assert requeued.json()["id"] == str(run_id)
        assert requeued.json()["status"] == "queued"
        assert requeued.json()["reason_code"] == "task_content_changed"
        assert requeued.json()["attempt_count"] == 0

        with SessionLocal() as db:
            refreshed_run = db.get(TaskAssignmentRun, run_id)
            refreshed_task = db.get(Task, UUID(task_id))
            assert refreshed_run is not None
            assert refreshed_task is not None
            assert refreshed_run.input_hash != original_hash
            assert refreshed_run.input_hash == task_input_hash(refreshed_task)

        fake_client = _FakeOllamaClient(
            {
                "specialized_skills_required": False,
                "required_skills": [],
                "summary": "No specialized skill is required.",
            }
        )
        fresh_worker = TaskAssignmentWorker(
            SessionLocal,
            ollama_client_factory=lambda: fake_client,
        )
        assert fresh_worker.run_once(worker_id="fresh-content-worker") is True

        assert fake_client.call_count == 1
        task_context = json.loads(fake_client.prompts[0].split("Task:\n", 1)[1])
        assert task_context == {
            "title": fresh_title,
            "description": fresh_description,
        }
        result = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert result.status_code == 200
        assert result.json()["id"] == str(run_id)
        assert result.json()["status"] == "assigned"
        assert result.json()["attempt_count"] == 1
        assert result.json()["selected_assignee"]["id"] == owner_id

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204


def test_worker_retries_model_failures_three_times_and_keeps_task_unassigned(
    monkeypatch,
) -> None:
    class UnavailableOllamaClient:
        def generate_structured(
            self, prompt: str, response_schema: Mapping[str, Any]
        ) -> str:
            raise OllamaUnavailableError("Ollama is unavailable")

    monkeypatch.setattr(task_assignment_worker.settings, "ollama_model", "test-model")
    monkeypatch.setattr(task_assignment_worker.settings, "assignment_worker_max_attempts", 3)

    with TestClient(app) as client:
        owner_headers, _ = _register_and_login(client, "assignment_retry_owner")
        organization_id, project_id = _create_organization_and_project(
            client, owner_headers, "Assignment Retry"
        )
        task_id = _create_task(client, owner_headers, project_id, "Analyze an outage")
        queued = client.post(f"/tasks/{task_id}/assignment", headers=owner_headers)
        assert queued.status_code == 202
        run_id = UUID(queued.json()["id"])

        worker = TaskAssignmentWorker(
            SessionLocal, ollama_client_factory=UnavailableOllamaClient
        )
        for attempt in range(1, 4):
            assert worker.run_once(worker_id=f"retry-worker-{attempt}") is True
            with SessionLocal() as db:
                run = db.get(TaskAssignmentRun, run_id)
                assert run is not None
                assert run.attempt_count == attempt
                assert run.model == "test-model"
                if attempt < 3:
                    assert run.status == "queued"
                    run.available_at = datetime.now(UTC) - timedelta(seconds=1)
                    db.commit()

        result = client.get(f"/tasks/{task_id}/assignment", headers=owner_headers)
        task = client.get(f"/tasks/{task_id}", headers=owner_headers)
        assert result.status_code == 200
        assert result.json()["status"] == "failed"
        assert result.json()["reason_code"] == "model_unavailable"
        assert result.json()["error_category"] == "model_unavailable"
        assert result.json()["attempt_count"] == 3
        assert task.json()["assignee"] is None

        assert client.delete(
            f"/organizations/{organization_id}", headers=owner_headers
        ).status_code == 204
