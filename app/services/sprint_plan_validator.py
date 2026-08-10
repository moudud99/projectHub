from collections import Counter
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from app.models.task import Task
from app.schemas.sprint import SprintPlanTaskInput


class InvalidSprintPlanResponseError(Exception):
    """Raised when a model response does not satisfy sprint planning rules."""


class GeneratedSprintPlan(BaseModel):
    goal: str = Field(min_length=1, max_length=5000)
    summary: str = Field(min_length=1, max_length=10000)
    risks: list[str] = Field(max_length=50)
    recommended_tasks: list[SprintPlanTaskInput]
    deferred_tasks: list[SprintPlanTaskInput]

    @model_validator(mode="after")
    def tasks_do_not_overlap_or_repeat(self) -> "GeneratedSprintPlan":
        recommended_ids = [task.task_id for task in self.recommended_tasks]
        deferred_ids = [task.task_id for task in self.deferred_tasks]
        if len(set(recommended_ids)) != len(recommended_ids):
            raise ValueError("Recommended tasks must not contain duplicates")
        if len(set(deferred_ids)) != len(deferred_ids):
            raise ValueError("Deferred tasks must not contain duplicates")
        if set(recommended_ids) & set(deferred_ids):
            raise ValueError("Recommended and deferred tasks must not overlap")
        return self


class SprintPlanResponseValidator:
    @staticmethod
    def response_schema() -> dict[str, Any]:
        task = {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["task_id", "reason"],
        }
        return {
            "type": "object",
            "properties": {
                "goal": {"type": "string"},
                "summary": {"type": "string"},
                "risks": {"type": "array", "items": {"type": "string"}},
                "recommended_tasks": {"type": "array", "items": task},
                "deferred_tasks": {"type": "array", "items": task},
            },
            "required": ["goal", "summary", "risks", "recommended_tasks", "deferred_tasks"],
        }

    def validate(
        self,
        response_content: str,
        available_tasks: list[Task],
        max_tasks_per_assignee: int,
    ) -> GeneratedSprintPlan:
        try:
            plan = GeneratedSprintPlan.model_validate_json(response_content)
        except ValidationError as error:
            raise InvalidSprintPlanResponseError("Ollama returned invalid sprint-plan JSON") from error

        task_by_id = {task.id: task for task in available_tasks}
        selected_task_ids = {
            task.task_id for task in [*plan.recommended_tasks, *plan.deferred_tasks]
        }
        if not selected_task_ids.issubset(task_by_id):
            raise InvalidSprintPlanResponseError("Ollama selected tasks outside the planning context")

        assignee_counts = Counter(
            task_by_id[task.task_id].assignee_id
            for task in plan.recommended_tasks
            if task_by_id[task.task_id].assignee_id is not None
        )
        if any(count > max_tasks_per_assignee for count in assignee_counts.values()):
            raise InvalidSprintPlanResponseError("Ollama exceeded the per-assignee task capacity")
        return plan
