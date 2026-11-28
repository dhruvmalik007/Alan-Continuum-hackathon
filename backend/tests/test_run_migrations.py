"""scripts/run_migrations.py replays backend/migrations/*.sql exactly once each,
tracked in schema_migrations, and refuses to continue if an applied file's
content has drifted since it was recorded.
"""

from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from scripts.run_migrations import run_migrations

LEDGER_SQL = (
    "CREATE TABLE schema_migrations ("
    "version TEXT PRIMARY KEY, applied_at TIMESTAMP NOT NULL, checksum TEXT NOT NULL);"
)


def write(directory: Path, name: str, sql: str) -> Path:
    path = directory / name
    path.write_text(sql)
    return path


@pytest.fixture
def engine():
    engine = create_engine("sqlite://")
    yield engine
    engine.dispose()


@pytest.fixture
def migrations_dir(tmp_path):
    write(tmp_path, "0000_schema_migrations.sql", LEDGER_SQL)
    return tmp_path


def test_applies_every_migration_file_in_lexical_order(migrations_dir, engine):
    write(migrations_dir, "0001_create_foo.sql", "CREATE TABLE foo (id INTEGER PRIMARY KEY);")
    write(migrations_dir, "0002_create_bar.sql", "CREATE TABLE bar (id INTEGER PRIMARY KEY);")

    applied = run_migrations(engine, migrations_dir)

    assert applied == [
        "0000_schema_migrations.sql",
        "0001_create_foo.sql",
        "0002_create_bar.sql",
    ]
    with engine.connect() as conn:
        tables = {
            row[0]
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))
        }
    assert tables == {"schema_migrations", "foo", "bar"}


def test_running_twice_on_the_same_database_replays_nothing(migrations_dir, engine):
    write(migrations_dir, "0001_create_foo.sql", "CREATE TABLE foo (id INTEGER PRIMARY KEY);")

    first = run_migrations(engine, migrations_dir)
    second = run_migrations(engine, migrations_dir)

    assert first == ["0000_schema_migrations.sql", "0001_create_foo.sql"]
    assert second == []


def test_versioned_ledger_migration_bootstraps_an_empty_database(tmp_path, engine):
    source = Path(__file__).parents[1] / "migrations" / "0000_schema_migrations.sql"
    write(tmp_path, source.name, source.read_text())
    assert run_migrations(engine, tmp_path) == [source.name]
    assert run_migrations(engine, tmp_path) == []
