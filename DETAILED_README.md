# ProjectHub: Detailed Guide

ProjectHub is a learning-focused project-management REST API. It is inspired by tools such as Jira, Linear, and Trello, while deliberately remaining a single FastAPI application with a clear, approachable architecture. AI sprint planning and on-demand task assignment are optional features alongside the core organization, project, task, collaboration, attachment, and search workflows.

The project demonstrates modern Python backend development with FastAPI, SQLAlchemy 2.0, PostgreSQL, Alembic, Pydantic v2, JWT authentication, Docker, Pytest, and a locally hosted Ollama integration for structured planning and task-skill analysis.

## What it does

Authenticated users can create organizations, organize work into projects, create and manage tasks, maintain a global skill list, add task comments, upload local file attachments, search their accessible projects and tasks, request an AI-assisted sprint proposal, and explicitly queue AI-assisted assignment for an unassigned task.

Sprint planning is decision support, not autonomous task management. It uses the project's unfinished work to create a reviewable draft. The user can edit, accept, or reject that draft; only acceptance creates a 14-day sprint. Existing task records are never automatically updated, reassigned, or closed.

The API is available locally at `http://localhost:8000`. Its interactive OpenAPI documentation is at `http://localhost:8000/docs`.

## Architecture

The application is organized by responsibility:

```text
app/
|- api/             # FastAPI route handlers, including sprint-plan routes
|- core/            # Settings, JWT/password security, dependencies
|- db/              # SQLAlchemy engine, sessions, base model
|- models/          # SQLAlchemy database models, including plans and sprints
|- schemas/         # Pydantic request and response contracts
|- repositories/    # Database queries and persistence operations
|- services/        # Business rules, authorization, Ollama, planning, validation
|- workers/         # Durable PostgreSQL-backed task-assignment worker
|- uploads/         # Local attachment storage
`- main.py          # Application factory and router registration
```

Routes handle HTTP concerns. Services apply authorization and business rules. Sprint planning builds and validates a proposal, while the assignment worker performs two identity-free Ollama stages and selects a user deterministically from database state. Repositories contain the rest of the database access. This separation keeps features small and easier to test.

## Technology stack

| Area | Technology |
| --- | --- |
| Web API | FastAPI and Uvicorn |
| Data validation | Pydantic v2 |
| ORM | SQLAlchemy 2.0 |
| Database | PostgreSQL 16 |
| Schema migrations | Alembic |
| Authentication | JWT with PyJWT |
| Password hashing | Argon2 through pwdlib |
| File uploads | python-multipart and local storage |
| AI workflows | Local Ollama HTTP API with `httpx`; structured JSON validation |
| Containers | Docker and Docker Compose |
| Tests | Pytest and FastAPI TestClient |

## Core data model

| Model | Purpose |
| --- | --- |
| User | Account credentials and identity. |
| UserSkill | A normalized skill name belonging to a user across organizations. |
| Organization | A workspace owned by a user. |
| OrganizationMember | Membership and role record linking users to organizations. |
| Project | A project inside an organization. |
| Task | A unit of work inside a project, with status, priority, due date, creator, and optional assignee. |
| TaskAssignmentRun | A durable queued analysis run, its internal skill results, outcome, and diagnostics. |
| Comment | A message attached to a task. |
| Attachment | Metadata for a task file stored locally. |
| SprintPlan | A generated, editable sprint proposal with goal, summary, risks, status, task cap, and creator. |
| SprintPlanTask | An ordered recommended or deferred task snapshot in a plan, including its reason. |
| Sprint | A 14-day active or completed sprint created only when a plan is accepted. |
| SprintTask | An ordered task ID snapshot copied from accepted recommendations into a sprint. |

Plan and sprint task links retain task IDs rather than mutating or owning the underlying `Task` records. This preserves the proposal history while keeping sprint planning non-destructive.

Creating an organization automatically creates an `owner` membership for its creator. A user must belong to an organization to view its projects, tasks, comments, attachments, and sprint plans.

## Authentication and authorization

Passwords are never stored directly. They are hashed with Argon2 before persistence. Login produces two JWTs:

- An access token for protected API requests.
- A refresh token for obtaining a new token pair.

Pass the access token in the `Authorization` header:

```text
Authorization: Bearer <access-token>
```

Organization owners can update or delete their organizations and projects. Organization members can access the workspace's projects, tasks, and sprint-planning endpoints. A task can be changed or deleted by its creator or the organization owner. All file downloads check task access first.

`POST /auth/refresh` accepts a refresh token only; refresh tokens cannot be used as access tokens.

## API reference

### Health

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/health` | Reports that the API process is available. |

### Authentication

| Method | Endpoint | Description |
| --- | --- | --- |
| POST | `/auth/register` | Create a user account. |
| POST | `/auth/login` | Obtain access and refresh tokens. |
| POST | `/auth/refresh` | Exchange a refresh token for a new token pair. |
| GET | `/auth/me` | Return the authenticated user profile. |

