"""Contract 6.2 and 6.3: the profile the patient chose to save."""

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import JsonFormatter
from app.models.idempotency import IdempotencyKey
from app.models.member import Member
from app.services import idempotency, profiles

REF = "mem_7e039585"
OTHER = "mem_00000001"
URL = f"/v1/members/{REF}/profile"

# Made-up patient, in the shape sent by the app's `profileToPayload`.
PAYLOAD = {
    "display_name": "Jeanne",
    "birth_year": 1942,
    "weight_kg": 62,
    "surgery": "Prothèse de hanche",
    "surgery_date": "20 novembre",
    "mobility": "aide",
    "lives_with": "famille",
    "conditions": ["HTA"],
    "medications": ["Kardégic", "Lasilix"],
    "gp_name": "Dr Martin",
}


@pytest.fixture
def put(api, as_member):
    def send(data, key: str | None = None, ref: str = REF):
        headers = as_member(ref) | ({"Idempotency-Key": key} if key else {})
        return api.put(f"/v1/members/{ref}/profile", json={"data": data}, headers=headers)

    return send


@pytest.fixture
def read(api, as_member):
    return lambda ref=REF: api.get(f"/v1/members/{ref}/profile", headers=as_member(ref))


@pytest.fixture
def delete(api, as_member):
    return lambda ref=REF: api.delete(f"/v1/members/{ref}/profile", headers=as_member(ref))


def test_a_member_without_profile_is_404(read):
    r = read()
    assert (r.status_code, r.json()["reason"]) == (404, "profile_not_found")


def test_the_app_payload_round_trips_exactly(put, read):
    saved = put(PAYLOAD)
    assert saved.status_code == 200
    assert saved.json()["data"] == PAYLOAD
    assert type(saved.json()["data"]["weight_kg"]) is int
    assert read().json() == saved.json()
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", saved.json()["updated_at"])


def test_put_replaces_so_an_emptied_field_clears(put, read, db_engine):
    put(PAYLOAD)
    kept = {"mobility": "seul", "conditions": [], "medications": []}
    put(kept)
    assert read().json()["data"] == kept
    with Session(db_engine) as session:
        member = session.get(Member, REF)
        assert (member.display_name, member.birth_year) == (None, None)


def test_the_member_row_follows_the_profile(put, db_engine):
    put(PAYLOAD)
    with Session(db_engine) as session:
        member = session.get(Member, REF)
        assert (member.display_name, member.birth_year) == ("Jeanne", 1942)


@pytest.mark.parametrize(
    "change",
    [
        {"birth_year": 1899},
        {"birth_year": datetime.now(UTC).year + 1},
        {"birth_year": "1942"},
        {"weight_kg": 19.9},
        {"weight_kg": 301},
        {"weight_kg": True},
        {"mobility": "marche"},
        {"lives_with": "hotel"},
        {"conditions": ["x"] * 21},
        {"medications": ["x" * 81]},
        {"display_name": "x" * 81},
        {"surgery": "x" * 201},
        {"gp_name": "a\u0000b"},
        {"symptoms": "zz-private"},
    ],
)
def test_invalid_profiles_are_422_and_not_stored(put, read, change):
    r = put(PAYLOAD | change)
    assert (r.status_code, r.json()["reason"]) == (422, "invalid_payload")
    assert "zz-private" not in r.text
    assert read().status_code == 404


def test_limits_are_inclusive(put):
    edge = {"birth_year": 1900, "weight_kg": 300, "conditions": ["x" * 80] * 20}
    assert put(edge).status_code == 200


def test_a_replayed_key_returns_the_first_response_without_writing(put, read):
    key = str(uuid.uuid4())
    first = put(PAYLOAD, key)
    put({"mobility": "fauteuil"})
    replay = put(PAYLOAD, key)
    assert (replay.status_code, replay.json()) == (200, first.json())
    assert read().json()["data"] == {"mobility": "fauteuil"}


def test_a_key_reused_for_another_body_is_409(put):
    key = str(uuid.uuid4())
    put(PAYLOAD, key)
    r = put({"mobility": "seul"}, key)
    assert (r.status_code, r.json()["reason"]) == (409, "idempotency_conflict")


def test_keys_are_scoped_to_a_member(put):
    key = str(uuid.uuid4())
    put(PAYLOAD, key)
    r = put({"mobility": "seul"}, key, ref=OTHER)
    assert (r.status_code, r.json()["data"]) == (200, {"mobility": "seul"})


