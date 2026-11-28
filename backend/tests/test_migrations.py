"""The reviewed SQL migration must describe the same schema as the models."""

from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.models import Base

MIGRATION = Path(__file__).parents[1] / "migrations" / "0001_members_profiles_documents.sql"


def statements(sql: str) -> set[str]:
    lines = [line for line in sql.splitlines() if not line.lstrip().startswith("--")]
    body = " ".join(" ".join(lines).split())
    return {part.strip() for part in body.split(";") if part.strip()} - {"BEGIN", "COMMIT"}


def test_the_migration_creates_exactly_what_the_models_declare():
    dialect = postgresql.dialect()
    ddl = []
    for table in Base.metadata.sorted_tables:
        ddl.append(CreateTable(table))
        ddl.extend(CreateIndex(index) for index in sorted(table.indexes, key=lambda i: i.name))
    expected = ";".join(str(item.compile(dialect=dialect)) for item in ddl)
    assert statements(MIGRATION.read_text()) == statements(expected)