### User skills

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/users/me/skills` | List the authenticated user's global skills. |
| PUT | `/users/me/skills` | Atomically replace the authenticated user's skills. |

### Organizations

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/organizations` | List the current user's organizations. |
| POST | `/organizations` | Create an organization. |
| GET | `/organizations/{organization_id}` | Get an accessible organization. |
| PATCH | `/organizations/{organization_id}` | Update an owned organization. |
| DELETE | `/organizations/{organization_id}` | Delete an owned organization. |

### Projects and tasks

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/projects` | List accessible projects; optionally filter with `organization_id`. |
| POST | `/projects` | Create a project in an accessible organization. |
| GET/PATCH/DELETE | `/projects/{project_id}` | Read, update, or delete a project. |
| GET | `/tasks` | List accessible tasks; optionally filter with `project_id`. |
| POST | `/tasks` | Create a task. |
| GET/PATCH/DELETE | `/tasks/{task_id}` | Read, update, or delete a task. |

### On-demand task assignment

Creating a task does not invoke Ollama. Any member of the task's organization can explicitly start assignment for an unassigned `todo` or `in_progress` task.

| Method | Endpoint | Description |
| --- | --- | --- |
| POST | `/tasks/{task_id}/assignment` | Queue assignment and return `202`; an active request is idempotent. |
| GET | `/tasks/{task_id}/assignment` | Return the latest assignment run for polling. |

The worker first extracts free-form requirements from only the task title and description. It then sends those requirements and a de-duplicated, identity-free list of organization-member skills to Ollama. The validated response may contain only exact values from that list. Application code maps matches back to members, chooses the user with the most matches, and uses the user's active task count across all organizations as the tie-breaker.

A completed analysis with no applicable member remains a successful status lookup: `GET` returns `200` with `status: "no_match"` and a reason such as `no_matching_skill`. Request-time conflicts such as an already assigned or ineligible task return `409`. The worker rechecks and locks current database state before assignment, so it never overwrites a manual assignment.

### Sprint planning

All endpoints require an authenticated member of the sprint plan's project organization.

| Method | Endpoint | Description |
| --- | --- | --- |
| POST | `/projects/{project_id}/sprint-plans` | Generate and save a draft proposal. |
| GET | `/projects/{project_id}/sprint-plans` | List the project's proposals. |
| GET | `/sprint-plans/{plan_id}` | Get one proposal. |
| PATCH | `/sprint-plans/{plan_id}` | Edit a draft proposal. |
| POST | `/sprint-plans/{plan_id}/accept` | Accept a draft and create its active sprint. |
| POST | `/sprint-plans/{plan_id}/reject` | Reject a draft proposal. |

Generate accepts an optional task cap per assignee (default `5`, range `1` through `100`):

```http
POST /projects/6059c98b-0235-487d-93bd-775728d08bee/sprint-plans
Authorization: Bearer <access-token>
Content-Type: application/json

{
  "max_tasks_per_assignee": 5
}
```

A successful generation returns `201 Created`. The UUIDs and timestamps below are abbreviated only for readability:

```json
{
  "id": "a9b0...",
  "project_id": "6059...",
  "created_by": "d6e7...",
  "goal": "Deliver the highest-value unfinished work in the next sprint.",
  "summary": "The proposal prioritizes the project's ready work.",
  "risks": ["One task has a near-term due date."],
  "status": "draft",
  "max_tasks_per_assignee": 5,
  "recommended_tasks": [
    {"id": "c1d2...", "task_id": "e3f4...", "position": 0, "reason": "High priority and ready to start."}
  ],
  "deferred_tasks": [],
  "created_at": "2026-08-10T12:00:00Z",
  "updated_at": "2026-08-10T12:00:00Z"
}
```

### Comments, attachments, and search

| Method | Endpoint | Description |
| --- | --- | --- |
| GET/POST | `/tasks/{task_id}/comments` | List or create task comments. |
| POST | `/tasks/{task_id}/attachments` | Upload a multipart file using the `file` field. |
| GET | `/attachments/{attachment_id}` | Download an accessible attachment. |
| GET | `/search/projects?q=...` | Search accessible project titles. |
| GET | `/search/tasks?q=...` | Search accessible task titles. |

## Sprint-planning validation and lifecycle

Generation considers only tasks whose status is `todo` or `in_progress`. The context sent to the model includes project details and relevant task fields such as status, priority, due date, and assignment/workload information.

The planning validator requires a goal, summary, risks, recommended tasks, and deferred tasks. It accepts only task IDs supplied from the same project, rejects duplicates and overlap between the two groups, and enforces the requested per-assignee task cap. Manual edits receive the same project, duplicate, overlap, and capacity validation and are permitted only while the plan is `draft`.

Accepting a draft rechecks the recommended tasks. Tasks that are no longer unfinished are filtered out; if none remain, acceptance returns a conflict instead of creating an empty sprint. The service completes any active sprint in the project, then creates a new `active` sprint from today through 13 days later (14 calendar days total) and copies the eligible task IDs. It does not alter those tasks themselves. A plan can be rejected only while it is a draft; accepted and rejected plans are immutable.

## Ollama setup and operations

Sprint planning supports a locally running Ollama instance and the current tested local model, `gemma4:12b`. Install and start Ollama on the host, then pull the model:

```powershell
ollama pull gemma4:12b
```

Set these values in `.env` when the API runs with Docker Compose:

```text
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_MODEL=gemma4:12b
OLLAMA_TIMEOUT_SECONDS=600
```

`host.docker.internal` lets the Compose API reach Ollama on the host. Native API execution uses `http://localhost:11434` instead. The application calls Ollama's `/api/chat` endpoint in JSON mode and validates the returned proposal before it can be saved. A 600-second timeout is recommended for the current local 12B model; set it explicitly because Compose has a shorter fallback timeout.

