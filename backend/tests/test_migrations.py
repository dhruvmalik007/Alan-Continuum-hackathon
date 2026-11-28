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
    actual = set()
    for migration in sorted(MIGRATION.parent.glob("*.sql")):
        # The ledger belongs to the runner, not to the application's models.
        if migration.name != "0000_schema_migrations.sql":
            actual.update(statements(migration.read_text()))
    alteration = "ALTER TABLE members ADD COLUMN birth_date DATE"
    assert alteration in actual
    actual.remove(alteration)
    # Fold the additive column into the original CREATE TABLE before comparing all DDL.
    actual = {
        statement.replace("birth_year SMALLINT,", "birth_date DATE, birth_year SMALLINT,")
        if statement.startswith("CREATE TABLE members (")
        else statement
        for statement in actual
    }
    assert actual == statements(expected)


def test_intake_migration_creates_the_models_and_extends_members():
    dialect = postgresql.dialect()
    ddl = ["ALTER TABLE members ADD COLUMN birth_date DATE"]
    for table in Base.metadata.sorted_tables:
        if table.name in {
            "member_preferences",
            "intake_cases",
            "consents",
            "screening_decisions",
            "voice_handoffs",
        }:
            ddl.append(str(CreateTable(table).compile(dialect=dialect)))
            ddl.extend(str(CreateIndex(index).compile(dialect=dialect)) for index in table.indexes)
    migration = MIGRATION.with_name("0002_intake_consent_decisions.sql")
    assert statements(migration.read_text()) == statements(";".join(ddl))


def migration_ddl(tables: set[str]) -> str:
    dialect = postgresql.dialect()
    ddl = []
    for table in Base.metadata.sorted_tables:
        if table.name in tables:
            ddl.append(str(CreateTable(table).compile(dialect=dialect)))
            ddl.extend(str(CreateIndex(index).compile(dialect=dialect)) for index in table.indexes)
    return ";".join(ddl)


def test_telegram_contacts_migration_creates_the_models():
    migration = MIGRATION.with_name("0004_telegram_contacts_bindings.sql")
    expected = migration_ddl({"contacts", "telegram_chat_bindings", "telegram_updates"})
    assert statements(migration.read_text()) == statements(expected)


def test_notification_ledger_migration_creates_the_models():
    migration = MIGRATION.with_name("0005_notification_ledger.sql")
    expected = migration_ddl({"notification_deliveries", "delivery_attempts", "checkin_instances"})
    assert statements(migration.read_text()) == statements(expected)
