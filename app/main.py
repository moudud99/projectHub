from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.api.attachments import attachment_router
from app.api.attachments import task_router as attachment_task_router
from app.api.auth import router as auth_router
from app.api.comments import router as comments_router
from app.api.organizations import router as organizations_router
from app.api.projects import router as projects_router
from app.api.search import router as search_router
from app.api.sprint_plans import plan_router as sprint_plan_router
from app.api.sprint_plans import project_router as project_sprint_plan_router
from app.api.task_assignments import router as task_assignments_router
from app.api.tasks import router as tasks_router
from app.api.users import router as users_router
from app.core.config import settings
from app.db.session import engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Verify the database connection while the application starts."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    yield
    engine.dispose()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(auth_router)
app.include_router(attachment_task_router)
app.include_router(attachment_router)
app.include_router(organizations_router)
app.include_router(projects_router)
app.include_router(tasks_router)
app.include_router(task_assignments_router)
app.include_router(comments_router)
app.include_router(search_router)
app.include_router(project_sprint_plan_router)
app.include_router(sprint_plan_router)
app.include_router(users_router)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Report that the API process is available."""
    return {"status": "ok"}
