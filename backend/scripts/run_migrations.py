"""Apply every unapplied backend/migrations/*.sql file against DATABASE_URL, tracked
in the schema_migrations table: each file runs at most once, in lexical order, in
its own transaction together with the ledger row that records it.

Run from backend/:  python -m scripts.run_migrations
"""

import hashlib
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Engine, inspect, text

from app.core.config import Settings
from app.core.database import Database

log = logging.getLogger("continuum.migrate")

MIGRATIONS_DIR = Path(__file__).parents[1] / "migrations"


class MigrationChecksumError(Exception):
    """A migration recorded in schema_migrations no longer matches its file."""


def _checksum(sql: str) -> str:
    return hashlib.sha256(sql.encode()).hexdigest()


def _strip_transaction_wrapper(sql: str) -> str:
    """Drop the file's own BEGIN;/COMMIT; lines; the caller manages the transaction."""
    lines = [line for line in sql.splitlines() if line.strip().upper() not in {"BEGIN;", "COMMIT;"}]
    return "\n".join(lines)


def _applied_checksums(engine: Engine) -> dict[str, str]:
    if not inspect(engine).has_table("schema_migrations"):
        return {}
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT version, checksum FROM schema_migrations"))
        return {row.version: row.checksum for row in rows}


def run_migrations(engine: Engine, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply every *.sql file in migrations_dir not yet recorded, in lexical order.

    Returns the versions newly applied. Raises MigrationChecksumError if a
    recorded version's file content no longer matches its recorded checksum.
    """
    applied = _applied_checksums(engine)
    newly_applied: list[str] = []
    for path in sorted(migrations_dir.glob("*.sql")):
        version = path.name
        sql = path.read_text()
        checksum = _checksum(sql)
        if version in applied:
            if applied[version] != checksum:
                raise MigrationChecksumError(
                    f"{version} was already applied with a different checksum "
                    "than its current file content; the file has changed since it ran"
                )
            continue
        with engine.begin() as conn:
            conn.exec_driver_sql(_strip_transaction_wrapper(sql))
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, applied_at, checksum) "
                    "VALUES (:version, :applied_at, :checksum)"
                ),
                {
                    "version": version,
                    "applied_at": datetime.now(UTC).isoformat(),
                    "checksum": checksum,
                },
            )
        newly_applied.append(version)
        log.info("applied %s", version)
    return newly_applied


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    if settings.database_url is None:
        log.warning("DATABASE_URL is not set; nothing to apply")
        sys.exit(1)
    database = Database(settings.database_url.get_secret_value())
    applied_versions = run_migrations(database.engine)
    if not applied_versions:
        log.info("nothing to apply")
