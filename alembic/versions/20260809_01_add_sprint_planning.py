"""Add sprint planning tables.

Revision ID: 20260809_01
Revises: 20260727_01
Create Date: 2026-08-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260809_01"
down_revision: str | Sequence[str] | None = "20260727_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    timestamp = sa.DateTime(timezone=True)

    op.create_table(
        "sprint_plans",
        sa.Column("id", uuid, primary_key=True),
        sa.Column(
            "project_id",
            uuid,
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_by", uuid, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("risks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("max_tasks_per_assignee", sa.Integer(), nullable=False),
        sa.Column("created_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "max_tasks_per_assignee > 0", name="ck_sprint_plans_positive_task_cap"
        ),
    )
    op.create_index("ix_sprint_plans_project_id", "sprint_plans", ["project_id"])
    op.create_index("ix_sprint_plans_created_by", "sprint_plans", ["created_by"])

    op.create_table(
        "sprint_plan_tasks",
        sa.Column("id", uuid, primary_key=True),
        sa.Column(
            "plan_id",
            uuid,
            sa.ForeignKey("sprint_plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_id", uuid, nullable=False),
        sa.Column("disposition", sa.String(length=20), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "disposition IN ('recommended', 'deferred')",
            name="ck_sprint_plan_tasks_disposition",
        ),
        sa.CheckConstraint("position >= 0", name="ck_sprint_plan_tasks_nonnegative_position"),
        sa.UniqueConstraint("plan_id", "task_id", name="uq_sprint_plan_tasks_plan_task"),
    )
    op.create_index("ix_sprint_plan_tasks_plan_id", "sprint_plan_tasks", ["plan_id"])
    op.create_index("ix_sprint_plan_tasks_task_id", "sprint_plan_tasks", ["task_id"])

    op.create_table(
        "sprints",
        sa.Column("id", uuid, primary_key=True),
        sa.Column(
            "project_id",
            uuid,
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_plan_id", uuid, sa.ForeignKey("sprint_plans.id"), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name="ck_sprints_valid_dates"),
        sa.UniqueConstraint("source_plan_id", name="uq_sprints_source_plan_id"),
    )
    op.create_index("ix_sprints_project_id", "sprints", ["project_id"])

    op.create_table(
        "sprint_tasks",
        sa.Column("id", uuid, primary_key=True),
        sa.Column(
            "sprint_id",
            uuid,
            sa.ForeignKey("sprints.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_id", uuid, nullable=False),
        sa.UniqueConstraint("sprint_id", "task_id", name="uq_sprint_tasks_sprint_task"),
    )
    op.create_index("ix_sprint_tasks_sprint_id", "sprint_tasks", ["sprint_id"])
    op.create_index("ix_sprint_tasks_task_id", "sprint_tasks", ["task_id"])


def downgrade() -> None:
    op.drop_table("sprint_tasks")
    op.drop_table("sprints")
    op.drop_table("sprint_plan_tasks")
    op.drop_table("sprint_plans")
