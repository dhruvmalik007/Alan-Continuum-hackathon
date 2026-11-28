"""The CI Postgres job uses this to confirm migrations/ produced what the models declare."""

from sqlalchemy import Column, MetaData, String, Table, create_engine
from sqlalchemy.pool import StaticPool

from app.models import Base
from scripts.check_schema import differences


def make_engine():
    return create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )


def test_no_differences_when_the_schema_matches_the_models(db_engine):
    assert differences(db_engine) == []


def test_flags_missing_tables():
    engine = make_engine()
    Base.metadata.create_all(engine, tables=[Base.metadata.tables["members"]])

    errors = differences(engine)

    assert any("missing table: profiles" in error for error in errors)
    assert any("missing table: documents" in error for error in errors)


def test_flags_a_missing_index():
    engine = make_engine()
    metadata = MetaData()
    documents = Base.metadata.tables["documents"]
    bare_columns = [
        Column(column.name, column.type, primary_key=column.primary_key)
        for column in documents.columns
    ]
    bare_documents = Table("documents", metadata, *bare_columns)
    bare_documents.create(engine)

    errors = differences(engine)

    assert any(
        "documents: missing index ix_documents_member_ref_created_at" in error for error in errors
    )


def test_flags_a_missing_foreign_key():
    engine = make_engine()
    metadata = MetaData()
    Table("members", metadata, Column("member_ref", String(12), primary_key=True))
    Table("profiles", metadata, Column("member_ref", String(12), primary_key=True))
    metadata.create_all(engine)

    errors = differences(engine)

    assert any("profiles: missing foreign key to members" in error for error in errors)
