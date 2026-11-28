"""Apply one migrations/*.sql file against DATABASE_URL. One-off, run by hand or
from a Qovery Job — never automatically, and never twice with the same file in a
way that matters, since each migration is its own transaction and not re-runnable
if it already created its tables.

Run from backend/:  python -m scripts.run_migration migrations/0001_members_profiles_documents.sql
"""

import logging
import sys
from pathlib import Path

from app.core.config import Settings
from app.core.database import Database

log = logging.getLogger("continuum.migrate")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    if settings.database_url is None:
        log.warning("DATABASE_URL is not set; nothing to apply")
        sys.exit(1)
    path = Path(sys.argv[1])
    sql = path.read_text()
    database = Database(settings.database_url.get_secret_value())
    # Autocommit: the file's own BEGIN/COMMIT runs its statements as one transaction.
    with database.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(sql)
    log.info("applied %s", path.name)
