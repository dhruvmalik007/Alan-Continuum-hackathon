from sqlalchemy import JSON, Boolean, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

# JSONB on Postgres, plain JSON on the SQLite used by the tests.
JsonColumn = JSON().with_variant(JSONB(), "postgresql")


class SyntheticFlag:
    """Explicit provenance; existing and ordinary enrollment rows default to false."""

    synthetic: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
