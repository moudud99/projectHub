from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.comment import Comment
from app.models.organization import Organization, OrganizationMember
from app.models.project import Project
from app.models.task import Task
from app.models.task_assignment import TaskAssignmentRun
from app.models.user import User
from app.repositories.core import CoreRepository
from app.schemas.comment import CommentCreate
from app.schemas.organization import OrganizationCreate, OrganizationUpdate
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.schemas.task import TaskCreate, TaskUpdate
from app.services.storage import LocalAttachmentStorage


class CoreService:
    def __init__(self, db: Session, user: User) -> None:
        self.db = db
        self.user = user
        self.repository = CoreRepository(db)

    def list_organizations(self) -> list[Organization]:
        return self.repository.organizations_for_user(self.user.id)

    def create_organization(self, data: OrganizationCreate) -> Organization:
        organization = Organization(name=data.name, description=data.description, owner_id=self.user.id)
        self.db.add(organization)
        self.db.flush()
        self.db.add(OrganizationMember(organization_id=organization.id, user_id=self.user.id, role="owner"))
        self.db.commit()
        return self._organization(organization.id)

    def get_organization(self, organization_id: UUID) -> Organization:
        organization = self._organization(organization_id)
        self._require_member(organization)
        return organization

    def update_organization(self, organization_id: UUID, data: OrganizationUpdate) -> Organization:
        organization = self._organization(organization_id)
        self._require_owner(organization)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(organization, field, value)
        return self.repository.save(organization)

    def delete_organization(self, organization_id: UUID) -> None:
        organization = self._organization(organization_id)
        self._require_owner(organization)
        self.db.execute(
            select(Organization.id)
            .where(Organization.id == organization.id)
            .with_for_update()
        ).scalar_one()
        filepaths = self.repository.attachment_filepaths_for_organization(organization.id)
        self.repository.delete(organization)
        self._delete_attachment_files(filepaths)

    def list_projects(self, organization_id: UUID | None) -> list[Project]:
        if organization_id is not None:
            self.get_organization(organization_id)
        return self.repository.projects_for_user(self.user.id, organization_id)

    def create_project(self, data: ProjectCreate) -> Project:
        organization = self._organization(data.organization_id)
        self._require_member(organization)
        return self.repository.save(Project(**data.model_dump()))

    def get_project(self, project_id: UUID) -> Project:
        project = self._project(project_id)
        self._require_member(self._organization(project.organization_id))
        return project

    def search_projects(self, query: str) -> list[Project]:
        return self.repository.search_projects(self.user.id, query)

    def search_tasks_by_status(self, query: str) -> list[Task]:
        return self.repository.search_tasks_by_status(self.user.id, query)

    def update_project(self, project_id: UUID, data: ProjectUpdate) -> Project:
        project = self.get_project(project_id)
        self._require_owner(self._organization(project.organization_id))
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(project, field, value)
        return self.repository.save(project)

    def delete_project(self, project_id: UUID) -> None:
        project = self.get_project(project_id)
        self._require_owner(self._organization(project.organization_id))
        filepaths = self.repository.attachment_filepaths_for_project(project.id)
        self.repository.delete(project)
        self._delete_attachment_files(filepaths)

    def list_tasks(self, project_id: UUID | None) -> list[Task]:
        if project_id is not None:
            self.get_project(project_id)
        return self.repository.tasks_for_user(self.user.id, project_id)

    def create_task(self, data: TaskCreate) -> Task:
        project = self.get_project(data.project_id)
        if data.assignee_id is not None:
            self._require_assignee_membership(project.organization_id, data.assignee_id)
        task = Task(**data.model_dump(), creator_id=self.user.id)
        return self.repository.save(task)

    def get_task(self, task_id: UUID) -> Task:
        task = self._task(task_id)
        self._require_member(self._organization(task.project.organization_id))
        return task

    def search_tasks(self, query: str) -> list[Task]:
        return self.repository.search_tasks(self.user.id, query)

    def update_task(self, task_id: UUID, data: TaskUpdate) -> Task:
        task = self.get_task(task_id)
        organization = self._organization(task.project.organization_id)
        if task.creator_id != self.user.id and organization.owner_id != self.user.id:
            self._forbidden()
        changes = data.model_dump(exclude_unset=True)
        if changes.get("assignee_id") is not None:
            self._require_assignee_membership(organization.id, changes["assignee_id"])
        for field, value in changes.items():
            setattr(task, field, value)
        if changes.get("assignee_id") is not None:
            self.db.execute(
                update(TaskAssignmentRun)
                .where(
                    TaskAssignmentRun.task_id == task.id,
                    TaskAssignmentRun.status.in_(("queued", "running")),
                )
                .values(
                    status="superseded",
                    reason_code="task_already_assigned",
                    explanation="The task was assigned manually before analysis completed.",
                    error_category=None,
                    error_detail=None,
                    completed_at=datetime.now(UTC),
                    lease_expires_at=None,
                    worker_id=None,
                )
            )
        return self.repository.save(task)

    def delete_task(self, task_id: UUID) -> None:
        task = self.get_task(task_id)
        organization = self._organization(task.project.organization_id)
        if task.creator_id != self.user.id and organization.owner_id != self.user.id:
            self._forbidden()
        filepaths = self.repository.attachment_filepaths_for_task(task.id)
        self.repository.delete(task)
        self._delete_attachment_files(filepaths)

    def list_comments(self, task_id: UUID) -> list[Comment]:
        self.get_task(task_id)
        return self.repository.comments_for_task(task_id)

    def create_comment(self, task_id: UUID, data: CommentCreate) -> Comment:
        self.get_task(task_id)
        return self.repository.save(Comment(task_id=task_id, author_id=self.user.id, content=data.content))

    @staticmethod
    def _delete_attachment_files(filepaths: list[str]) -> None:
        storage = LocalAttachmentStorage(Path(__file__).resolve().parent.parent / "uploads")
        for filepath in filepaths:
            storage.delete(filepath)

    def _organization(self, organization_id: UUID) -> Organization:
        organization = self.repository.get_organization(organization_id)
        if organization is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
        return organization

    def _project(self, project_id: UUID) -> Project:
        project = self.repository.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        return project

    def _task(self, task_id: UUID) -> Task:
        task = self.repository.get_task(task_id)
        if task is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
        return task

    def _require_member(self, organization: Organization) -> None:
        if not self.repository.is_member(organization.id, self.user.id):
            self._forbidden()

    def _require_owner(self, organization: Organization) -> None:
        if organization.owner_id != self.user.id:
            self._forbidden()

    def _require_assignee_membership(self, organization_id: UUID, assignee_id: UUID) -> None:
        if not self.repository.is_member(organization_id, assignee_id):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Assignee must be a member")

    @staticmethod
    def _forbidden() -> None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
