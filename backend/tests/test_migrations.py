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


CONTACT_ALIGNMENT = (
    "ALTER TABLE contacts ALTER COLUMN phone_e164 DROP NOT NULL",
    "ALTER TABLE contacts ALTER COLUMN relationship DROP NOT NULL",
    "ALTER TABLE contacts ADD CONSTRAINT ck_contacts_phone_e164 "
    "CHECK (phone_e164 ~ '^[+][1-9][0-9]{6,14}$')",
    "ALTER TABLE checkin_instances ADD COLUMN incident JSONB",
)


def fold_alignment(statement: str) -> str:
    """Apply what 0009 alters to the CREATE TABLE text written by 0004 and 0001."""
    if statement.startswith("CREATE TABLE members ("):
        return statement.replace("birth_year SMALLINT,", "birth_date DATE, birth_year SMALLINT,")
    if statement.startswith("CREATE TABLE contacts ("):
        return (
            statement.replace("relationship VARCHAR(80) NOT NULL,", "relationship VARCHAR(80),")
            .replace("phone_e164 VARCHAR(16) NOT NULL,", "phone_e164 VARCHAR(16),")
            .replace(
                "CONSTRAINT fk_contacts_member_ref_members",
                "CONSTRAINT ck_contacts_phone_e164 CHECK (phone_e164 ~ '^[+][1-9][0-9]{6,14}$'), "
                "CONSTRAINT fk_contacts_member_ref_members",
            )
        )
    if statement.startswith("CREATE TABLE checkin_instances ("):
        return statement.replace(
            "reply_at TIMESTAMP WITH TIME ZONE,",
            "reply_at TIMESTAMP WITH TIME ZONE, incident JSONB,",
        )
    return statement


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
    # 0009 only relaxes and adds to tables that 0004 created: fold it into those CREATE TABLEs.
    for alteration in CONTACT_ALIGNMENT:
        assert alteration in actual
        actual.remove(alteration)
    # Fold the additive column into the original CREATE TABLE before comparing all DDL.
    actual = {fold_alignment(statement) for statement in actual}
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


def migration_ddl(tables: set[str]) -> str:
    dialect = postgresql.dialect()
    ddl = []
    for table in Base.metadata.sorted_tables:
        if table.name in tables:
            ddl.append(str(CreateTable(table).compile(dialect=dialect)))
            ddl.extend(str(CreateIndex(index).compile(dialect=dialect)) for index in table.indexes)
    return ";".join(ddl)


def test_telegram_bindings_and_ledger_migration_creates_only_the_new_tables():
    # contacts, notification_deliveries and checkin_instances belong to 0004; this migration adds
    # what only the telegram work needs, plus the dispatcher's composite ledger indexes.
    migration = MIGRATION.with_name("0008_telegram_bindings_and_ledger.sql")
    ledger = Base.metadata.tables["notification_deliveries"]
    composite = ";".join(
        str(CreateIndex(index).compile(dialect=postgresql.dialect()))
        for index in sorted(ledger.indexes, key=lambda i: i.name)
        if len(index.columns) > 1
    )
    expected = migration_ddl({"telegram_chat_bindings", "telegram_updates", "delivery_attempts"})
    assert statements(migration.read_text()) == statements(expected + ";" + composite)


def test_telegram_alignment_migration_only_relaxes_and_adds():
    # Rows that already exist stay valid: nullable columns, a CHECK that NULL passes (and that
    # the profile's stricter phone pattern satisfies), and a new nullable column.
    migration = MIGRATION.with_name("0009_contacts_telegram_alignment.sql")
    assert statements(migration.read_text()) == {
        "ALTER TABLE contacts ALTER COLUMN phone_e164 DROP NOT NULL",
        "ALTER TABLE contacts ALTER COLUMN relationship DROP NOT NULL",
        "ALTER TABLE contacts ADD CONSTRAINT ck_contacts_phone_e164 "
        "CHECK (phone_e164 ~ '^[+][1-9][0-9]{6,14}$')",
        "ALTER TABLE checkin_instances ADD COLUMN incident JSONB",
    }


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