def test_a_key_must_be_a_uuid(put):
    assert put(PAYLOAD, "not-a-uuid").status_code == 422


def test_keys_expire_after_24_hours_and_are_purged(put, read, db_engine, monkeypatch):
    key = str(uuid.uuid4())
    put(PAYLOAD, key)
    later = datetime.now(UTC) + timedelta(hours=24, seconds=1)
    monkeypatch.setattr(idempotency, "utcnow", lambda: later)
    assert put({"mobility": "seul"}, key).status_code == 200
    assert read().json()["data"] == {"mobility": "seul"}
    with Session(db_engine) as session:
        assert len(session.scalars(select(IdempotencyKey)).all()) == 1


def test_profile_routes_are_protected(api, as_member):
    assert api.get(URL).status_code == 401
    assert api.put(URL, json={"data": {"mobility": "zz"}}).status_code == 401
    assert api.get(URL, headers=as_member(OTHER)).status_code == 403
    r = api.put(URL, json={"data": PAYLOAD}, headers=as_member(OTHER))
    assert r.status_code == 403


def test_deleting_a_profile_clears_it(put, read, delete):
    put(PAYLOAD)
    r = delete()
    assert r.json() == {"deleted": True}
    assert read().status_code == 404


def test_deleting_an_already_deleted_profile_is_still_200(delete, read):
    assert delete().json() == {"deleted": True}
    assert read().status_code == 404


def test_delete_also_clears_the_member_row(put, delete, db_engine):
    put(PAYLOAD)
    delete()
    with Session(db_engine) as session:
        member = session.get(Member, REF)
        assert (member.display_name, member.birth_year) == (None, None)


def test_delete_is_protected(api, as_member):
    assert api.delete(URL).status_code == 401
    assert api.delete(URL, headers=as_member(OTHER)).status_code == 403


def test_delete_logs_no_ref(put, delete, caplog):
    put(PAYLOAD)
    with caplog.at_level(logging.DEBUG, logger="continuum"):
        delete()
    lines = [JsonFormatter().format(r) for r in caplog.records if r.name.startswith("continuum")]
    logs = "\n".join(lines)
    assert "profile deleted" in logs
    for private in (REF, "Jeanne"):
        assert private not in logs


def test_authentication_comes_before_the_database(make_client):
    client = make_client()
    assert client.get(URL).status_code == 401


def test_logs_hold_no_profile_value_nor_ref(put, read, caplog):
    with caplog.at_level(logging.DEBUG, logger="continuum"):
        put(PAYLOAD, str(uuid.uuid4()))
        read()
    lines = [JsonFormatter().format(r) for r in caplog.records if r.name.startswith("continuum")]
    logs = "\n".join(lines)
    assert "profile replaced" in logs
    for private in (REF, "Jeanne", "Kardégic", "HTA", "Martin", "hanche"):
        assert private not in logs


def test_a_concurrent_twin_request_gets_the_winner_response(put, db_engine, monkeypatch):
    """The same key is stored by another request between our lookup and our commit."""
    key = uuid.uuid4()
    winner = {"data": {"mobility": "seul"}, "updated_at": "2026-11-28T09:30:00Z"}
    lookup = idempotency.replay

    def lose_the_race(session, member_ref, key_, request_hash):
        monkeypatch.setattr(idempotency, "replay", lookup)
        with Session(db_engine) as other:
            idempotency.remember(other, member_ref, key_, request_hash, winner)
            other.commit()
        return None

    monkeypatch.setattr(idempotency, "replay", lose_the_race)
    r = put({"mobility": "seul"}, str(key))
    assert (r.status_code, r.json()) == (200, winner)


@pytest.mark.parametrize(
    "stored",
    [
        datetime(2026, 11, 28, 9, 30),  # SQLite drops the timezone
        datetime(2026, 11, 28, 9, 30, tzinfo=UTC),
        # PostgreSQL answers in the session timezone.
        datetime(2026, 11, 28, 10, 30, tzinfo=timezone(timedelta(hours=1))),
    ],
)
def test_timestamps_are_returned_in_utc_whatever_the_database_returns(stored):
    assert profiles.timestamp(stored) == "2026-11-28T09:30:00Z"
