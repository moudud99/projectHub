from uuid import UUID

from fastapi import APIRouter, status

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.comment import CommentCreate, CommentResponse
from app.services.core import CoreService


router = APIRouter(prefix="/tasks/{task_id}/comments", tags=["comments"])


@router.get("", response_model=list[CommentResponse])
def list_comments(task_id: UUID, db: DatabaseSession, current_user: CurrentUser) -> list[CommentResponse]:
    return CoreService(db, current_user).list_comments(task_id)


@router.post("", response_model=CommentResponse, status_code=status.HTTP_201_CREATED)
def create_comment(
    task_id: UUID, data: CommentCreate, db: DatabaseSession, current_user: CurrentUser
) -> CommentResponse:
    return CoreService(db, current_user).create_comment(task_id, data)