Ollama Cloud is not currently supported by this structured sprint-planning flow. Its cloud-model path does not provide the structured-output capability this proposal validation needs.

### Error and diagnostic guidance

| Status | Meaning and response |
| --- | --- |
| 422 | Invalid request or draft edit, including task-cap, duplicate, overlap, or same-project validation failures. |
| 409 | Invalid lifecycle transition, a non-draft edit/accept/reject, or no eligible recommended tasks remain at acceptance. |
| 502 | Ollama responded, but the response failed sprint-plan validation. |
| 503 | Ollama is unavailable, unreachable, or no model is configured. |

For a `503`, verify that Ollama is running, the configured `gemma4:12b` model is present, and that the API container uses the host URL above. A `502` can be investigated from the temporary raw-response log:

```powershell
docker compose exec -T api cat /tmp/projecthub-sprint-planning.log
```

This file is a development diagnostic rather than a persistent audit log. It may contain project data and is removed whenever the API container is recreated.

Task assignment writes a separate rotating JSON Lines diagnostic containing redacted, length-capped response bodies from each applicable model stage and their validation result:

```powershell
docker compose exec -T assignment-worker cat /tmp/projecthub-task-assignment.log
```

This temporary worker log includes run/task identifiers, stage, model, attempt, duration, HTTP status, and normalized errors. Known exact task content and email/UUID-like response values are redacted; prompts, workloads, and skill-to-user mappings are not logged. Because model output can paraphrase sensitive information, access to the file should still be restricted. Durable assignment status remains in PostgreSQL when the container and log are removed.

## Deployment environment

The default Compose configuration runs the API, the task-assignment worker, and PostgreSQL with persistent Docker volumes:

- `postgres_data` persists database records.
- `uploads_data` persists uploaded files.

Before a real deployment, copy `.env.example` to `.env`, replace `SECRET_KEY` with a long, unique random value, set the Ollama and assignment-worker variables, and apply migrations before using either AI feature:

```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose exec -T api alembic upgrade head
```

The assignment worker tolerates a database whose migration is still pending and retries polling; its Compose service also restarts unless explicitly stopped. Assignment processing begins after the migration succeeds.

Stop the stack without deleting its data:

```powershell
docker compose down
```

## Fresh test environment

`compose.test.yaml` uses a separate PostgreSQL container whose database directory is temporary. Each run starts from an empty database, applies the full Alembic migration history, and runs Pytest. It cannot modify deployment data.

```powershell
docker compose -f compose.test.yaml up --build --abort-on-container-exit --exit-code-from tests
```

Remove stopped test containers afterward:

```powershell
docker compose -f compose.test.yaml down
```

## Migrations

The initial, sprint-planning, and task-assignment migrations are located in `alembic/versions/`. Apply outstanding migrations in the deployment container with:

```powershell
docker compose exec -T api alembic upgrade head
```

For future model changes, create a new revision and review it before applying it:

```powershell
docker compose exec -T api alembic revision --autogenerate -m "describe the change"
docker compose exec -T api alembic upgrade head
```

## Test coverage

The test suite runs against a fresh PostgreSQL database and covers:

- API health and database migration/schema verification
- Registration, login, refresh, and protected profile access
- JWT token-type protection
- Organization, project, task, comment, and attachment workflows
- Authorization boundaries between users
- Case-insensitive project and task search
- Sprint-plan persistence, lifecycle rules, validation, and mocked Ollama generation
- Global user-skill normalization, replacement, and isolation
- Assignment authorization, two-stage validation, durable processing, selection, and diagnostics

## Scope intentionally excluded

To keep ProjectHub focused, it uses PostgreSQL directly for its one durable assignment queue and does not include an external message broker, microservices, GraphQL, WebSockets, payments, email, external identity providers, cloud file storage, or automatic workload rebalancing.

Redis caching is intentionally deferred as an optional future phase.
