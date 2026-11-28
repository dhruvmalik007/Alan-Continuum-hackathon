"""POST /telegram/webhook: the secret gate, replay guard and one reply per branch.

Every payload is made up. The sender is a fake: no test touches the network.
"""

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dependencies import get_session, get_telegram_sender
from app.models.enrollment_support import Contact
from app.models.telegram import TelegramChatBinding, TelegramInvitation, TelegramUpdate
from app.services import pairing, telegram_webhook

URL = "/telegram/webhook"
SECRET = "test-only-webhook-secret"
HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 424242001
OTHER_CHAT_ID = 424242002
REF = "mem_00000001"
OTHER_REF = "mem_00000002"


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    def send_message(self, chat_id: int, text: str) -> bool:
        self.sent.append((chat_id, text))
        return True


class Hook:
    def __init__(self, client, sender: FakeSender, engine) -> None:
        self.client, self.sender, self.engine = client, sender, engine

    def post(self, update: dict, secret: str | None = SECRET):
        headers = {} if secret is None else {HEADER: secret}
        return self.client.post(URL, json=update, headers=headers)

    def count(self, model) -> int:
        with Session(self.engine) as session:
            return session.scalar(select(func.count()).select_from(model))


def message(update_id: int, text: str, chat_type: str = "private", chat_id: int = CHAT_ID):
    return {
        "update_id": update_id,
        "message": {"message_id": 1, "chat": {"id": chat_id, "type": chat_type}, "text": text},
    }


@pytest.fixture
def hook(make_client, db_engine):
    client = make_client(TELEGRAM_WEBHOOK_SECRET=SECRET)
    sender = FakeSender()

    def session():
        with Session(db_engine, expire_on_commit=False) as s:
            yield s

    client.app.dependency_overrides[get_session] = session
    client.app.dependency_overrides[get_telegram_sender] = lambda: sender
    return Hook(client, sender, db_engine)


def test_a_wrong_secret_is_rejected_without_side_effects(hook):
    response = hook.post(message(1, "/aide"), secret="not-the-secret")
    assert response.status_code == 403
    assert hook.sender.sent == []
    assert hook.count(TelegramUpdate) == 0


def test_a_missing_secret_header_is_rejected_without_side_effects(hook):
    response = hook.post(message(1, "/aide"), secret=None)
    assert response.status_code == 403
    assert hook.sender.sent == []
    assert hook.count(TelegramUpdate) == 0


def test_the_webhook_fails_closed_when_the_server_has_no_secret(make_client, db_engine):
    client = make_client()
    sender = FakeSender()
    client.app.dependency_overrides[get_telegram_sender] = lambda: sender
    for header in ({}, {HEADER: ""}, {HEADER: SECRET}):
        response = client.post(URL, json=message(1, "/aide"), headers=header)
        assert response.status_code == 403
    assert sender.sent == []


def test_the_secret_is_checked_before_the_body_is_read(hook):
    response = hook.client.post(URL, content=b"not json", headers={HEADER: "wrong"})
    assert response.status_code == 403


def test_a_valid_secret_is_acknowledged_with_ok_true(hook):
    response = hook.post({"update_id": 7, "edited_message": {"message_id": 1}})
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_an_unreadable_body_with_a_valid_secret_is_acknowledged_and_ignored(hook):
    response = hook.client.post(URL, content=b"not json", headers={HEADER: SECRET})
    assert response.json() == {"ok": True}
    assert hook.sender.sent == []


def test_dispatch_defaults_to_dry_run_and_live_needs_a_bot_token(make_client):
    from app.core.config import Settings
    from app.services.telegram_sender import DryRunSender

    assert Settings().telegram_dispatch == "dry_run"
    client = make_client()
    assert isinstance(get_telegram_sender(client.app.state.settings), DryRunSender)
    with pytest.raises(ValidationError):
        make_client(TELEGRAM_DISPATCH="loud")
    with pytest.raises(ValidationError):
        make_client(TELEGRAM_DISPATCH="live")


