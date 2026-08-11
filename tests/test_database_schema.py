from sqlalchemy import inspect

from app.db.session import engine


def test_initial_schema_contains_all_projecthub_tables() -> None:
    expected_tables = {
        "alembic_version",
        "attachments",
        "comments",
        "organization_members",
        "organizations",
        "projects",
        "sprint_plan_tasks",
        "sprint_plans",
        "sprint_tasks",
        "sprints",
        "tasks",
        "task_assignment_runs",
        "users",
        "user_skills",
    }

    assert expected_tables.issubset(inspect(engine).get_table_names())


def test_sprint_planning_tables_have_expected_columns_and_constraints() -> None:
    inspector = inspect(engine)
    expected_columns = {
        "sprint_plans": {
            "id",
            "project_id",
            "created_by",
            "goal",
            "summary",
            "risks",
            "status",
            "max_tasks_per_assignee",
            "created_at",
            "updated_at",
        },
        "sprint_plan_tasks": {
            "id",
            "plan_id",
            "task_id",
            "disposition",
            "position",
            "reason",
        },
        "sprints": {
            "id",
            "project_id",
            "source_plan_id",
            "goal",
            "start_date",
            "end_date",
            "status",
            "created_at",
            "updated_at",
        },
        "sprint_tasks": {"id", "sprint_id", "task_id"},
    }

    for table_name, columns in expected_columns.items():
        assert columns == {column["name"] for column in inspector.get_columns(table_name)}

    plan_task_constraints = {
        constraint["name"]: set(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("sprint_plan_tasks")
    }
    sprint_task_constraints = {
        constraint["name"]: set(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("sprint_tasks")
    }
    sprint_constraints = {
        constraint["name"]: set(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("sprints")
    }

    assert plan_task_constraints["uq_sprint_plan_tasks_plan_task"] == {"plan_id", "task_id"}
    assert sprint_task_constraints["uq_sprint_tasks_sprint_task"] == {"sprint_id", "task_id"}
    assert sprint_constraints["uq_sprints_source_plan_id"] == {"source_plan_id"}


def test_task_assignment_tables_have_expected_constraints_and_indexes() -> None:
    inspector = inspect(engine)
    skill_columns = {column["name"] for column in inspector.get_columns("user_skills")}
    run_columns = {
        column["name"] for column in inspector.get_columns("task_assignment_runs")
    }

    assert skill_columns == {
        "id",
        "user_id",
        "name",
        "normalized_name",
        "created_at",
    }
    assert {
        "id",
        "task_id",
        "requested_by_id",
        "status",
        "reason_code",
        "explanation",
        "specialized_skills_required",
        "required_skills",
        "matched_skills",
        "unmatched_required_skills",
        "analysis_summary",
        "selected_user_id",
        "model",
        "attempt_count",
        "error_category",
        "error_detail",
        "input_hash",
        "available_at",
        "lease_expires_at",
        "worker_id",
        "completed_at",
        "created_at",
        "updated_at",
    } == run_columns

    skill_uniques = {
        constraint["name"]: set(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("user_skills")
    }
    run_indexes = {
        index["name"]: (set(index["column_names"]), index["unique"])
        for index in inspector.get_indexes("task_assignment_runs")
    }
    task_indexes = {
        index["name"]: set(index["column_names"])
        for index in inspector.get_indexes("tasks")
    }

    assert skill_uniques["uq_user_skills_user_normalized_name"] == {
        "user_id",
        "normalized_name",
    }
    assert run_indexes["uq_task_assignment_runs_active_task"] == ({"task_id"}, True)
    assert run_indexes["ix_task_assignment_runs_queue"] == (
        {"status", "available_at", "lease_expires_at"},
        False,
    )
    assert task_indexes["ix_tasks_assignee_id_status"] == {"assignee_id", "status"}
