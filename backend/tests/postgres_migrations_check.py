"""Run scripts.run_migrations against a real PostgreSQL server.

Not collected by the default suite (the file name does not start with test_), because
the unit tests need no database. The CI job "Database migrations (Postgres)" runs it:

    MIGRATIONS_TEST_DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db \
        pytest -q tests/postgres_migrations_check.py

The variable is separate from DATABASE_URL on purpose: nothing here can reach the
database a deployed service uses. Every test works in its own throwaway schema.
"""

import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from scripts.run_migrations import MIGRATIONS_DIR, MigrationChecksumError, run_migrations

URL = os.environ.get("MIGRATIONS_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    URL is None, reason="MIGRATIONS_TEST_DATABASE_URL is not set (needs a PostgreSQL server)"
)

REPOSITORY_VERSIONS = sorted(path.name for path in MIGRATIONS_DIR.glob("*.sql"))


@pytest.fixture
def engine():
    schema = f"mig_{uuid.uuid4().hex[:12]}"
    admin = create_engine(URL)
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_engine(URL, connect_args={"options": f"-csearch_path={schema}"})
    yield engine
    engine.dispose()
    with admin.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    admin.dispose()


def copy_migrations(directory: Path) -> None:
    for path in MIGRATIONS_DIR.glob("*.sql"):
        (directory / path.name).write_text(path.read_text())


def test_applies_every_repository_migration_to_an_empty_database(engine):
    assert run_migrations(engine) == REPOSITORY_VERSIONS

    assert {"schema_migrations", "members", "profiles", "documents"} <= set(
        inspect(engine).get_table_names()
    )


def test_a_second_run_applies_nothing(engine):
    run_migrations(engine)

    assert run_migrations(engine) == []


def test_every_applied_file_is_recorded_with_its_checksum(engine):
    run_migrations(engine)

    with engine.connect() as conn:
        rows = conn.execute(text("SELECT version, checksum FROM schema_migrations")).all()
    assert sorted(row.version for row in rows) == REPOSITORY_VERSIONS
    assert all(len(row.checksum) == 64 for row in rows)


def test_changing_an_applied_file_makes_the_next_run_fail(engine, tmp_path):
    copy_migrations(tmp_path)
    run_migrations(engine, tmp_path)

    first_application_file = tmp_path / REPOSITORY_VERSIONS[1]
    first_application_file.write_text(first_application_file.read_text() + "\n-- edited\n")

    with pytest.raises(MigrationChecksumError, match=REPOSITORY_VERSIONS[1]):
        run_migrations(engine, tmp_path)


def test_a_failing_migration_leaves_no_trace(engine, tmp_path):
    (tmp_path / "0000_schema_migrations.sql").write_text(
        (MIGRATIONS_DIR / "0000_schema_migrations.sql").read_text()
    )
    (tmp_path / "0001_half_done.sql").write_text(
        "CREATE TABLE half_done (id INTEGER PRIMARY KEY);\nSELECT * FROM table_that_is_missing;\n"
    )

    with pytest.raises(Exception, match="table_that_is_missing"):
        run_migrations(engine, tmp_path)

    assert "half_done" not in inspect(engine).get_table_names()
    with engine.connect() as conn:
        recorded = conn.execute(text("SELECT version FROM schema_migrations")).scalars().all()
    assert recorded == ["0000_schema_migrations.sql"]
