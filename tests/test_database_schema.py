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
        "tasks",
        "users",
    }

    assert expected_tables.issubset(inspect(engine).get_table_names())
