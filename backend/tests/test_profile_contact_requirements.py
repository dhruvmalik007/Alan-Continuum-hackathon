"""The database lets a Telegram relative exist without a phone or a relationship, so the
profile write is now the only thing that makes them mandatory for the contacts it saves."""

import pytest
from pydantic import ValidationError

from app.views.profile import ContactData

CONTACT = {
    "role": "family_member",
    "full_name": "Proche fictif",
    "relationship": "fille",
    "phone_e164": "+33639980001",
    "uses_telegram": True,
    "sharing_authorized": True,
}


def test_a_profile_contact_with_a_phone_and_a_relationship_is_accepted():
    assert ContactData.model_validate(CONTACT).phone_e164 == "+33639980001"


@pytest.mark.parametrize("missing", ["phone_e164", "relationship"])
def test_a_profile_contact_must_carry_a_phone_and_a_relationship(missing):
    payload = {key: value for key, value in CONTACT.items() if key != missing}
    with pytest.raises(ValidationError):
        ContactData.model_validate(payload)


@pytest.mark.parametrize("empty", [None, ""])
def test_a_profile_contact_cannot_blank_its_phone(empty):
    with pytest.raises(ValidationError):
        ContactData.model_validate(CONTACT | {"phone_e164": empty})
