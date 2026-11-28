"""The committed OpenAPI snapshot is the contract the React Native app reads."""

import json
from pathlib import Path

SNAPSHOT = Path(__file__).parents[1] / "openapi.json"


def schema(client) -> dict:
    return client.get("/openapi.json").json()


def test_the_snapshot_is_up_to_date(client):
    # To regenerate: python -m scripts.export_openapi
    assert json.loads(SNAPSHOT.read_text()) == schema(client)


def test_errors_are_documented_with_the_envelope_only(client):
    document = schema(client)
    assert "HTTPValidationError" not in document["components"]["schemas"]
    put = document["paths"]["/v1/members/{ref}/profile"]["put"]
    for status in ("400", "401", "403", "409", "422", "503"):
        ref = put["responses"][status]["content"]["application/json"]["schema"]["$ref"]
        assert ref.endswith("/ErrorView")


def test_member_routes_declare_the_bearer(client):
    paths = schema(client)["paths"]
    for path, operations in paths.items():
        if path.startswith("/v1/members/"):
            for operation in operations.values():
                assert operation["security"] == [{"HTTPBearer": []}]


def test_the_app_can_preflight_a_profile_save(make_client):
    client = make_client(CORS_ORIGINS="http://localhost:8081")
    r = client.options(
        "/v1/members/mem_7e039585/profile",
        headers={
            "Origin": "http://localhost:8081",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:8081"