def test_dry_run_sender_sends_nothing_and_does_not_log_the_text(caplog):
    import logging

    from app.services.telegram_sender import DryRunSender

    with caplog.at_level(logging.DEBUG, logger="continuum"):
        assert DryRunSender().send_message(CHAT_ID, "texte confidentiel fictif") is True
    logs = " ".join(r.getMessage() for r in caplog.records)
    assert "dry_run" in logs
    assert "confidentiel" not in logs
    assert str(CHAT_ID) not in logs


def test_the_same_update_id_is_processed_once(hook):
    update = message(5, "/aide")
    assert hook.post(update).json() == {"ok": True}
    assert hook.post(update).json() == {"ok": True}
    assert len(hook.sender.sent) == 1
    assert hook.count(TelegramUpdate) == 1


def test_the_update_ledger_keeps_a_hash_and_never_the_text(hook, db_engine):
    import hashlib
    import json

    update = message(6, "texte libre fictif")
    hook.client.post(URL, content=json.dumps(update), headers={HEADER: SECRET})
    with Session(db_engine) as session:
        row = session.scalars(select(TelegramUpdate)).one()
    assert row.update_id == 6
    assert row.payload_hash == hashlib.sha256(json.dumps(update).encode()).hexdigest()
    assert row.status == "processed"
    assert row.processed_at is not None
    assert "libre" not in repr(row.__dict__)


def test_an_update_that_failed_midway_is_not_ignored_when_telegram_resends_it(hook, monkeypatch):
    real = telegram_webhook.reply_for
    calls = []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("simulated crash after the replay guard was written")
        return real(*args, **kwargs)

    monkeypatch.setattr(telegram_webhook, "reply_for", flaky)
    first = hook.post(message(8, "/aide"))
    assert first.status_code == 500
    assert hook.count(TelegramUpdate) == 0
    assert hook.sender.sent == []
    second = hook.post(message(8, "/aide"))
    assert second.json() == {"ok": True}
    assert len(hook.sender.sent) == 1
    assert hook.count(TelegramUpdate) == 1


def test_a_failed_send_is_acknowledged_and_recorded_by_status(hook, db_engine):
    hook.sender.send_message = lambda chat_id, text: False
    assert hook.post(message(9, "/aide")).json() == {"ok": True}
    with Session(db_engine) as session:
        assert session.scalars(select(TelegramUpdate)).one().status == "send_failed"
    # The update is settled: a redelivery does not try again.
    assert hook.post(message(9, "/aide")).json() == {"ok": True}


def invite(engine, member_ref: str = REF) -> str:
    with Session(engine) as session:
        return pairing.pair(session, member_ref, "test-only-secret-0123456789-abcdef", None).code


def rows(engine, model) -> list:
    with Session(engine) as session:
        return list(session.scalars(select(model)))


def test_start_with_a_valid_code_links_the_chat_and_replies(hook, db_engine):
    code = invite(db_engine)
    assert hook.post(message(10, f"/start {code}")).json() == {"ok": True}
    contact = rows(db_engine, Contact)[0]
    assert (contact.member_ref, contact.role) == (REF, "family_member")
    assert contact.uses_telegram is True
    assert contact.bot_started_at is not None
    # Starting the bot from the invitation is the relative's own act: it is their opt-in.
    assert contact.recipient_opt_in is True and contact.opted_in_at is not None
    assert contact.phone_e164 is None
    binding = rows(db_engine, TelegramChatBinding)[0]
    assert binding.contact_id == contact.contact_id
    assert (binding.chat_id, binding.chat_type, binding.verified) == (CHAT_ID, "private", True)
    assert binding.revoked_at is None
    assert rows(db_engine, TelegramInvitation)[0].used_at is not None
    assert hook.sender.sent == [(CHAT_ID, telegram_webhook.START_OK)]
    assert code not in telegram_webhook.START_OK and REF not in telegram_webhook.START_OK


