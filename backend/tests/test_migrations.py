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
    synthetic_tables = {
        "members",
        "member_preferences",
        "intake_cases",
        "consents",
        "screening_decisions",
        "voice_handoffs",
        "contacts",
    }
    for name in synthetic_tables:
        alteration = f"ALTER TABLE {name} ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL"
        assert alteration in actual
        actual.remove(alteration)
    expected = expected.replace("synthetic BOOLEAN DEFAULT false NOT NULL,", "")
    # 0006 replaces the global phone uniqueness on contacts with a lookup index.
    actual.discard("ALTER TABLE contacts DROP CONSTRAINT IF EXISTS uq_contacts_phone_e164")
    actual = {
        statement.replace(" CONSTRAINT uq_contacts_phone_e164 UNIQUE (phone_e164)", "").replace(
            ", )", " )"
        )
        if statement.startswith("CREATE TABLE contacts (")
        else statement
        for statement in actual
    }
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
    assert statements(migration.read_text()) == statements(
        ";".join(ddl).replace("synthetic BOOLEAN DEFAULT false NOT NULL,", "")
    )


def test_synthetic_provenance_is_additive_non_nullable_and_defaults_to_false():
    names = {
        "members",
        "member_preferences",
        "intake_cases",
        "consents",
        "screening_decisions",
        "voice_handoffs",
        "contacts",
    }
    migration = MIGRATION.with_name("0005_synthetic_enrollment.sql")
    assert statements(migration.read_text()) == {
        f"ALTER TABLE {name} ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL" for name in names
    }
    for name in names:
        column = Base.metadata.tables[name].c.synthetic
        assert not column.nullable
        assert str(column.server_default.arg) == "false"
