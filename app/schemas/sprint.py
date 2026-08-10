from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class SprintPlanTaskInput(BaseModel):
    task_id: UUID
    reason: str = Field(min_length=1, max_length=2000)


class SprintPlanTaskResponse(SprintPlanTaskInput):
    id: UUID
    position: int


class SprintPlanUpdate(BaseModel):
    goal: str | None = Field(default=None, min_length=1, max_length=5000)
    summary: str | None = Field(default=None, min_length=1, max_length=10000)
    risks: list[str] | None = Field(default=None, max_length=50)
    recommended_tasks: list[SprintPlanTaskInput] | None = None
    deferred_tasks: list[SprintPlanTaskInput] | None = None
    max_tasks_per_assignee: int | None = Field(default=None, ge=1, le=100)

    @model_validator(mode="after")
    def recommended_and_deferred_tasks_do_not_overlap(self) -> "SprintPlanUpdate":
        if self.recommended_tasks is None or self.deferred_tasks is None:
            return self

        recommended_ids = {task.task_id for task in self.recommended_tasks}
        deferred_ids = {task.task_id for task in self.deferred_tasks}
        if recommended_ids & deferred_ids:
            raise ValueError("Recommended and deferred tasks must not overlap")
        if len(recommended_ids) != len(self.recommended_tasks):
            raise ValueError("Recommended tasks must not contain duplicates")
        if len(deferred_ids) != len(self.deferred_tasks):
            raise ValueError("Deferred tasks must not contain duplicates")
        return self


class SprintPlanGenerateRequest(BaseModel):
    max_tasks_per_assignee: int = Field(default=5, ge=1, le=100)


class SprintPlanResponse(BaseModel):
    id: UUID
    project_id: UUID
    created_by: UUID
    goal: str
    summary: str
    risks: list[str]
    status: Literal["draft", "accepted", "rejected"]
    max_tasks_per_assignee: int
    recommended_tasks: list[SprintPlanTaskResponse]
    deferred_tasks: list[SprintPlanTaskResponse]
    created_at: datetime
    updated_at: datetime


class SprintTaskResponse(BaseModel):
    id: UUID
    task_id: UUID


class SprintResponse(BaseModel):
    id: UUID
    project_id: UUID
    source_plan_id: UUID
    goal: str
    start_date: date
    end_date: date
    status: Literal["active", "completed"]
    tasks: list[SprintTaskResponse]
    created_at: datetime
    updated_at: datetime