def test_start_accepts_the_bot_username_suffix_of_a_command(hook, db_engine):
    code = invite(db_engine)
    hook.post(message(10, f"/start@continuum_test_bot {code}"))
    assert len(rows(db_engine, TelegramChatBinding)) == 1


def test_start_creates_a_contact_with_the_fixed_name_and_no_phone_or_relationship(hook, db_engine):
    # The profile write requires a phone and a relationship; a relative who arrives by /start
    # has neither yet, and the merged schema has to accept that row.
    hook.post(message(10, f"/start {invite(db_engine)}"))
    contact = rows(db_engine, Contact)[0]
    assert contact.full_name == "Proche"
    assert contact.relationship is None and contact.phone_e164 is None
    assert contact.sharing_authorized is False and contact.sharing_scope == []


def test_a_used_code_links_nothing_the_second_time(hook, db_engine):
    code = invite(db_engine)
    hook.post(message(10, f"/start {code}"))
    hook.post(message(11, f"/start {code}", chat_id=OTHER_CHAT_ID))
    assert len(rows(db_engine, Contact)) == 1
    assert len(rows(db_engine, TelegramChatBinding)) == 1
    assert hook.sender.sent[-1] == (OTHER_CHAT_ID, telegram_webhook.START_INVALID)


def test_an_unknown_or_expired_code_gets_a_polite_reply_and_no_link(hook, db_engine, monkeypatch):
    from datetime import timedelta

    code = invite(db_engine)
    now = pairing.utcnow()
    monkeypatch.setattr(pairing, "utcnow", lambda: now + timedelta(days=2))
    hook.post(message(10, f"/start {code}"))
    hook.post(message(11, "/start inconnu-fictif-0123456789"))
    hook.post(message(12, "/start " + "x" * 300))
    assert rows(db_engine, Contact) == []
    assert rows(db_engine, TelegramChatBinding) == []
    assert [text for _, text in hook.sender.sent] == [telegram_webhook.START_INVALID] * 3


def test_start_without_a_code_answers_with_the_help(hook):
    hook.post(message(10, "/start"))
    assert hook.sender.sent == [(CHAT_ID, telegram_webhook.HELP_REPLY)]


@pytest.mark.parametrize("chat_type", ["group", "supergroup", "channel"])
def test_start_from_a_group_is_refused_and_links_nothing(hook, db_engine, chat_type):
    code = invite(db_engine)
    hook.post(message(10, f"/start {code}", chat_type=chat_type, chat_id=-1001))
    assert rows(db_engine, Contact) == []
    assert rows(db_engine, TelegramChatBinding) == []
    assert rows(db_engine, TelegramInvitation)[0].used_at is None
    assert hook.sender.sent == [(-1001, telegram_webhook.GROUP_REFUSED)]


def test_a_chat_that_is_already_linked_keeps_the_new_code_unused(hook, db_engine):
    hook.post(message(10, f"/start {invite(db_engine)}"))
    second = invite(db_engine)
    hook.post(message(11, f"/start {second}"))
    assert hook.sender.sent[-1] == (CHAT_ID, telegram_webhook.START_ALREADY)
    unused = [i for i in rows(db_engine, TelegramInvitation) if i.used_at is None]
    assert len(unused) == 1


def test_a_second_chat_cannot_take_over_a_member_whose_relative_is_linked(hook, db_engine):
    hook.post(message(10, f"/start {invite(db_engine)}"))
    hook.post(message(11, f"/start {invite(db_engine)}", chat_id=OTHER_CHAT_ID))
    assert hook.sender.sent[-1] == (OTHER_CHAT_ID, telegram_webhook.START_CONFLICT)
    assert len(rows(db_engine, Contact)) == 1
    assert [b.chat_id for b in rows(db_engine, TelegramChatBinding)] == [CHAT_ID]


