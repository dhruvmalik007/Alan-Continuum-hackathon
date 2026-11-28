"""scripts/run_migrations.py replays backend/migrations/*.sql exactly once each,
tracked in schema_migrations, and refuses to continue if an applied file's
content has drifted since it was recorded.
"""

from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from scripts.run_migrations import MIGRATIONS_DIR, MigrationChecksumError, run_migrations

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


def test_changing_an_applied_file_makes_the_next_run_fail(migrations_dir, engine):
    foo = write(migrations_dir, "0001_create_foo.sql", "CREATE TABLE foo (id INTEGER PRIMARY KEY);")
    run_migrations(engine, migrations_dir)

    foo.write_text("CREATE TABLE foo (id INTEGER PRIMARY KEY, name TEXT);")

    with pytest.raises(MigrationChecksumError, match="0001_create_foo.sql"):
        run_migrations(engine, migrations_dir)


def test_an_unchanged_applied_file_does_not_trip_the_drift_check(migrations_dir, engine):
    write(migrations_dir, "0001_create_foo.sql", "CREATE TABLE foo (id INTEGER PRIMARY KEY);")
    run_migrations(engine, migrations_dir)
    write(migrations_dir, "0002_create_bar.sql", "CREATE TABLE bar (id INTEGER PRIMARY KEY);")

    assert run_migrations(engine, migrations_dir) == ["0002_create_bar.sql"]


def test_the_repository_ledger_migration_runs_first_and_creates_schema_migrations(tmp_path, engine):
    versions = sorted(path.name for path in MIGRATIONS_DIR.glob("*.sql"))
    assert versions[0] == "0000_schema_migrations.sql"
    write(tmp_path, versions[0], (MIGRATIONS_DIR / versions[0]).read_text())

    assert run_migrations(engine, tmp_path) == ["0000_schema_migrations.sql"]

    with engine.connect() as conn:
        row = conn.execute(text("SELECT version, checksum FROM schema_migrations")).one()
    assert row.version == "0000_schema_migrations.sql"
    assert len(row.checksum) == 64


def test_versioned_ledger_migration_bootstraps_an_empty_database(tmp_path, engine):
    source = Path(__file__).parents[1] / "migrations" / "0000_schema_migrations.sql"
    write(tmp_path, source.name, source.read_text())
    assert run_migrations(engine, tmp_path) == [source.name]
    assert run_migrations(engine, tmp_path) == []
