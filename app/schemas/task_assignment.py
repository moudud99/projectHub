from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.auth import UserResponse

AssignmentStatus = Literal[
    "queued",
    "running",
    "assigned",
    "no_match",
    "failed",
    "superseded",
]


class TaskAssignmentRunResponse(BaseModel):
    id: UUID
    task_id: UUID
    status: AssignmentStatus
    reason_code: str | None
    selected_assignee: UserResponse | None
    explanation: str | None
    error_category: str | None
    attempt_count: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
