from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.models.attachment import Attachment
from app.models.user import User
from app.repositories.core import CoreRepository
from app.services.core import CoreService


UPLOADS_DIRECTORY = Path(__file__).resolve().parent.parent / "uploads"


class AttachmentService:
    def __init__(self, db: Session, user: User) -> None:
        self.db = db
        self.user = user
        self.repository = CoreRepository(db)
        self.core = CoreService(db, user)

    def upload(self, task_id: UUID, upload: UploadFile) -> Attachment:
        self.core.get_task(task_id)
        original_filename = Path(upload.filename or "upload").name
        stored_filename = f"{uuid4().hex}_{original_filename}"
        storage_path = UPLOADS_DIRECTORY / stored_filename
        UPLOADS_DIRECTORY.mkdir(parents=True, exist_ok=True)

        try:
            with storage_path.open("wb") as destination:
                while chunk := upload.file.read(1024 * 1024):
                    destination.write(chunk)
        except OSError as error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to store attachment"
            ) from error
        finally:
            upload.file.close()

        attachment = Attachment(task_id=task_id, filename=original_filename, filepath=stored_filename)
        return self.repository.save(attachment)  # type: ignore[return-value]

    def get_download(self, attachment_id: UUID) -> tuple[Attachment, Path]:
        attachment = self.repository.get_attachment(attachment_id)
        if attachment is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
        self.core.get_task(attachment.task_id)

        storage_path = UPLOADS_DIRECTORY / attachment.filepath
        if not storage_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file not found")
        return attachment, storage_path
