from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import ClassVar
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.project import Project
from app.models.sprint import Sprint, SprintPlan, SprintPlanTask, SprintTask
from app.models.task import Task
from app.models.user import User
from app.repositories.core import CoreRepository
from app.schemas.sprint import (
    SprintPlanGenerateRequest,
    SprintPlanResponse,
    SprintPlanTaskInput,
    SprintPlanTaskResponse,
    SprintPlanUpdate,
    SprintResponse,
    SprintTaskResponse,
)
from app.services.ollama import OllamaClient, OllamaUnavailableError
from app.services.sprint_planning_log import get_sprint_planning_logger
from app.services.sprint_plan_prompt import SprintPlanPromptBuilder
from app.services.sprint_plan_validator import (
    InvalidSprintPlanResponseError,
    SprintPlanResponseValidator,
)


class SprintPlanningService:
    _UNFINISHED_TASK_STATUSES: ClassVar[set[str]] = {"todo", "in_progress"}
    _MAX_LOGGED_RESPONSE_CHARS: ClassVar[int] = 20_000

    def __init__(self, db: Session, user: User) -> None:
        self.db = db
        self.user = user
        self.repository = CoreRepository(db)

    def list_plans(self, project_id: UUID) -> list[SprintPlanResponse]:
        self._require_project_member(project_id)
        statement = (
            select(SprintPlan)
            .where(SprintPlan.project_id == project_id)
            .options(selectinload(SprintPlan.tasks))
            .order_by(SprintPlan.created_at.desc())
        )
        return [self._plan_response(plan) for plan in self.db.scalars(statement)]

    def generate_plan(
        self, project_id: UUID, data: SprintPlanGenerateRequest
    ) -> SprintPlanResponse:
        project = self._require_project_member(project_id)
        tasks = self._project_unfinished_tasks(project_id)
        prompt = SprintPlanPromptBuilder().build(project, tasks, data.max_tasks_per_assignee)

        try:
            content = OllamaClient().generate_structured(
                prompt, SprintPlanResponseValidator.response_schema()
            )
        except OllamaUnavailableError as error:
            get_sprint_planning_logger().warning(
                "Ollama request failed project_id=%s user_id=%s error=%s",
                project_id,
                self.user.id,
                error,
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Sprint planning is temporarily unavailable",
            ) from error

        logged_content = content[: self._MAX_LOGGED_RESPONSE_CHARS]
        if len(content) > self._MAX_LOGGED_RESPONSE_CHARS:
            logged_content += "\n[response truncated]"
        get_sprint_planning_logger().info(
            "Ollama response project_id=%s user_id=%s response=%s",
            project_id,
            self.user.id,
            logged_content,
        )

        try:
            generated_plan = SprintPlanResponseValidator().validate(
                content, tasks, data.max_tasks_per_assignee
            )
        except InvalidSprintPlanResponseError as error:
            get_sprint_planning_logger().warning(
                "Ollama response validation failed project_id=%s user_id=%s error=%s",
                project_id,
                self.user.id,
                error,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Sprint planning returned an invalid proposal",
            ) from error

        plan = SprintPlan(
            project_id=project.id,
            created_by=self.user.id,
            goal=generated_plan.goal,
            summary=generated_plan.summary,
            risks=generated_plan.risks,
            max_tasks_per_assignee=data.max_tasks_per_assignee,
        )
        self.db.add(plan)
        self._replace_plan_tasks(
            plan, generated_plan.recommended_tasks, generated_plan.deferred_tasks
        )
        self.db.commit()
        return self.get_plan(plan.id)

    def get_plan(self, plan_id: UUID) -> SprintPlanResponse:
        plan = self._plan(plan_id)
        self._require_project_member(plan.project_id)
        return self._plan_response(plan)

    def update_plan(self, plan_id: UUID, data: SprintPlanUpdate) -> SprintPlanResponse:
        plan = self._plan(plan_id)
        self._require_project_member(plan.project_id)
        self._require_draft(plan)

        changes = data.model_dump(exclude_unset=True, exclude={"recommended_tasks", "deferred_tasks"})
        for field, value in changes.items():
            setattr(plan, field, value)

        if data.recommended_tasks is not None or data.deferred_tasks is not None:
            recommended_tasks = (
                data.recommended_tasks
                if data.recommended_tasks is not None
                else self._task_inputs(plan, "recommended")
            )
            deferred_tasks = (
                data.deferred_tasks
                if data.deferred_tasks is not None
                else self._task_inputs(plan, "deferred")
            )
            self._replace_plan_tasks(plan, recommended_tasks, deferred_tasks)
        elif "max_tasks_per_assignee" in changes:
            self._validate_recommended_task_capacity(
                plan.project_id,
                [task.task_id for task in plan.tasks if task.disposition == "recommended"],
                plan.max_tasks_per_assignee,
            )

        self.db.commit()
        return self.get_plan(plan.id)

    def reject_plan(self, plan_id: UUID) -> SprintPlanResponse:
        plan = self._plan(plan_id)
        self._require_project_member(plan.project_id)
        self._require_draft(plan)
        plan.status = "rejected"
        self.db.commit()
        return self.get_plan(plan.id)

    def accept_plan(self, plan_id: UUID) -> SprintResponse:
        plan = self._plan(plan_id, lock=True)
        self._require_project_member(plan.project_id)
        self._require_draft(plan)

        recommended_task_ids = [
            task.task_id for task in plan.tasks if task.disposition == "recommended"
        ]
        valid_tasks = self._unfinished_project_tasks(plan.project_id, recommended_task_ids)
        valid_task_ids = {task.id for task in valid_tasks}
        selected_task_ids = [task_id for task_id in recommended_task_ids if task_id in valid_task_ids]
        if not selected_task_ids:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No recommended tasks are still available for this sprint",
            )

        active_sprints = self.db.scalars(
            select(Sprint).where(Sprint.project_id == plan.project_id, Sprint.status == "active")
        )
        for sprint in active_sprints:
            sprint.status = "completed"

        start_date = datetime.now(UTC).date()
        sprint = Sprint(
            project_id=plan.project_id,
            source_plan_id=plan.id,
            goal=plan.goal,
            start_date=start_date,
            end_date=start_date + timedelta(days=13),
            status="active",
        )
        self.db.add(sprint)
        self.db.flush()
        self.db.add_all(SprintTask(sprint_id=sprint.id, task_id=task_id) for task_id in selected_task_ids)
        plan.status = "accepted"
        self.db.commit()
        return self._sprint_response(sprint)

    def _replace_plan_tasks(
        self,
        plan: SprintPlan,
        recommended_tasks: list[SprintPlanTaskInput],
        deferred_tasks: list[SprintPlanTaskInput],
    ) -> None:
        all_tasks = [*recommended_tasks, *deferred_tasks]
        task_ids = [task.task_id for task in all_tasks]
        if len(set(task_ids)) != len(task_ids):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Recommended and deferred tasks must not contain duplicates",
            )

        self._validate_editable_tasks(plan.project_id, task_ids)
        self._validate_recommended_task_capacity(
            plan.project_id,
            [task.task_id for task in recommended_tasks],
            plan.max_tasks_per_assignee,
        )

        plan.tasks.clear()
        self.db.flush()
        plan.tasks.extend(
            SprintPlanTask(
                task_id=task.task_id,
                disposition="recommended",
                position=position,
                reason=task.reason,
            )
            for position, task in enumerate(recommended_tasks)
        )
        plan.tasks.extend(
            SprintPlanTask(
                task_id=task.task_id,
                disposition="deferred",
                position=position,
                reason=task.reason,
            )
            for position, task in enumerate(deferred_tasks)
        )

    def _validate_editable_tasks(self, project_id: UUID, task_ids: list[UUID]) -> None:
        if not task_ids:
            return
        tasks = self._unfinished_project_tasks(project_id, task_ids)
        if {task.id for task in tasks} != set(task_ids):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Plan tasks must be unfinished tasks from this project",
            )

    def _validate_recommended_task_capacity(
        self, project_id: UUID, task_ids: list[UUID], capacity: int
    ) -> None:
        tasks = self._unfinished_project_tasks(project_id, task_ids)
        assignee_counts = Counter(task.assignee_id for task in tasks if task.assignee_id is not None)
        if any(count > capacity for count in assignee_counts.values()):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Recommended tasks exceed the per-assignee capacity",
            )

    def _unfinished_project_tasks(self, project_id: UUID, task_ids: list[UUID]) -> list[Task]:
        if not task_ids:
            return []
        statement = select(Task).where(
            Task.project_id == project_id,
            Task.id.in_(task_ids),
            Task.status.in_(self._UNFINISHED_TASK_STATUSES),
        )
        return list(self.db.scalars(statement))

    def _project_unfinished_tasks(self, project_id: UUID) -> list[Task]:
        statement = select(Task).where(
            Task.project_id == project_id, Task.status.in_(self._UNFINISHED_TASK_STATUSES)
        )
        return list(self.db.scalars(statement))

    @staticmethod
    def _task_inputs(plan: SprintPlan, disposition: str) -> list[SprintPlanTaskInput]:
        return [
            SprintPlanTaskInput(task_id=task.task_id, reason=task.reason)
            for task in plan.tasks
            if task.disposition == disposition
        ]

    def _plan(self, plan_id: UUID, *, lock: bool = False) -> SprintPlan:
        statement = (
            select(SprintPlan)
            .where(SprintPlan.id == plan_id)
            .options(selectinload(SprintPlan.tasks))
        )
        if lock:
            statement = statement.with_for_update()
        plan = self.db.scalar(statement)
        if plan is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sprint plan not found")
        return plan

    def _require_project_member(self, project_id: UUID) -> Project:
        project = self.db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        if not self.repository.is_member(project.organization_id, self.user.id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return project

    @staticmethod
    def _require_draft(plan: SprintPlan) -> None:
        if plan.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only draft sprint plans can be changed",
            )

    @staticmethod
    def _plan_response(plan: SprintPlan) -> SprintPlanResponse:
        def task_response(task: SprintPlanTask) -> SprintPlanTaskResponse:
            return SprintPlanTaskResponse(
                id=task.id,
                task_id=task.task_id,
                position=task.position,
                reason=task.reason,
            )

        return SprintPlanResponse(
            id=plan.id,
            project_id=plan.project_id,
            created_by=plan.created_by,
            goal=plan.goal,
            summary=plan.summary,
            risks=plan.risks,
            status=plan.status,
            max_tasks_per_assignee=plan.max_tasks_per_assignee,
            recommended_tasks=[
                task_response(task) for task in plan.tasks if task.disposition == "recommended"
            ],
            deferred_tasks=[
                task_response(task) for task in plan.tasks if task.disposition == "deferred"
            ],
            created_at=plan.created_at,
            updated_at=plan.updated_at,
        )

    @staticmethod
    def _sprint_response(sprint: Sprint) -> SprintResponse:
        return SprintResponse(
            id=sprint.id,
            project_id=sprint.project_id,
            source_plan_id=sprint.source_plan_id,
            goal=sprint.goal,
            start_date=sprint.start_date,
            end_date=sprint.end_date,
            status=sprint.status,
            tasks=[SprintTaskResponse(id=task.id, task_id=task.task_id) for task in sprint.tasks],
            created_at=sprint.created_at,
            updated_at=sprint.updated_at,
        )
