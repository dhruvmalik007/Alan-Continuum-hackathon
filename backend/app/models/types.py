from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB

# JSONB on Postgres, plain JSON on the SQLite used by the tests.
JsonColumn = JSON().with_variant(JSONB(), "postgresql")
