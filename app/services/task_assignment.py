import hashlib
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.organization import OrganizationMember
from app.models.project import Project
from app.models.task import Task
from app.models.task_assignment import TaskAssignmentRun
from app.models.user import User
from app.schemas.auth import UserResponse
from app.schemas.task_assignment import TaskAssignmentRunResponse

ACTIVE_RUN_STATUSES = ("queued", "running")
ASSIGNABLE_TASK_STATUSES = ("todo", "in_progress")


def task_input_hash(task: Task) -> str:
    content = f"{task.title}\0{task.description or ''}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class TaskAssignmentService:
    def __init__(self, db: Session, user: User) -> None:
        self.db = db
        self.user = user

    def request_assignment(self, task_id: UUID) -> TaskAssignmentRunResponse:
        task = self.db.scalar(select(Task).where(Task.id == task_id).with_for_update())
        if task is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found",
            )
        self._require_task_access(task)
        if task.assignee_id is not None:
            self._conflict("task_already_assigned", "Task already has an assignee")
        if task.status not in ASSIGNABLE_TASK_STATUSES:
            self._conflict(
                "task_not_assignable",
                "Only todo or in-progress tasks can be assigned automatically",
            )

        active_run = self._active_run(task.id)
        if active_run is not None:
            self.db.commit()
            return self._response(self._run(active_run.id))

        run = TaskAssignmentRun(
            task_id=task.id,
            requested_by_id=self.user.id,
            status="queued",
            input_hash=task_input_hash(task),
        )
        self.db.add(run)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            active_run = self._active_run(task.id)
            if active_run is None:
                raise
            return self._response(active_run)
        return self._response(self._run(run.id))

    def get_latest_assignment(self, task_id: UUID) -> TaskAssignmentRunResponse:
        task = self.db.get(Task, task_id)
        if task is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found",
            )
        self._require_task_access(task)
        run = self.db.scalar(
            select(TaskAssignmentRun)
            .where(TaskAssignmentRun.task_id == task.id)
            .options(joinedload(TaskAssignmentRun.selected_user))
            .order_by(TaskAssignmentRun.created_at.desc(), TaskAssignmentRun.id.desc())
            .limit(1)
        )
        if run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task assignment has not been requested",
            )
        return self._response(run)

    def _active_run(self, task_id: UUID) -> TaskAssignmentRun | None:
        return self.db.scalar(
            select(TaskAssignmentRun)
            .where(
                TaskAssignmentRun.task_id == task_id,
                TaskAssignmentRun.status.in_(ACTIVE_RUN_STATUSES),
            )
            .options(joinedload(TaskAssignmentRun.selected_user))
            .order_by(TaskAssignmentRun.created_at.desc(), TaskAssignmentRun.id.desc())
            .limit(1)
        )

    def _run(self, run_id: UUID) -> TaskAssignmentRun:
        run = self.db.scalar(
            select(TaskAssignmentRun)
            .where(TaskAssignmentRun.id == run_id)
            .options(joinedload(TaskAssignmentRun.selected_user))
        )
        if run is None:  # pragma: no cover - protected by the transaction that created it
            raise RuntimeError("Created assignment run could not be loaded")
        return run

    def _require_task_access(self, task: Task) -> None:
        organization_id = self.db.scalar(
            select(Project.organization_id).where(Project.id == task.project_id)
        )
        if organization_id is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )
        membership = self.db.scalar(
            select(OrganizationMember.id).where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.user_id == self.user.id,
            )
        )
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )

    @staticmethod
    def _response(run: TaskAssignmentRun) -> TaskAssignmentRunResponse:
        selected_assignee = (
            UserResponse.model_validate(run.selected_user)
            if run.selected_user is not None
            else None
        )
        return TaskAssignmentRunResponse(
            id=run.id,
            task_id=run.task_id,
            status=run.status,
            reason_code=run.reason_code,
            selected_assignee=selected_assignee,
            explanation=run.explanation,
            error_category=run.error_category,
            attempt_count=run.attempt_count,
            created_at=run.created_at,
            updated_at=run.updated_at,
            completed_at=run.completed_at,
        )

    @staticmethod
    def _conflict(code: str, message: str) -> None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": code, "message": message},
        )
