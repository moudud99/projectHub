"""Add user skills and task assignment runs.

Revision ID: 20260811_01
Revises: 20260809_01
Create Date: 2026-08-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260811_01"
down_revision: str | Sequence[str] | None = "20260809_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    timestamp = sa.DateTime(timezone=True)

    op.create_table(
        "user_skills",
        sa.Column("id", uuid, primary_key=True),
        sa.Column(
            "user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("normalized_name", sa.String(length=100), nullable=False),
        sa.Column("created_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint(
            "user_id", "normalized_name", name="uq_user_skills_user_normalized_name"
        ),
    )
    op.create_index("ix_user_skills_user_id", "user_skills", ["user_id"])
    op.create_index("ix_user_skills_normalized_name", "user_skills", ["normalized_name"])

    op.create_table(
        "task_assignment_runs",
        sa.Column("id", uuid, primary_key=True),
        sa.Column(
            "task_id",
            uuid,
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("requested_by_id", uuid, sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'queued'"), nullable=False
        ),
        sa.Column("reason_code", sa.String(length=50), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("specialized_skills_required", sa.Boolean(), nullable=True),
        sa.Column(
            "required_skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "matched_skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "unmatched_required_skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("analysis_summary", sa.Text(), nullable=True),
        sa.Column(
            "selected_user_id",
            uuid,
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_category", sa.String(length=50), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("available_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.Column("lease_expires_at", timestamp, nullable=True),
        sa.Column("worker_id", sa.String(length=255), nullable=True),
        sa.Column("completed_at", timestamp, nullable=True),
        sa.Column("created_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'assigned', 'no_match', 'failed', "
            "'superseded')",
            name="ck_task_assignment_runs_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0", name="ck_task_assignment_runs_nonnegative_attempt_count"
        ),
    )
    op.create_index("ix_task_assignment_runs_task_id", "task_assignment_runs", ["task_id"])
    op.create_index(
        "ix_task_assignment_runs_requested_by_id",
        "task_assignment_runs",
        ["requested_by_id"],
    )
    op.create_index(
        "ix_task_assignment_runs_selected_user_id",
        "task_assignment_runs",
        ["selected_user_id"],
    )
    op.create_index(
        "uq_task_assignment_runs_active_task",
        "task_assignment_runs",
        ["task_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_index(
        "ix_task_assignment_runs_queue",
        "task_assignment_runs",
        ["status", "available_at", "lease_expires_at"],
    )

    op.create_index("ix_tasks_assignee_id_status", "tasks", ["assignee_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_tasks_assignee_id_status", table_name="tasks")
    op.drop_table("task_assignment_runs")
    op.drop_table("user_skills")
