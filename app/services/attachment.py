from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.attachment import Attachment
from app.models.user import User
from app.repositories.core import CoreRepository
from app.services.core import CoreService
from app.services.storage import AttachmentStorage, LocalAttachmentStorage


UPLOADS_DIRECTORY = Path(__file__).resolve().parent.parent / "uploads"


class AttachmentService:
    def __init__(self, db: Session, user: User, storage: AttachmentStorage | None = None) -> None:
        self.db = db
        self.user = user
        self.repository = CoreRepository(db)
        self.core = CoreService(db, user)
        self.storage = storage or LocalAttachmentStorage(UPLOADS_DIRECTORY)

    def upload(self, task_id: UUID, upload: UploadFile) -> Attachment:
        self.core.get_task(task_id)
        try:
            original_filename, stored_filename = self.storage.save(upload)
        except OSError as error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to store attachment"
            ) from error
        finally:
            upload.file.close()

        attachment = Attachment(task_id=task_id, filename=original_filename, filepath=stored_filename)
        try:
            return self.repository.save(attachment)
        except SQLAlchemyError as error:
            self.db.rollback()
            self.storage.delete(stored_filename)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to save attachment metadata"
            ) from error

    def get_download(self, attachment_id: UUID) -> tuple[Attachment, Path]:
        attachment = self.repository.get_attachment(attachment_id)
        if attachment is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
        self.core.get_task(attachment.task_id)

        storage_path = self.storage.resolve(attachment.filepath)
        if not storage_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file not found")
        return attachment, storage_path
