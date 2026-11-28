import pytest

from app.core.security import AuthError, Claims, DevVerifier


def test_claims_require_sub_email_and_id_token_use():
    claims = Claims.from_payload(
        {
            "sub": "sub-1",
            "email": "jeanne@example.test",
            "name": "Jeanne",
            "token_use": "id",
        }
    )

    assert claims.sub == "sub-1"
    assert claims.email == "jeanne@example.test"
    assert claims.name == "Jeanne"


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "jeanne@example.test", "token_use": "id"},
        {"sub": "sub-1", "token_use": "id"},
        {"sub": "sub-1", "email": "jeanne@example.test"},
        {"sub": "sub-1", "email": "jeanne@example.test", "token_use": "access"},
    ],
)
def test_claims_reject_incomplete_or_access_tokens(payload):
    with pytest.raises(AuthError):
        Claims.from_payload(payload)


def test_claims_do_not_include_raw_token_material():
    claims = Claims.from_payload(
        {"sub": "sub-1", "email": "jeanne@example.test", "token_use": "id"}
    )

    assert "token" not in repr(claims).lower()
    assert "sub-1" not in repr(claims)


def test_dev_verifier_derives_a_stable_subject_from_the_token():
    verifier = DevVerifier("local-token")

    first = verifier.verify("local-token")
    second = verifier.verify("local-token")

    assert first.sub == second.sub
    assert first.sub.startswith("dev-")
    assert first.email == "dev@localhost"
    with pytest.raises(AuthError):
        verifier.verify("not-the-token")


def test_dev_verifier_allows_member_scoped_tokens_as_distinct_users():
    verifier = DevVerifier("local-token")

    first = verifier.verify("local-token:mem_e35850fd")
    second = verifier.verify("local-token:mem_12345678")

    assert first.sub != second.sub
    assert first.sub.startswith("dev-")
    with pytest.raises(AuthError):
        verifier.verify("local-token-other")
