from datetime import date
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.user import User


class SprintPlan(TimestampMixin, Base):
    __tablename__ = "sprint_plans"
    __table_args__ = (
        CheckConstraint("max_tasks_per_assignee > 0", name="ck_sprint_plans_positive_task_cap"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    risks: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    max_tasks_per_assignee: Mapped[int] = mapped_column(Integer, default=5, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="sprint_plans")
    creator: Mapped["User"] = relationship(back_populates="created_sprint_plans")
    tasks: Mapped[list["SprintPlanTask"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="SprintPlanTask.position"
    )
    accepted_sprint: Mapped["Sprint | None"] = relationship(
        back_populates="source_plan", uselist=False
    )


class SprintPlanTask(Base):
    __tablename__ = "sprint_plan_tasks"
    __table_args__ = (
        UniqueConstraint("plan_id", "task_id", name="uq_sprint_plan_tasks_plan_task"),
        CheckConstraint(
            "disposition IN ('recommended', 'deferred')",
            name="ck_sprint_plan_tasks_disposition",
        ),
        CheckConstraint("position >= 0", name="ck_sprint_plan_tasks_nonnegative_position"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("sprint_plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    disposition: Mapped[str] = mapped_column(String(20), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)

    plan: Mapped["SprintPlan"] = relationship(back_populates="tasks")


class Sprint(TimestampMixin, Base):
    __tablename__ = "sprints"
    __table_args__ = (CheckConstraint("end_date >= start_date", name="ck_sprints_valid_dates"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("sprint_plans.id"), nullable=False, unique=True
    )
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    start_date: Mapped[date] = mapped_column(nullable=False)
    end_date: Mapped[date] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)

    project: Mapped["Project"] = relationship(back_populates="sprints")
    source_plan: Mapped["SprintPlan"] = relationship(back_populates="accepted_sprint")
    tasks: Mapped[list["SprintTask"]] = relationship(
        back_populates="sprint", cascade="all, delete-orphan"
    )


class SprintTask(Base):
    __tablename__ = "sprint_tasks"
    __table_args__ = (
        UniqueConstraint("sprint_id", "task_id", name="uq_sprint_tasks_sprint_task"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    sprint_id: Mapped[UUID] = mapped_column(
        ForeignKey("sprints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)

    sprint: Mapped["Sprint"] = relationship(back_populates="tasks")
