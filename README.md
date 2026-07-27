# ProjectHub

A learning-focused project management API built with FastAPI, SQLAlchemy, and PostgreSQL.

## Deployment environment

The default Compose file is the long-lived deployment environment. Its PostgreSQL data is stored in the `postgres_data` Docker volume.

```powershell
docker compose up --build -d
```

Open `http://localhost:8000/docs` for the API documentation. You may copy `.env.example` to `.env` to override the default settings.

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
