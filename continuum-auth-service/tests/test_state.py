def test_state_starts_empty_at_version_one(client, auth):
    client.post("/v1/session", headers=auth, json={"member_ref": "mem_7e039585"})

    response = client.get("/v1/state", headers=auth)

    assert response.status_code == 200
    assert response.json()["data"] == {}
    assert response.json()["version"] == 1


def test_state_update_increments_version(client, auth):
    client.post("/v1/session", headers=auth, json={"member_ref": "mem_7e039585"})

    response = client.put(
        "/v1/state",
        headers=auth,
        json={"data": {"step": "profile", "medications": ["Kardégic"]}, "version": 1},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 2
    assert body["data"]["step"] == "profile"

    current = client.get("/v1/state", headers=auth).json()
    assert current["version"] == 2
    assert current["data"]["medications"] == ["Kardégic"]


def test_stale_state_write_returns_conflict(client, auth):
    client.post("/v1/session", headers=auth, json={"member_ref": "mem_7e039585"})
    client.put(
        "/v1/state",
        headers=auth,
        json={"data": {"step": "profile"}, "version": 1},
    )

    stale = client.put(
        "/v1/state",
        headers=auth,
        json={"data": {"step": "documents"}, "version": 1},
    )

    assert stale.status_code == 409
    assert stale.json()["reason"] == "version_conflict"
    assert stale.json()["current_version"] == 2
    assert client.get("/v1/state", headers=auth).json()["data"] == {"step": "profile"}


def test_state_routes_require_a_synced_session(client, auth):
    assert client.get("/v1/state", headers=auth).status_code == 404
    assert (
        client.put(
            "/v1/state", headers=auth, json={"data": {}, "version": 1}
        ).status_code
        == 404
    )
