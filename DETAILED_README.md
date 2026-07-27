# ProjectHub: Detailed Guide

ProjectHub is a learning-focused project-management REST API. It is inspired by tools such as Jira, Linear, and Trello, while deliberately remaining a single FastAPI application with a clear, approachable architecture.

The project demonstrates modern Python backend development with FastAPI, SQLAlchemy 2.0, PostgreSQL, Alembic, Pydantic v2, JWT authentication, Docker, and Pytest.

## What it does

Authenticated users can create organizations, organize work into projects, create and manage tasks, add task comments, upload local file attachments, and search their accessible projects and tasks.

The API is available locally at `http://localhost:8000`. Its interactive OpenAPI documentation is at `http://localhost:8000/docs`.

## Architecture

The application is organized by responsibility:

```text
app/
├── api/             # FastAPI route handlers
├── core/            # Settings, JWT/password security, dependencies
├── db/              # SQLAlchemy engine, sessions, base model
├── models/          # SQLAlchemy database models
├── schemas/         # Pydantic request and response contracts
├── repositories/    # Database queries and persistence operations
├── services/        # Business rules and authorization
├── uploads/         # Local attachment storage
└── main.py          # Application factory and router registration
```

Routes handle HTTP concerns, services apply authorization and business rules, and repositories contain database access. This separation keeps features small and easier to test.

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
| Containers | Docker and Docker Compose |
| Tests | Pytest and FastAPI TestClient |

## Core data model

| Model | Purpose |
| --- | --- |
| User | Account credentials and identity. |
| Organization | A workspace owned by a user. |
| OrganizationMember | Membership and role record linking users to organizations. |
| Project | A project inside an organization. |
| Task | A unit of work inside a project, with status, priority, due date, creator, and optional assignee. |
| Comment | A message attached to a task. |
| Attachment | Metadata for a task file stored locally. |

Creating an organization automatically creates an `owner` membership for its creator. A user must belong to an organization to view its projects, tasks, comments, or attachments.

## Authentication and authorization

Passwords are never stored directly. They are hashed with Argon2 before persistence. Login produces two JWTs:

- An access token for protected API requests.
- A refresh token for obtaining a new token pair.

Pass the access token in the `Authorization` header:

```text
Authorization: Bearer <access-token>
```

Organization owners can update or delete their organizations and projects. Organization members can access the workspace’s projects and tasks. A task can be changed or deleted by its creator or the organization owner. All file downloads check task access first.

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

### Organizations

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/organizations` | List the current user’s organizations. |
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

### Comments, attachments, and search

| Method | Endpoint | Description |
| --- | --- | --- |
| GET/POST | `/tasks/{task_id}/comments` | List or create task comments. |
| POST | `/tasks/{task_id}/attachments` | Upload a multipart file using the `file` field. |
| GET | `/attachments/{attachment_id}` | Download an accessible attachment. |
| GET | `/search/projects?q=...` | Search accessible project titles. |
| GET | `/search/tasks?q=...` | Search accessible task titles. |

## Deployment environment

The default Compose configuration runs the API and PostgreSQL with persistent Docker volumes:

- `postgres_data` persists database records.
- `uploads_data` persists uploaded files.

Before a real deployment, copy `.env.example` to `.env` and replace `SECRET_KEY` with a long, unique random value.

```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose exec -T api alembic upgrade head
```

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

The initial migration is located in `alembic/versions/`. Apply outstanding migrations in the deployment container with:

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
- Organization, project, task, and comment CRUD workflows
- Authorization boundaries between users
- Attachment upload and download
- Case-insensitive project and task search

## Scope intentionally excluded

To keep ProjectHub a focused learning project, it does not include background workers, message queues, microservices, AI integrations, GraphQL, WebSockets, payments, email, external identity providers, or cloud file storage.

Redis caching is intentionally deferred as an optional future phase.
