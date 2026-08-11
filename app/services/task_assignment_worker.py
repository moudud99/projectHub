import socket
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from time import perf_counter
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.models.organization import Organization, OrganizationMember
from app.models.project import Project
from app.models.task import Task
from app.models.task_assignment import TaskAssignmentRun
from app.models.user import User, UserSkill
from app.services.ollama import OllamaClient, OllamaUnavailableError
from app.services.task_assignment import ASSIGNABLE_TASK_STATUSES, task_input_hash
from app.services.task_assignment_log import log_ollama_failure, log_ollama_response
from app.services.task_assignment_prompt import TaskAssignmentPromptBuilder
from app.services.task_assignment_skills import normalized_unique_skills
from app.services.task_assignment_validator import (
    InvalidTaskAssignmentResponseError,
    RequiredSkillsAnalysis,
    SkillMatchAnalysis,
    TaskAssignmentResponseValidator,
)

_ACTIVE_WORK_STATUSES = ("todo", "in_progress")
_RETRY_DELAYS_SECONDS = (30, 120, 600)


class TaskAssignmentWorker:
    """Claim and process durable task-assignment jobs from PostgreSQL."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        ollama_client_factory: Callable[[], OllamaClient] = OllamaClient,
    ) -> None:
        self.session_factory = session_factory
        self.ollama_client_factory = ollama_client_factory

    def run_once(self, worker_id: str | None = None) -> bool:
        identity = worker_id or socket.gethostname()
        run_id = self._claim_next(identity)
        if run_id is None:
            return False
        self._process(run_id, identity)
        return True

    def _claim_next(self, worker_id: str) -> UUID | None:
        now = datetime.now(UTC)
        with self.session_factory() as db:
            run = db.scalar(
                select(TaskAssignmentRun)
                .where(
                    or_(
                        and_(
                            TaskAssignmentRun.status == "queued",
                            TaskAssignmentRun.available_at <= now,
                        ),
                        and_(
                            TaskAssignmentRun.status == "running",
                            TaskAssignmentRun.lease_expires_at.is_not(None),
                            TaskAssignmentRun.lease_expires_at <= now,
                        ),
                    )
                )
                .order_by(TaskAssignmentRun.available_at, TaskAssignmentRun.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if run is None:
                return None

            if run.attempt_count >= settings.assignment_worker_max_attempts:
                run.status = "failed"
                run.reason_code = "worker_lease_expired"
                run.error_category = "worker_error"
                run.error_detail = "The worker lease expired after the final allowed attempt."
                run.explanation = "Automatic assignment failed after all retry attempts."
                run.model = settings.ollama_model
                run.completed_at = now
                run.lease_expires_at = None
                run.worker_id = None
                db.commit()
                return run.id

            minimum_lease = int(settings.ollama_timeout_seconds * 2) + 60
            lease_seconds = max(settings.assignment_worker_lease_seconds, minimum_lease)
            run.status = "running"
            run.attempt_count += 1
            run.model = settings.ollama_model
            run.worker_id = worker_id
            run.lease_expires_at = now + timedelta(seconds=lease_seconds)
            run.reason_code = None
            run.error_category = None
            run.error_detail = None
            db.commit()
            return run.id

    def _process(self, run_id: UUID, worker_id: str) -> None:
        context = self._load_context(run_id, worker_id)
        if context is None:
            return
        task_id, title, description, organization_id, attempt = context

        validator = TaskAssignmentResponseValidator()
        prompt_builder = TaskAssignmentPromptBuilder()
        client = self.ollama_client_factory()

        try:
            required = self._extract_required_skills(
                client=client,
                validator=validator,
                prompt=prompt_builder.build_required_skills(title, description),
                run_id=run_id,
                task_id=task_id,
                attempt=attempt,
                sensitive_values=(title, description or ""),
            )
            if required.specialized_skills_required:
                vocabulary = self._organization_skill_vocabulary(organization_id)
                if vocabulary:
                    matching = self._match_skills(
                        client=client,
                        validator=validator,
                        prompt=prompt_builder.build_skill_match(
                            required.required_skills, vocabulary
                        ),
                        required_skills=required.required_skills,
                        available_skills=vocabulary,
                        run_id=run_id,
                        task_id=task_id,
                        attempt=attempt,
                    )
                else:
                    matching = SkillMatchAnalysis(
                        matched_skills=[],
                        unmatched_required_skills=required.required_skills,
                    )
            else:
                matching = SkillMatchAnalysis(
                    matched_skills=[], unmatched_required_skills=[]
                )
        except OllamaUnavailableError as error:
            self._retry_or_fail(
                run_id,
                worker_id,
                getattr(error, "error_category", "model_unavailable"),
                str(error),
            )
            return
        except InvalidTaskAssignmentResponseError as error:
            self._retry_or_fail(run_id, worker_id, "invalid_model_response", str(error))
            return
        except Exception as error:  # noqa: BLE001  # pragma: no cover - worker boundary
            self._retry_or_fail(run_id, worker_id, "worker_error", str(error))
            return

        try:
            self._select_and_assign(run_id, worker_id, required, matching)
        except Exception as error:  # noqa: BLE001  # pragma: no cover - worker boundary
            self._retry_or_fail(run_id, worker_id, "worker_error", str(error))

    def _load_context(
        self, run_id: UUID, worker_id: str
    ) -> tuple[UUID, str, str | None, UUID, int] | None:
        with self.session_factory() as db:
            organization_id, task, run = self._lock_organization_task_run(db, run_id)
            if organization_id is None or task is None or run is None:
                return None
            if run.status != "running" or run.worker_id != worker_id:
                return None
            if task.assignee_id is not None:
                self._finish_superseded(run, "task_already_assigned")
                db.commit()
                return None
            if task.status not in ASSIGNABLE_TASK_STATUSES:
                self._finish_superseded(run, "task_not_assignable")
                db.commit()
                return None
            current_hash = task_input_hash(task)
            if current_hash != run.input_hash:
                self._requeue_changed_task(run, current_hash)
                db.commit()
                return None
            return (
                task.id,
                task.title,
                task.description,
                organization_id,
                run.attempt_count,
            )

    def _extract_required_skills(
        self,
        *,
        client: OllamaClient,
        validator: TaskAssignmentResponseValidator,
        prompt: str,
        run_id: UUID,
        task_id: UUID,
        attempt: int,
        sensitive_values: tuple[str, ...],
    ) -> RequiredSkillsAnalysis:
        started = perf_counter()
        try:
            content = client.generate_structured(prompt, validator.required_skills_schema())
        except OllamaUnavailableError as error:
            log_ollama_failure(
                run_id=run_id,
                task_id=task_id,
                stage="required_skill_extraction",
                model=settings.ollama_model,
                attempt=attempt,
                duration_ms=(perf_counter() - started) * 1000,
                error_category=getattr(error, "error_category", "model_unavailable"),
                http_status=getattr(error, "status_code", None),
                response_content=getattr(error, "response_content", None),
                sensitive_values=sensitive_values,
            )
            raise
        try:
            result = validator.validate_required_skills(content)
        except InvalidTaskAssignmentResponseError as error:
            log_ollama_response(
                run_id=run_id,
                task_id=task_id,
                stage="required_skill_extraction",
                model=settings.ollama_model,
                attempt=attempt,
                duration_ms=(perf_counter() - started) * 1000,
                response_content=content,
                validation_success=False,
                validation_error=str(error),
                http_status=200,
                error_category="invalid_model_response",
                sensitive_values=sensitive_values,
            )
            raise
        log_ollama_response(
            run_id=run_id,
            task_id=task_id,
            stage="required_skill_extraction",
            model=settings.ollama_model,
            attempt=attempt,
            duration_ms=(perf_counter() - started) * 1000,
            response_content=content,
            validation_success=True,
            http_status=200,
            sensitive_values=sensitive_values,
        )
        return result

    def _match_skills(
        self,
        *,
        client: OllamaClient,
        validator: TaskAssignmentResponseValidator,
        prompt: str,
        required_skills: list[str],
        available_skills: list[str],
        run_id: UUID,
        task_id: UUID,
        attempt: int,
    ) -> SkillMatchAnalysis:
        started = perf_counter()
        try:
            content = client.generate_structured(prompt, validator.skill_match_schema())
        except OllamaUnavailableError as error:
            log_ollama_failure(
                run_id=run_id,
                task_id=task_id,
                stage="skill_matching",
                model=settings.ollama_model,
                attempt=attempt,
                duration_ms=(perf_counter() - started) * 1000,
                error_category=getattr(error, "error_category", "model_unavailable"),
                http_status=getattr(error, "status_code", None),
                response_content=getattr(error, "response_content", None),
            )
            raise
        try:
            result = validator.validate_skill_match(
                content,
                required_skills=required_skills,
                available_skills=available_skills,
            )
        except InvalidTaskAssignmentResponseError as error:
            log_ollama_response(
                run_id=run_id,
                task_id=task_id,
                stage="skill_matching",
                model=settings.ollama_model,
                attempt=attempt,
                duration_ms=(perf_counter() - started) * 1000,
                response_content=content,
                validation_success=False,
                validation_error=str(error),
                http_status=200,
                error_category="invalid_model_response",
            )
            raise
        log_ollama_response(
            run_id=run_id,
            task_id=task_id,
            stage="skill_matching",
            model=settings.ollama_model,
            attempt=attempt,
            duration_ms=(perf_counter() - started) * 1000,
            response_content=content,
            validation_success=True,
            http_status=200,
        )
        return result

    def _organization_skill_vocabulary(self, organization_id: UUID) -> list[str]:
        with self.session_factory() as db:
            skills = db.scalars(
                select(UserSkill.normalized_name)
                .join(OrganizationMember, OrganizationMember.user_id == UserSkill.user_id)
                .where(OrganizationMember.organization_id == organization_id)
                .order_by(UserSkill.normalized_name)
            )
            return normalized_unique_skills(skills)

    def _select_and_assign(
        self,
        run_id: UUID,
        worker_id: str,
        required: RequiredSkillsAnalysis,
        matching: SkillMatchAnalysis,
    ) -> None:
        now = datetime.now(UTC)
        with self.session_factory() as db:
            organization_id, task, run = self._lock_organization_task_run(db, run_id)
            if organization_id is None or task is None or run is None:
                return
            if run.status != "running" or run.worker_id != worker_id:
                return
            if task.assignee_id is not None:
                self._finish_superseded(run, "task_already_assigned")
                db.commit()
                return
            if task.status not in ASSIGNABLE_TASK_STATUSES:
                self._finish_superseded(run, "task_not_assignable")
                db.commit()
                return
            current_hash = task_input_hash(task)
            if current_hash != run.input_hash:
                self._requeue_changed_task(run, current_hash)
                db.commit()
                return

            memberships = list(
                db.scalars(
                    select(OrganizationMember)
                    .where(OrganizationMember.organization_id == organization_id)
                    .order_by(OrganizationMember.user_id)
                    .with_for_update()
                )
            )
            candidate_ids = [membership.user_id for membership in memberships]
            candidates = (
                list(
                    db.scalars(
                        select(User)
                        .where(User.id.in_(candidate_ids))
                        .order_by(User.id)
                        .with_for_update()
                    )
                )
                if candidate_ids
                else []
            )

            skill_rows = db.execute(
                select(UserSkill.user_id, UserSkill.normalized_name).where(
                    UserSkill.user_id.in_(candidate_ids)
                )
            ) if candidate_ids else []
            skills_by_user: dict[UUID, set[str]] = {candidate.id: set() for candidate in candidates}
            for user_id, skill in skill_rows:
                skills_by_user[user_id].add(skill)

            workload_rows = db.execute(
                select(Task.assignee_id, func.count(Task.id))
                .where(
                    Task.assignee_id.in_(candidate_ids),
                    Task.status.in_(_ACTIVE_WORK_STATUSES),
                )
                .group_by(Task.assignee_id)
            ) if candidate_ids else []
            workload = {user_id: count for user_id, count in workload_rows}

            run.specialized_skills_required = required.specialized_skills_required
            run.required_skills = required.required_skills
            run.matched_skills = matching.matched_skills
            run.unmatched_required_skills = matching.unmatched_required_skills
            run.analysis_summary = required.summary
            run.error_category = None
            run.error_detail = None

            if not candidates:
                self._finish_no_match(
                    run,
                    now,
                    "no_eligible_members",
                    "No current organization member is available for assignment.",
                )
                db.commit()
                return

            matched = set(matching.matched_skills)
            ranked: list[tuple[int, int, str, User]] = []
            for candidate in candidates:
                match_count = len(skills_by_user[candidate.id] & matched)
                ranked.append(
                    (-match_count, workload.get(candidate.id, 0), str(candidate.id), candidate)
                )
            ranked.sort(key=lambda item: (item[0], item[1], item[2]))
            best_match_count = -ranked[0][0]

            if required.specialized_skills_required and best_match_count == 0:
                self._finish_no_match(
                    run,
                    now,
                    "no_matching_skill",
                    "No organization member has a skill matched to the task requirements.",
                )
                db.commit()
                return

            selected = ranked[0][3]
            task.assignee_id = selected.id
            run.status = "assigned"
            run.reason_code = None
            run.selected_user_id = selected.id
            run.explanation = (
                f"Selected with {best_match_count} exact skill match(es); "
                "global active workload was used as the tie-breaker."
                if required.specialized_skills_required
                else "No specialized skill was required; selected by lowest global active workload."
            )
            run.completed_at = now
            run.lease_expires_at = None
            run.worker_id = None
            db.commit()

    def _retry_or_fail(
        self,
        run_id: UUID,
        worker_id: str,
        error_category: str,
        error_detail: str,
    ) -> None:
        now = datetime.now(UTC)
        with self.session_factory() as db:
            run = db.scalar(
                select(TaskAssignmentRun)
                .where(TaskAssignmentRun.id == run_id)
                .with_for_update()
            )
            if run is None or run.status != "running" or run.worker_id != worker_id:
                return
            run.reason_code = error_category
            run.error_category = error_category
            run.error_detail = error_detail[:2_000]
            run.lease_expires_at = None
            run.worker_id = None
            if run.attempt_count >= settings.assignment_worker_max_attempts:
                run.status = "failed"
                run.completed_at = now
                run.explanation = "Automatic assignment failed after all retry attempts."
            else:
                retry_index = min(run.attempt_count - 1, len(_RETRY_DELAYS_SECONDS) - 1)
                run.status = "queued"
                run.available_at = now + timedelta(seconds=_RETRY_DELAYS_SECONDS[retry_index])
            db.commit()

    @staticmethod
    def _finish_no_match(
        run: TaskAssignmentRun,
        completed_at: datetime,
        reason_code: str,
        explanation: str,
    ) -> None:
        run.status = "no_match"
        run.reason_code = reason_code
        run.explanation = explanation
        run.completed_at = completed_at
        run.lease_expires_at = None
        run.worker_id = None

    @staticmethod
    def _finish_superseded(run: TaskAssignmentRun, reason_code: str) -> None:
        run.status = "superseded"
        run.reason_code = reason_code
        run.explanation = "The task changed and this assignment run is no longer applicable."
        run.error_category = None
        run.error_detail = None
        run.completed_at = datetime.now(UTC)
        run.lease_expires_at = None
        run.worker_id = None

    @staticmethod
    def _requeue_changed_task(run: TaskAssignmentRun, current_hash: str) -> None:
        run.status = "queued"
        run.reason_code = "task_content_changed"
        run.explanation = "Task content changed; fresh analysis has been queued."
        run.required_skills = []
        run.matched_skills = []
        run.unmatched_required_skills = []
        run.specialized_skills_required = None
        run.analysis_summary = None
        run.input_hash = current_hash
        run.attempt_count = 0
        run.available_at = datetime.now(UTC)
        run.lease_expires_at = None
        run.worker_id = None

    @staticmethod
    def _lock_organization_task_run(
        db: Session, run_id: UUID
    ) -> tuple[UUID | None, Task | None, TaskAssignmentRun | None]:
        context = db.execute(
            select(TaskAssignmentRun.task_id, Project.organization_id)
            .join(Task, Task.id == TaskAssignmentRun.task_id)
            .join(Project, Project.id == Task.project_id)
            .where(TaskAssignmentRun.id == run_id)
        ).one_or_none()
        if context is None:
            return None, None, None
        task_id, organization_id = context
        organization = db.scalar(
            select(Organization)
            .where(Organization.id == organization_id)
            .with_for_update()
        )
        if organization is None:
            return None, None, None
        task = db.scalar(select(Task).where(Task.id == task_id).with_for_update())
        if task is None:
            return None, None, None
        run = db.scalar(
            select(TaskAssignmentRun)
            .where(TaskAssignmentRun.id == run_id)
            .with_for_update()
        )
        return organization_id, task, run
