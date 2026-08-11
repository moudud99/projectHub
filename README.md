# ProjectHub

A learning-focused project-management API built with FastAPI, SQLAlchemy, and PostgreSQL. It supports organizations, projects, tasks, comments, attachments, search, AI-assisted sprint planning, and on-demand AI task assignment.

## Task assignment agent

Users maintain a global plain-text skill list through `GET` and `PUT /users/me/skills`. Creating a task never invokes AI. A member of the task's organization can later call `POST /tasks/{task_id}/assignment`; this queues a durable background run and returns `202 Accepted`. Poll `GET /tasks/{task_id}/assignment` for `queued`, `running`, `assigned`, `no_match`, `failed`, or `superseded` status.

The worker uses Ollama first to extract required skills and then to map them to the exact, identity-free skill vocabulary of the organization's members. Application code selects the member with the most matches, using their active workload across all organizations as the tie-breaker. A completed analysis with no matching skill is returned as `200 OK` with `status: "no_match"` and `reason_code: "no_matching_skill"`.

## Sprint planning

As an optional decision-support feature, ProjectHub can prepare an AI-assisted sprint proposal from a project's unfinished tasks. Generation creates a **draft** only and never changes any task. A project member can review or edit the proposal, then explicitly accept it. Acceptance creates a 14-day active sprint and copies the still-eligible recommended task IDs into that sprint; the original task records, including their status and assignee, remain unchanged.

Generate a proposal with `POST /projects/{project_id}/sprint-plans`; the interactive API documentation includes the full request and response contracts at `http://localhost:8000/docs`.

## Deployment environment

The default Compose file is the long-lived deployment environment. Its PostgreSQL data is stored in the `postgres_data` Docker volume.

Before starting the stack, copy `.env.example` to `.env`, set a strong `SECRET_KEY`, and configure the supported local Ollama runtime:

```powershell
Copy-Item .env.example .env
```

```text
# The API runs inside Compose, so this reaches Ollama on the host machine.
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_MODEL=gemma4:12b
# Recommended for the current local 12B model.
OLLAMA_TIMEOUT_SECONDS=600
```

Install and start Ollama on the host, then pull the current supported model:

```powershell
ollama pull gemma4:12b
docker compose up --build -d
docker compose exec -T api alembic upgrade head
```

Run the migration before using sprint planning or task assignment. For native (non-Compose) development, use `OLLAMA_BASE_URL=http://localhost:11434` instead. The Compose fallback timeout is shorter, so set the 600-second value explicitly for this model. Compose starts the `assignment-worker` service alongside the API and database.

The worker safely retries its database poll while migrations are pending and has an `unless-stopped` restart policy, but it cannot process assignment requests until `alembic upgrade head` succeeds.

Open `http://localhost:8000/docs` for the API documentation.

### Sprint-planning troubleshooting

- **503 Service Unavailable:** Ollama could not be reached or a model is not configured. Check that Ollama is running, `OLLAMA_MODEL=gemma4:12b` is available, and the Compose API uses `http://host.docker.internal:11434`. Local generation can take several minutes, so use `OLLAMA_TIMEOUT_SECONDS=600` and recreate the API container after changing `.env`.
- **502 Bad Gateway:** Ollama responded, but its proposal did not pass the structured sprint-plan validation. Inspect the temporary response log:

  ```powershell
  docker compose exec -T api cat /tmp/projecthub-sprint-planning.log
  ```

- **500 Internal Server Error after deployment:** apply the current schema migration with `docker compose exec -T api alembic upgrade head`.

The log is a development diagnostic, not an audit record. It can contain project data and is removed when the API container is recreated. Ollama Cloud is not currently supported for this flow because it requires structured JSON output validation.

### Task-assignment troubleshooting

Assignment runs retain durable status and safe error categories in PostgreSQL. Response bodies from the applicable Ollama stages are redacted and written to a rotating, temporary JSON Lines log in the worker container:

```powershell
docker compose exec -T assignment-worker cat /tmp/projecthub-task-assignment.log
```

The response log is diagnostic rather than an audit record, is truncated per response, and disappears when the worker container is recreated. Prompts, workload, and skill-to-user mappings are not logged; known exact task content and email/UUID-like response values are redacted. Model output can still paraphrase sensitive information, so restrict access to this log.

## Fresh test environment

The test environment uses a separate PostgreSQL service and temporary database storage. Every test run starts with an empty database, applies all Alembic migrations, and runs Pytest.

```powershell
docker compose -f compose.test.yaml up --build --abort-on-container-exit --exit-code-from tests
```

Afterward, remove the stopped test containers with:

```powershell
docker compose -f compose.test.yaml down
```

The API checks its PostgreSQL connection at startup. `GET /health` returns the API health status.

## Local development

Create a virtual environment, install the project, configure a local PostgreSQL database in `.env`, then run:

```powershell
uvicorn app.main:app --reload
```