def test_a_failure_while_binding_leaves_no_contact_and_the_code_usable(
    hook, db_engine, monkeypatch
):
    from app.services import telegram_bindings

    code = invite(db_engine)

    def boom(*args, **kwargs):
        raise RuntimeError("simulated crash after the contact was added")

    real = telegram_bindings.create_binding
    monkeypatch.setattr(telegram_bindings, "create_binding", boom)
    assert hook.post(message(10, f"/start {code}")).status_code == 500
    assert rows(db_engine, Contact) == []
    assert rows(db_engine, TelegramInvitation)[0].used_at is None
    assert rows(db_engine, TelegramUpdate) == []
    monkeypatch.setattr(telegram_bindings, "create_binding", real)
    assert hook.post(message(10, f"/start {code}")).json() == {"ok": True}
    assert len(rows(db_engine, Contact)) == 1
    assert len(rows(db_engine, TelegramChatBinding)) == 1


def test_a_database_conflict_while_binding_rolls_back_the_invitation_too(
    hook, db_engine, monkeypatch
):
    """A real constraint failure at flush time, after the invitation was consumed and the
    contact added: none of it may survive."""
    from datetime import UTC, datetime

    from app.models.member import Member
    from app.services import telegram_bindings

    now = datetime.now(UTC)
    with Session(db_engine) as session:
        session.add(Member(member_ref=OTHER_REF, created_at=now, updated_at=now))
        # No relationship links the models, so only an explicit flush orders the member first.
        session.flush()
        session.add(
            Contact(
                contact_id="C" * 26,
                member_ref=OTHER_REF,
                role="family_member",
                full_name="Proche fictif",
            )
        )
        session.flush()
        session.add(
            TelegramChatBinding(
                binding_id="B" * 26,
                contact_id="C" * 26,
                chat_id=OTHER_CHAT_ID,
                chat_ref="cref_taken",
                chat_type="private",
            )
        )
        session.commit()
    code = invite(db_engine)
    monkeypatch.setattr(telegram_bindings, "new_chat_ref", lambda: "cref_taken")
    assert hook.post(message(10, f"/start {code}")).status_code == 500
    assert len(rows(db_engine, Contact)) == 1
    assert rows(db_engine, TelegramInvitation)[0].used_at is None
    assert rows(db_engine, TelegramUpdate) == []


def test_stop_revokes_the_binding_and_the_opt_in(hook, db_engine):
    from app.services import telegram_bindings

    hook.post(message(10, f"/start {invite(db_engine)}"))
    ref = rows(db_engine, TelegramChatBinding)[0].chat_ref
    assert hook.post(message(11, "/stop")).json() == {"ok": True}
    binding = rows(db_engine, TelegramChatBinding)[0]
    contact = rows(db_engine, Contact)[0]
    assert binding.revoked_at is not None
    assert contact.recipient_opt_in is False
    with Session(db_engine) as session:
        assert telegram_bindings.chat_id_for_dispatch_only(session, ref) is None
    assert hook.sender.sent[-1] == (CHAT_ID, telegram_webhook.STOP_OK)


def test_stop_is_idempotent(hook, db_engine):
    hook.post(message(10, f"/start {invite(db_engine)}"))
    hook.post(message(11, "/stop"))
    first = rows(db_engine, TelegramChatBinding)[0].revoked_at
    hook.post(message(12, "/stop"))
    assert rows(db_engine, TelegramChatBinding)[0].revoked_at == first
    assert rows(db_engine, Contact)[0].recipient_opt_in is False
    assert [text for _, text in hook.sender.sent[1:]] == [telegram_webhook.STOP_OK] * 2


def test_stop_from_an_unlinked_chat_changes_nothing_and_still_answers(hook, db_engine):
    hook.post(message(10, "/stop"))
    assert rows(db_engine, Contact) == []
    assert rows(db_engine, TelegramChatBinding) == []
    assert hook.sender.sent == [(CHAT_ID, telegram_webhook.STOP_OK)]


def test_stop_in_a_group_does_not_touch_the_private_link(hook, db_engine):
    hook.post(message(10, f"/start {invite(db_engine)}"))
    hook.post(message(11, "/stop", chat_type="group", chat_id=-1001))
    assert rows(db_engine, TelegramChatBinding)[0].revoked_at is None
    assert rows(db_engine, Contact)[0].recipient_opt_in is True
    assert hook.sender.sent[-1] == (-1001, telegram_webhook.GROUP_REFUSED)


