from fastapi import APIRouter, Query

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.project import ProjectResponse
from app.schemas.task import TaskResponse
from app.services.core import CoreService


router = APIRouter(prefix="/search", tags=["search"])


@router.get("/projects", response_model=list[ProjectResponse])
def search_projects(
    db: DatabaseSession, current_user: CurrentUser, q: str = Query(min_length=1, max_length=200)
) -> list[ProjectResponse]:
    return CoreService(db, current_user).search_projects(q)


@router.get("/tasks", response_model=list[TaskResponse])
def search_tasks(
    db: DatabaseSession, current_user: CurrentUser, q: str = Query(min_length=1, max_length=200)
) -> list[TaskResponse]:
    return CoreService(db, current_user).search_tasks(q)

@router.get("/user/task_status", response_model=list[TaskResponse])
def search_tasks_by_status(
    db:DatabaseSession, current_user: CurrentUser, q: str = Query(min_length=1, max_length=200)
) -> list[TaskResponse]:
    return CoreService(db, current_user).search_tasks_by_status(q)
