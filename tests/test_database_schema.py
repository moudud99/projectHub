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
        "users",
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
