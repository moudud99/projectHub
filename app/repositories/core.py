from typing import TypeVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.comment import Comment
from app.models.attachment import Attachment
from app.models.organization import Organization, OrganizationMember
from app.models.project import Project
from app.models.task import Task


ModelT = TypeVar("ModelT")


class CoreRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def save(self, entity: ModelT) -> ModelT:
        self.db.add(entity)
        self.db.commit()
        self.db.refresh(entity)
        return entity

    def delete(self, entity: object) -> None:
        self.db.delete(entity)
        self.db.commit()

    def organizations_for_user(self, user_id: UUID) -> list[Organization]:
        statement = (
            select(Organization)
            .join(OrganizationMember)
            .where(OrganizationMember.user_id == user_id)
            .options(joinedload(Organization.owner))
            .order_by(Organization.created_at.desc())
        )
        return list(self.db.scalars(statement).unique())

    def get_organization(self, organization_id: UUID) -> Organization | None:
        return self.db.scalar(
            select(Organization).where(Organization.id == organization_id).options(joinedload(Organization.owner))
        )

    def is_member(self, organization_id: UUID, user_id: UUID) -> bool:
        return self.db.scalar(
            select(OrganizationMember.id).where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.user_id == user_id,
            )
        ) is not None

    def projects_for_user(self, user_id: UUID, organization_id: UUID | None = None) -> list[Project]:
        statement = (
            select(Project)
            .join(Organization, Project.organization_id == Organization.id)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id)
        )
        if organization_id is not None:
            statement = statement.where(Project.organization_id == organization_id)
        return list(self.db.scalars(statement.order_by(Project.updated_at.desc())).unique())

    def get_project(self, project_id: UUID) -> Project | None:
        return self.db.get(Project, project_id)

    def search_projects(self, user_id: UUID, query: str) -> list[Project]:
        statement = (
            select(Project)
            .join(Organization, Project.organization_id == Organization.id)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id, Project.title.ilike(f"%{query}%"))
            .order_by(Project.updated_at.desc())
        )
        return list(self.db.scalars(statement).unique())

    def tasks_for_user(self, user_id: UUID, project_id: UUID | None = None) -> list[Task]:
        statement = (
            select(Task)
            .join(Project, Task.project_id == Project.id)
            .join(Organization, Project.organization_id == Organization.id)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id)
            .options(joinedload(Task.creator), joinedload(Task.assignee))
        )
        if project_id is not None:
            statement = statement.where(Task.project_id == project_id)
        return list(self.db.scalars(statement.order_by(Task.updated_at.desc())).unique())

    def get_task(self, task_id: UUID) -> Task | None:
        return self.db.scalar(
            select(Task)
            .where(Task.id == task_id)
            .options(joinedload(Task.creator), joinedload(Task.assignee), joinedload(Task.project))
        )

    def search_tasks(self, user_id: UUID, query: str) -> list[Task]:
        statement = (
            select(Task)
            .join(Project, Task.project_id == Project.id)
            .join(Organization, Project.organization_id == Organization.id)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id, Task.title.ilike(f"%{query}%"))
            .options(joinedload(Task.creator), joinedload(Task.assignee))
            .order_by(Task.updated_at.desc())
        )
        return list(self.db.scalars(statement).unique())

    def search_tasks_by_status(self, user_id: UUID, query: str) -> list[Task]:
        statement = (
            select(Task)
            .join(Project, Task.project_id == Project.id)
            .join(Organization, Project.organization_id == Organization.id)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id, Task.status.ilike(f"%{query}%"))
            .options(joinedload(Task.creator), joinedload(Task.assignee))
            .order_by(Task.updated_at.desc())
        )
        return list(self.db.scalars(statement).unique())

    def comments_for_task(self, task_id: UUID) -> list[Comment]:
        statement = (
            select(Comment)
            .where(Comment.task_id == task_id)
            .options(joinedload(Comment.author))
            .order_by(Comment.created_at.asc())
        )
        return list(self.db.scalars(statement))

    def get_attachment(self, attachment_id: UUID) -> Attachment | None:
        return self.db.scalar(
            select(Attachment)
            .where(Attachment.id == attachment_id)
            .options(joinedload(Attachment.task).joinedload(Task.project))
        )

    def attachment_filepaths_for_task(self, task_id: UUID) -> list[str]:
        return list(self.db.scalars(select(Attachment.filepath).where(Attachment.task_id == task_id)))

    def attachment_filepaths_for_project(self, project_id: UUID) -> list[str]:
        statement = select(Attachment.filepath).join(Task).where(Task.project_id == project_id)
        return list(self.db.scalars(statement))

    def attachment_filepaths_for_organization(self, organization_id: UUID) -> list[str]:
        statement = (
            select(Attachment.filepath)
            .join(Task)
            .join(Project)
            .where(Project.organization_id == organization_id)
        )
        return list(self.db.scalars(statement))