def test_a_relative_who_stopped_can_link_again_with_a_new_code(hook, db_engine):
    hook.post(message(10, f"/start {invite(db_engine)}"))
    old_ref = rows(db_engine, TelegramChatBinding)[0].chat_ref
    hook.post(message(11, "/stop"))
    hook.post(message(12, f"/start {invite(db_engine)}"))
    contacts = rows(db_engine, Contact)
    bindings = rows(db_engine, TelegramChatBinding)
    assert len(contacts) == 1 and len(bindings) == 1
    assert bindings[0].revoked_at is None and bindings[0].chat_ref != old_ref
    assert contacts[0].recipient_opt_in is True
    assert hook.sender.sent[-1] == (CHAT_ID, telegram_webhook.START_OK)


def test_aide_answers_with_the_fixed_help(hook):
    hook.post(message(10, "/aide"))
    hook.post(message(11, "/aide@continuum_test_bot"))
    assert hook.sender.sent == [(CHAT_ID, telegram_webhook.HELP_REPLY)] * 2


def test_frequence_says_the_setting_is_not_available_yet(hook, db_engine):
    hook.post(message(10, "/frequence"))
    assert hook.sender.sent == [(CHAT_ID, telegram_webhook.FREQUENCY_UNAVAILABLE)]
    assert "pas encore disponible" in telegram_webhook.FREQUENCY_UNAVAILABLE
    assert rows(db_engine, Contact) == []


@pytest.mark.parametrize(
    "text", ["/inconnue", "/frequence quotidien", "bonjour secret-fictif-42", "/", None]
)
def test_an_unknown_command_or_free_text_gets_the_help_and_is_never_echoed(hook, text):
    update = message(10, text or "")
    if text is None:
        del update["message"]["text"]
    hook.post(update)
    (chat_id, reply) = hook.sender.sent[0]
    assert chat_id == CHAT_ID
    assert reply in (telegram_webhook.HELP_REPLY, telegram_webhook.FREQUENCY_UNAVAILABLE)
    assert "secret-fictif" not in reply and "inconnue" not in reply


def test_every_branch_sends_exactly_one_reply(hook, db_engine):
    code = invite(db_engine)
    branches = [
        message(1, f"/start {code}"),  # start ok
        message(2, "/start invalide-fictif-0123456789"),  # start invalid
        message(3, f"/start {invite(db_engine)}", chat_type="group", chat_id=-5),  # start group
        message(4, "/stop"),
        message(5, "/aide"),
        message(6, "/frequence"),
        message(7, "/inconnue"),
        message(8, "texte libre fictif"),
    ]
    for number, update in enumerate(branches, start=1):
        hook.post(update)
        assert len(hook.sender.sent) == number, update


def test_a_full_start_leaves_nothing_sensitive_in_the_logs(hook, db_engine, caplog):
    import logging

    from app.core.logging import JsonFormatter

    code = invite(db_engine)
    with caplog.at_level(logging.DEBUG):
        hook.post(message(10, f"/start {code}"))
        hook.post(message(11, "/aide"))
        hook.post(message(12, "/stop"))
        hook.post(message(13, "texte libre fictif"), secret="not-the-secret")
        hook.post(message(14, "/start court-fictif"))
        hook.post(message(15, "/start inconnu-fictif-0123456789"))
        hook.client.post(URL, content=b"corps-fictif-illisible", headers={HEADER: SECRET})
    assert caplog.records
    logs = "\n".join(JsonFormatter().format(r) for r in caplog.records)
    for private in (code, str(CHAT_ID), SECRET, "not-the-secret", REF, "libre fictif", "/start"):
        assert private not in logs, private
    for private in ("court-fictif", "inconnu-fictif", "corps-fictif"):
        assert private not in logs, private
    assert "continuum" in logs
