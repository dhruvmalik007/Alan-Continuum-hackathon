"""chat_id is Telegram's identifier: only the dispatcher reads it, others use chat_ref."""

import importlib
import json
import pkgutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.views
from app.models import Contact, Member, TelegramChatBinding
from app.services import telegram_bindings

NOW = datetime(2026, 11, 28, tzinfo=UTC)
CHAT_ID = 4242424242
SNAPSHOT = Path(__file__).parents[1] / "openapi.json"


@pytest.fixture
def session(db_engine):
    with Session(db_engine, expire_on_commit=False) as s:
        s.add(Member(member_ref="mem_00000001", created_at=NOW, updated_at=NOW))
        # The models declare no relationship, so the unit of work does not order the inserts by
        # foreign key: PostgreSQL enforces it, SQLite here does not.
        s.flush()
        for number, contact_id in enumerate(("A" * 26, "B" * 26), start=1):
            s.add(
                Contact(
                    contact_id=contact_id,
                    member_ref="mem_00000001",
                    role=("family_member", "caregiver")[number - 1],
                    full_name="Camille Fictive",
                )
            )
        s.commit()
        yield s


def view_models():
    for module in pkgutil.iter_modules(app.views.__path__):
        namespace = vars(importlib.import_module(f"app.views.{module.name}"))
        for value in namespace.values():
            if isinstance(value, type) and issubclass(value, BaseModel) and value is not BaseModel:
                yield value


def test_no_api_schema_exposes_a_chat_id():
    models = list(view_models())
    assert models, "the schema walk found no view"
    for model in models:
        assert "chat_id" not in json.dumps(model.model_json_schema()), model.__name__


def test_the_published_contract_never_mentions_a_chat_id():
    assert "chat_id" not in SNAPSHOT.read_text()


def test_the_binding_for_a_contact_carries_only_the_chat_ref(session):
    created = telegram_bindings.create_binding(session, "A" * 26, CHAT_ID)
    found = telegram_bindings.get_binding_for_contact(session, "A" * 26)
    # SQLite hands datetimes back naive, so compare identity rather than the whole view.
    assert (found.binding_id, found.contact_id) == (created.binding_id, "A" * 26)
    assert found.chat_ref == created.chat_ref
    assert found.chat_ref.startswith("cref_")
    assert found.verified is True
    assert "chat_id" not in type(found).model_fields
    assert str(CHAT_ID) not in found.model_dump_json()


def test_a_contact_without_a_binding_has_none(session):
    assert telegram_bindings.get_binding_for_contact(session, "A" * 26) is None


def test_chat_refs_are_random_and_do_not_contain_the_chat_id(session):
    first = telegram_bindings.create_binding(session, "A" * 26, CHAT_ID)
    second = telegram_bindings.create_binding(session, "B" * 26, CHAT_ID + 1)
    assert first.chat_ref != second.chat_ref
    for binding in (first, second):
        assert str(CHAT_ID) not in binding.chat_ref
        assert len(binding.chat_ref) >= 20


def test_the_model_repr_hides_the_chat_id_and_shows_the_chat_ref(session):
    telegram_bindings.create_binding(session, "A" * 26, CHAT_ID)
    row = session.query(TelegramChatBinding).one()
    assert str(CHAT_ID) not in repr(row)
    assert row.chat_ref in repr(row)


def test_only_the_dispatcher_lookup_returns_the_chat_id(session):
    binding = telegram_bindings.create_binding(session, "A" * 26, CHAT_ID)
    assert telegram_bindings.chat_id_for_dispatch_only(session, binding.chat_ref) == CHAT_ID


def test_the_dispatcher_lookup_ignores_unknown_and_revoked_bindings(session):
    binding = telegram_bindings.create_binding(session, "A" * 26, CHAT_ID)
    assert telegram_bindings.chat_id_for_dispatch_only(session, "cref_unknown") is None
    session.execute(update(TelegramChatBinding).values(revoked_at=NOW))
    assert telegram_bindings.chat_id_for_dispatch_only(session, binding.chat_ref) is None


def test_the_dispatcher_lookup_ignores_an_unverified_binding(session):
    binding = telegram_bindings.create_binding(session, "A" * 26, CHAT_ID)
    session.execute(update(TelegramChatBinding).values(verified=False))
    assert telegram_bindings.chat_id_for_dispatch_only(session, binding.chat_ref) is None


def test_a_group_chat_cannot_be_bound_and_leaves_no_row(session):
    with pytest.raises(IntegrityError):
        telegram_bindings.create_binding(session, "A" * 26, CHAT_ID, chat_type="group")
    session.rollback()
    assert telegram_bindings.get_binding_for_contact(session, "A" * 26) is None


def test_a_chat_cannot_be_bound_to_two_contacts(session):
    telegram_bindings.create_binding(session, "A" * 26, CHAT_ID)
    with pytest.raises(IntegrityError):
        telegram_bindings.create_binding(session, "B" * 26, CHAT_ID)


def test_a_binding_created_without_commit_can_be_rolled_back(session):
    created = telegram_bindings.create_binding(session, "A" * 26, CHAT_ID, commit=False)
    assert created.verified is True
    session.rollback()
    assert telegram_bindings.get_binding_for_contact(session, "A" * 26) is None
