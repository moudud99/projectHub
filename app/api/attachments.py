from uuid import UUID

from fastapi import APIRouter, File, UploadFile, status
from fastapi.responses import FileResponse

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.attachment import AttachmentResponse
from app.services.attachment import AttachmentService


task_router = APIRouter(prefix="/tasks/{task_id}/attachments", tags=["attachments"])
attachment_router = APIRouter(prefix="/attachments", tags=["attachments"])


@task_router.post("", response_model=AttachmentResponse, status_code=status.HTTP_201_CREATED)
def upload_attachment(
    task_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
    file: UploadFile = File(...),
) -> AttachmentResponse:
    return AttachmentService(db, current_user).upload(task_id, file)


@attachment_router.get("/{attachment_id}")
def download_attachment(attachment_id: UUID, db: DatabaseSession, current_user: CurrentUser) -> FileResponse:
    attachment, path = AttachmentService(db, current_user).get_download(attachment_id)
    return FileResponse(path=path, filename=attachment.filename)
