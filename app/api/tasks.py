from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.task import TaskCreate, TaskResponse, TaskUpdate
from app.services.core import CoreService


router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskResponse])
def list_tasks(
    db: DatabaseSession, current_user: CurrentUser, project_id: UUID | None = Query(default=None)
) -> list[TaskResponse]:
    return CoreService(db, current_user).list_tasks(project_id)


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(data: TaskCreate, db: DatabaseSession, current_user: CurrentUser) -> TaskResponse:
    return CoreService(db, current_user).create_task(data)


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(task_id: UUID, db: DatabaseSession, current_user: CurrentUser) -> TaskResponse:
    return CoreService(db, current_user).get_task(task_id)


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(task_id: UUID, data: TaskUpdate, db: DatabaseSession, current_user: CurrentUser) -> TaskResponse:
    return CoreService(db, current_user).update_task(task_id, data)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: UUID, db: DatabaseSession, current_user: CurrentUser) -> Response:
    CoreService(db, current_user).delete_task(task_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
