from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_migration_creates_the_auth_state_tables(tmp_path, monkeypatch):
    database = tmp_path / "auth.db"
    url = f"sqlite+pysqlite:///{database}"
    monkeypatch.setenv("DATABASE_URL", url)

    command.upgrade(Config("alembic.ini"), "head")

    engine = create_engine(url)
    tables = set(inspect(engine).get_table_names())
    assert {"auth_users", "auth_sessions", "auth_app_states"} <= tables
