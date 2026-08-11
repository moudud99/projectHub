from uuid import UUID

from fastapi import APIRouter, status

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.task_assignment import TaskAssignmentRunResponse
from app.services.task_assignment import TaskAssignmentService

router = APIRouter(prefix="/tasks/{task_id}/assignment", tags=["task-assignment"])


@router.post("", response_model=TaskAssignmentRunResponse, status_code=status.HTTP_202_ACCEPTED)
def request_task_assignment(
    task_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> TaskAssignmentRunResponse:
    return TaskAssignmentService(db, current_user).request_assignment(task_id)


@router.get("", response_model=TaskAssignmentRunResponse)
def get_task_assignment(
    task_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> TaskAssignmentRunResponse:
    return TaskAssignmentService(db, current_user).get_latest_assignment(task_id)
