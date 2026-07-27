from pathlib import Path
from typing import Protocol
from uuid import uuid4

from fastapi import UploadFile


class AttachmentStorage(Protocol):
    def save(self, upload: UploadFile) -> tuple[str, str]: ...

    def delete(self, filepath: str) -> None: ...

    def resolve(self, filepath: str) -> Path: ...


class LocalAttachmentStorage:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def save(self, upload: UploadFile) -> tuple[str, str]:
        filename = Path(upload.filename or "upload").name
        filepath = f"{uuid4().hex}_{filename}"
        path = self.resolve(filepath)
        self.directory.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as destination:
            while chunk := upload.file.read(1024 * 1024):
                destination.write(chunk)
        return filename, filepath

    def delete(self, filepath: str) -> None:
        self.resolve(filepath).unlink(missing_ok=True)

    def resolve(self, filepath: str) -> Path:
        return self.directory / Path(filepath).name
