"""Three patient turns through POST /v1/ai/chat, in process. Nothing is sent.

Fictional patient (Élise, DEMO-001), offline rules instead of a hosted model, and the dry-run
dispatcher. The third trace swaps in a failing model, failing retrieval and a failing sender.

Run from backend/:

    uv run --python 3.12 --with-requirements requirements-dev.txt python demo_voice_turns.py
"""

import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services import voice_turn

ELISE = "DEMO-001"
NOW = datetime(2026, 11, 28, 19, 5, tzinfo=ZoneInfo("Europe/Paris"))


class _Down:
    """Stands in for a model, a retriever or a client that is unreachable."""

    mode, name = "hosted", "unreachable"

    def __getattr__(self, _name):
        def fail(*_args, **_kwargs):
            raise ConnectionError("unreachable")

        return fail


def _show(title: str, client: TestClient, headers: dict, text: str, uid: str) -> None:
    service = client.app.state.voice_turn
    before = len(service.world.telegram.outbox)
    response = client.post(
        "/v1/ai/chat", json={"message": text, "utterance_id": uid}, headers=headers
    )
    body = response.json()
    audit = service.engine.audit[(voice_turn.participant_ref(ELISE), uid)]
    sent = service.world.telegram.outbox[before:]

    print(f"\n=== {title} ===")
    print(f"POST /v1/ai/chat  ->  HTTP {response.status_code}   (Élise, 19:05 Europe/Paris)")
    print(f"  patient said   : {text!r}")
    print(f"  patient hears  : {body['reply']!r}")
    print(
        f"  route          : {body['route']}   reply from: {body['reply_source']}, "
        f"model: {body['model']}"
    )
    print(f"  decided by     : {audit['rule']}")
    print(f"  supported by   : {', '.join(audit['sources']) or 'no retrieval used'}")
    if body["actions"]:
        for action in body["actions"]:
            print(
                f"  would contact  : {action['recipient_role']} ({action['recipient']}) "
                f"- {action['action']} - status {action['status']}"
            )
    else:
        print("  would contact  : nobody")
    for item in audit["dispatch"]:
        print(
            f"  dispatcher     : {item['status']} after {item['attempts']} attempt(s)   "
            f"key {item['dedupe_key']}"
        )
    for message in sent:
        print(f"  recorded (dry) : to {message['role']}: {message['text']!r}")
    if not audit["dispatch"]:
        print("  dispatcher     : not called")
    print(f"  conversation   : {body['conversation']['state']}")


def main() -> None:
    settings = Settings(voice_demo_secret=secrets.token_hex(16), log_level="WARNING")
    client = TestClient(create_app(settings))
    service = voice_turn.VoiceTurnService(settings)
    service.clock = lambda: NOW
    client.app.state.voice_turn = service
    token = voice_turn.demo_token(
        settings.voice_demo_secret.get_secret_value(), voice_turn.participant_ref(ELISE)
    )
    headers = {"Authorization": f"Bearer {token}"}
    health = client.get("/v1/ai/health").json()
    print(
        f"model mode: {health['model_mode']}   dispatch: {health['dispatch']}   "
        "patients: fictional"
    )

    _show("1. Medication question", client, headers, "What time is my evening medicine?", "demo-1")
    _show("2. Callback request", client, headers, "Could my daughter call me?", "demo-2")

    # 3. The same endpoint with the model, retrieval and the sender all failing.
    from screening.contract import World
    from screening.evening import DryRunTelegram
    from screening.turn import TurnEngine

    failing = DryRunTelegram(fail_times={f"{ELISE}-FAM": 99, f"{ELISE}-CARE": 99})
    service.world = World(telegram=failing)
    service.engine = TurnEngine(service.world, model=_Down(), index=_Down())
    _show(
        "3. Emergency while the model, retrieval and Telegram are down",
        client,
        headers,
        "I have a fever and I can barely breathe.",
        "demo-3",
    )
    print("\nNothing was sent: every message above was recorded by the dry-run sender or failed.")


if __name__ == "__main__":
    main()
