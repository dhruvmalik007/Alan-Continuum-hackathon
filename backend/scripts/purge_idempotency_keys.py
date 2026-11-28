"""Delete expired idempotency keys, independent of any incoming write (PR #22, open
point 3). Meant to run on a schedule (a Qovery Cron Job), not inside the web process.

Run from backend/:  python -m scripts.purge_idempotency_keys
"""

import logging

from app.core.config import Settings
from app.core.database import Database
from app.services import idempotency

log = logging.getLogger("continuum.purge")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    if settings.database_url is None:
        log.warning("DATABASE_URL is not set; nothing to purge")
    else:
        database = Database(settings.database_url.get_secret_value())
        with database.session() as session:
            removed = idempotency.purge_expired(session)
        log.info("purged %d expired idempotency key(s)", removed)
