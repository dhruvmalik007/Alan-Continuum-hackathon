def test_session_requires_a_bearer_token(client):
    response = client.post("/v1/session", json={})

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_invalid_token_is_rejected(client):
    response = client.post(
        "/v1/session",
        headers={"Authorization": "Bearer nope"},
        json={},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


def test_session_syncs_user_and_returns_one_state(client, auth):
    response = client.post(
        "/v1/session",
        headers=auth,
        json={"member_ref": "mem_7e039585", "display_name": "Jeanne"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == "jeanne@example.test"
    assert body["user"]["display_name"] == "Jeanne"
    assert body["user"]["member_ref"] == "mem_7e039585"
    assert body["session"]["revoked_at"] is None
    assert body["state"] == {
        "data": {},
        "version": 1,
        "updated_at": body["state"]["updated_at"],
    }

    again = client.post(
        "/v1/session",
        headers=auth,
        json={"member_ref": "mem_7e039585", "display_name": "Jeanne"},
    ).json()

    assert again["user"]["id"] == body["user"]["id"]
    assert again["session"]["id"] == body["session"]["id"]
    assert again["state"]["version"] == 1


def test_me_returns_the_synced_user(client, auth):
    client.post("/v1/session", headers=auth, json={"member_ref": "mem_7e039585"})

    response = client.get("/v1/me", headers=auth)

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["member_ref"] == "mem_7e039585"
    assert body["state_version"] == 1


def test_session_get_requires_a_synced_user(client, auth):
    assert client.get("/v1/session", headers=auth).status_code == 404


def test_session_can_be_revoked_and_reactivated(client, auth):
    client.post("/v1/session", headers=auth, json={"member_ref": "mem_7e039585"})

    assert client.delete("/v1/session", headers=auth).status_code == 204
    assert client.get("/v1/session", headers=auth).status_code == 401

    again = client.post(
        "/v1/session", headers=auth, json={"member_ref": "mem_7e039585"}
    )
    assert again.status_code == 200
    assert again.json()["session"]["revoked_at"] is None


def test_a_member_ref_cannot_be_claimed_by_two_cognito_subjects(
    client, auth, other_auth
):
    first = client.post(
        "/v1/session", headers=auth, json={"member_ref": "mem_7e039585"}
    )
    assert first.status_code == 200

    second = client.post(
        "/v1/session", headers=other_auth, json={"member_ref": "mem_7e039585"}
    )

    assert second.status_code == 409
    assert second.json()["reason"] == "member_ref_conflict"


def test_two_users_are_isolated(client, auth, other_auth):
    client.post("/v1/session", headers=auth, json={"member_ref": "mem_7e039585"})
    client.post("/v1/session", headers=other_auth, json={"member_ref": "mem_c4cee887"})

    client.put(
        "/v1/state",
        headers=auth,
        json={"data": {"step": "profile"}, "version": 1},
    )

    other = client.get("/v1/state", headers=other_auth).json()
    assert other["data"] == {}
    assert other["version"] == 1
