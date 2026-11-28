"""Compare a live database against app.models.Base.metadata.

Run from backend/, against a database where migrations/ has been applied:
    python -m scripts.check_schema

Used by the CI Postgres job (.github/workflows/ci.yml) to confirm migrations/
produced the tables, primary keys, foreign keys and indexes the models declare.
"""

import logging
import sys

from sqlalchemy import Engine, inspect

from app.core.config import Settings
from app.core.database import Database
from app.models import Base

log = logging.getLogger("continuum.migrate")


def differences(engine: Engine) -> list[str]:
    """Return one message per table, primary key, foreign key or index that is missing."""
    inspector = inspect(engine)
    live_tables = set(inspector.get_table_names())
    errors = []

    for name, table in Base.metadata.tables.items():
        if name not in live_tables:
            errors.append(f"missing table: {name}")
            continue

        expected_pk = {column.name for column in table.primary_key.columns}
        live_pk = set(inspector.get_pk_constraint(name)["constrained_columns"])
        if expected_pk != live_pk:
            errors.append(
                f"{name}: expected primary key {sorted(expected_pk)}, got {sorted(live_pk)}"
            )

        expected_fk_tables = {fk.column.table.name for fk in table.foreign_keys}
        live_fk_tables = {fk["referred_table"] for fk in inspector.get_foreign_keys(name)}
        for referred in sorted(expected_fk_tables - live_fk_tables):
            errors.append(f"{name}: missing foreign key to {referred}")

        expected_index_names = {index.name for index in table.indexes}
        live_index_names = {index["name"] for index in inspector.get_indexes(name)}
        for index_name in sorted(expected_index_names - live_index_names):
            errors.append(f"{name}: missing index {index_name}")

    return errors


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    if settings.database_url is None:
        log.warning("DATABASE_URL is not set; nothing to check")
        sys.exit(1)
    database = Database(settings.database_url.get_secret_value())
    errors = differences(database.engine)
    if errors:
        for error in errors:
            log.error(error)
        sys.exit(1)
    log.info("schema matches app.models")
