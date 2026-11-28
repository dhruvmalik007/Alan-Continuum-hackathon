"""Command line for the screening module.

    python3 -m screening run                 audit, screen, write every file
    python3 -m screening run --zip PATH      use this archive
    python3 -m screening run --no-archive    independent demo only
    python3 -m screening dryrun              run the handoff contract's examples
    python3 -m screening intake "cancer independent" --age 78 --role caregiver
    python3 -m screening audit               archive audit only
    python3 -m screening modelcheck          one live call to the configured model
    python3 -m screening say "Could my daughter call me?"     one patient utterance, dry run
    python3 -m screening pair --participant DEMO-001 --role caregiver    pair a real chat
    python3 -m screening say "..." --send    really send, to paired chats only

Model settings are read from the environment, or from a `.env` file in the
working directory (git-ignored). See "Set up a hosted model" in the README.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import APP_VERSION, POLICY_VERSION


def load_dotenv(path: str = ".env") -> list[str]:
    """Read KEY=VALUE lines from .env for variables that are not already set.

    Returns the names it set. Values are never printed or logged.
    """
    file = Path(path)
    if not file.is_file():
        return []
    names = []
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.removeprefix("export ").strip()
        value = value.strip().strip("'\"")
        if key and value and key not in os.environ:
            os.environ[key] = value
            names.append(key)
    return names


def _modelcheck(args) -> int:
    """One real call: extract facts from DEMO-001's invented note."""
    from . import demo, rag

    cfg = rag.provider_settings()
    print(f"provider       : {cfg['provider']}")
    print(f"anthropic SDK  : {'installed' if cfg['sdk_installed'] else 'NOT installed (pip install anthropic)'}")
    print(f"gateway        : {cfg['base_url'] or 'not set (HACKATHON_AI_BASE_URL)'}"
          f"   key: {'set' if cfg['api_key_set'] else 'not set (HACKATHON_AI_KEY)'}")
    print(f"model          : {cfg['haiku_model'] or 'not set (default ' + str(rag.DEFAULT_HAIKU.get(cfg['provider'])) + ')'}")
    print(f"REVIEW_MODEL_ID: {cfg['review_model'] or 'not set (no second pass)'}")
    adapter, reviewer, notes = rag.choose_adapters("hosted")
    for note in notes:
        print(f"note           : {note}")
    if adapter.mode != "hosted":
        print("\nNo hosted model available. Nothing was sent.")
        return 1
    built = demo.build_demo()
    index = rag.build_index(built)
    print(f"\nSending the 4 invented sentences of DEMO-001's note to {adapter.label} ...")
    result = rag.extract_facts("DEMO-001", index, adapter, reviewer)
    if result["adapter_error"]:
        print(f"FAILED: {result['adapter_error']}")
        print("Check the key, the model ID and the provider. Facts stay unknown; screening is unaffected.")
        return 1
    print(f"ok: {len(result['facts'])} facts verified against the source, {len(result['rejected'])} rejected")
    for fact in result["facts"]:
        print(f"  {fact['field']:<18} {fact['value']:<24} {fact['assertion']:<10} {fact['clinical_status']:<10} "
              f"\"{fact['evidence'][0]['span']['text']}\"")
    for item in result["rejected"]:
        print(f"  rejected #{item['index']}: {item['reason']}")
    return 0


_PAIRING_PROBLEMS = {
    "webhook_active": (
        "This bot has a webhook set, so Telegram will not let a laptop poll it. "
        "Pair with a test bot instead, or through the deployed webhook."
    ),
    "bot_token_rejected": "Telegram rejected the bot token. Check TELEGRAM_BOT_TOKEN in .env.",
    "network_error": "Telegram could not be reached. Check the connection and try again.",
    "timeout": "Telegram did not answer in time. Try again.",
}
_NEEDS_TOKEN = (
    "This needs TELEGRAM_BOT_TOKEN in .env: the bot's token from @BotFather. "
    "Nothing was sent."
)


def _bindings_path(args) -> Path:
    from .pipeline import DEFAULT_OUT

    return Path(args.bindings) if args.bindings else DEFAULT_OUT / "restricted" / "telegram_bindings.json"


def _say(args) -> int:
    """One patient utterance through the voice turn. Sends only with --send."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from . import telegram
    from .contract import World
    from .evening import DryRunTelegram
    from .turn import TurnEngine

    sender, paired = DryRunTelegram(), 0
    if args.send:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        if not token:
            print(_NEEDS_TOKEN)
            return 2
        sender = telegram.TelegramBotSender(token)
    world = World(telegram=sender)
    if args.participant not in world.refs:
        print(f"{args.participant} is not one of the demo participants (DEMO-001 to DEMO-010).")
        return 2
    if args.send:
        paired = telegram.apply_bindings(world.demo, telegram.load_bindings(_bindings_path(args)))
    record, ref = world.record(args.participant), world.refs[args.participant]
    name = record["identity"]["preferred_name"]
    now = datetime.now(timezone.utc)
    stamp = now.astimezone(ZoneInfo(record["identity"]["time_zone"])).isoformat(timespec="seconds")
    result = TurnEngine(world).handle(ref, f"sess-{ref}", {
        "utterance_id": "cli-" + now.strftime("%Y%m%dT%H%M%S%f"), "text": args.text, "timestamp": stamp,
        "language": record["identity"]["language"], "is_final": True,
    }, now)
    print(f"{name} ({args.participant}) says: {args.text!r}")
    if not result["accepted"]:
        print(f"Not accepted ({result.get('reject_code')}): this person is not enrolled, so nothing happens.")
        return 1
    print(f"{name} hears: {result['reply']!r}")
    for action in result["actions"]:
        print(f"  message to the {action['recipient_role']} ({action['recipient']}): "
              f"{action['action']} - {action['status']}")
    if not result["actions"]:
        print("  no message")
    if args.send:
        accepted = sum(1 for a in result["actions"] if a["status"] == "provider_accepted")
        print(f"REAL SEND: Telegram accepted {accepted} message(s). Only paired chats can be reached "
              f"({paired} paired so far). Accepted means sent, not read.")
    else:
        print("Dry run: nothing was sent.")
    return 0


def _pair(args) -> int:
    """Pair one real Telegram chat with a demo contact, by invitation link."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from . import telegram
    from .contacts import Onboarding
    from .contract import World
    from .evening import SendError

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print(_NEEDS_TOKEN)
        return 2
    world = World()
    if not world.enrollment.is_enrolled(args.participant):
        print(f"{args.participant} is not an enrolled demo participant, so there is nobody to pair for.")
        return 2
    names = {pid: world.record(pid)["identity"]["preferred_name"] for pid in world.refs}
    path = _bindings_path(args)
    onboarding = Onboarding()
    onboarding.restore(telegram.load_bindings(path))
    sender = telegram.TelegramBotSender(token)

    def now() -> str:
        return datetime.now(ZoneInfo("Europe/Paris")).isoformat(timespec="seconds")

    try:
        bot = sender.call("getMe", {})
        code = onboarding.create_invitation(args.participant, args.role)
        print(f"Bot: @{bot['username']}")
        print(f"Open this link on the phone that should receive {names[args.participant]}'s updates "
              f"as the {args.role.replace('_', ' ')}, and press Start:")
        print("  " + telegram.deep_link(bot["username"], code))
        print(f"Waiting up to {args.minutes} minute(s) ...", flush=True)
        binding = telegram.wait_for_pairing(sender, onboarding, names, now, rounds=args.minutes * 60 // 25 + 1)
    except SendError as exc:
        print(_PAIRING_PROBLEMS.get(exc.code, f"The Telegram call failed ({exc.code})."))
        return 1
    if binding is None:
        print("Nobody opened the link in time. Run the command again for a fresh link.")
        return 1
    telegram.save_binding(path, binding)
    follows = list(dict.fromkeys(names[pid] for pid, _ in onboarding.patients_of(binding["chat_id"])))
    print(f"Paired. That chat now receives updates about {', '.join(follows)}.")
    print(f"Saved in {path.name} (git-ignored; the chat ID is not shown).")
    return 0


def _run(args) -> int:
    from .pipeline import DEFAULT_OUT, run

    out = args.out or DEFAULT_OUT
    report = run(args.zip, args.demo, out, args.provider, not args.no_archive)
    a, d, p = report["archive"], report["demo"], report["provider"]
    print(f"ALF screening module {APP_VERSION}  |  policy {POLICY_VERSION}  |  reference date {report['reference_date']}")
    print()
    print("SOURCE ARCHIVE")
    if a["status"] == "audited":
        match = "matches the verified version" if a["version_match"] else (
            "VERSION MISMATCH: " + ", ".join(a["version_mismatches"])
        )
        print(f"  {a['zip']}")
        print(f"  audited read-only: {a['participants']} participants, {match}")
        print("  age bands: " + ", ".join(f"{k} ({v})" for k, v in a["by_age_band"].items()))
        print(f"  PASS {a['PASS']}   CANCEL {a['CANCEL']}   eligible participants contributed: {a['PASS']}")
    else:
        print("  ARCHIVE AUDIT UNRUN. Only the independent demo was produced.")
    print()
    print("INDEPENDENT DEMO (synthetic)")
    print(f"  {d['source']}")
    print(f"  {d['participants']} participants   PASS {d['PASS']}   CANCEL {d['CANCEL']}")
    print(f"  PASS:   {', '.join(d['pass_ids'])}")
    print(f"  CANCEL: {', '.join(d['cancel_ids'])}")
    print(f"  voice-ready in simulation: {d['voice_ready']}   contacts ready: {d['contacts_ready']}")
    print(f"  one complete day schedules {d['scheduled_check_ins']} patient check-ins and "
          f"{d['scheduled_evening_messages']} evening Telegram messages")
    print(f"  dry run of that day: {d['dry_run_check_ins_sent']} check-ins, "
          f"{d['dry_run_telegram_messages']} Telegram messages recorded, none sent")
    print(f"  note facts: {d['note_facts']} verified, {d['note_facts_left_unknown']} left unknown")
    print()
    print(f"PROVIDER MODE  {p['mode']}  ({p['label']})")
    print(f"  second pass: {p['review']}")
    for note in p["notes"]:
        print(f"  note: {note}")
    print("  real Telegram dispatch: disabled")
    print()
    print("NOT RUN")
    for item in report["not_run"] or ["nothing skipped"]:
        print(f"  - {item}")
    print()
    print("FILES")
    for item in report["files"]:
        print(f"  {item['bytes']:>9,}  {item['path']}")
    return 0


def _dryrun(args) -> int:
    from .contract import run_examples, write_contract_files

    result = run_examples()
    for example in result["examples"]:
        print(f"{'ok  ' if example['ok'] else 'FAIL'} {example['id']:<4} {example['title']}")
        if not example["ok"] or args.verbose:
            print("       expected:", json.dumps(example["expected"], ensure_ascii=False))
            print("       actual:  ", json.dumps(example["actual"], ensure_ascii=False))
    print(f"\n{result['passed']} of {len(result['examples'])} examples behave as the contract says. "
          "Dry run: nothing was sent.")
    if args.write:
        for path in write_contract_files(result):
            print(f"wrote {path}")
    return 0 if result["failed"] == 0 else 1


def _intake(args) -> int:
    from .intake import EligibilityInput, evaluate, parse_age_band, parse_declaration

    declaration = parse_declaration(args.text)
    band = parse_age_band(args.age) if "-" in args.age else None
    decision = evaluate(EligibilityInput(
        age=None if band else int(args.age),
        age_band=band,
        consent_status=args.consent,
        independence_status=declaration.status,
        entered_by_role=args.role,
    ))
    print(f"typed        : {args.text!r}")
    print(f"declaration  : {declaration.status} ({declaration.outcome})")
    print(f"decision     : {decision.decision}")
    print(f"reason       : {decision.reason}")
    return 0


def _audit(args) -> int:
    from . import archive

    path = archive.find_zip(args.zip)
    if path is None:
        print("ARCHIVE AUDIT UNRUN: no archive found.")
        return 1
    summary = archive.audit(path)
    summary.pop("files_sampled", None)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["version_match"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m screening", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="audit, screen and write every file")
    run.add_argument("--zip", help="path to the Thryve archive (default: working directory, then ~/Downloads)")
    run.add_argument("--no-archive", action="store_true", help="skip the archive and run the demo only")
    run.add_argument("--demo", help="path to a thryve_senior_demo.json (schema 3.0)")
    run.add_argument("--out", help="output directory (default: screening/out)")
    run.add_argument("--provider", choices=["auto", "fixture", "hosted", "none"], default="auto",
                     help="note extraction: auto uses a hosted model only when HAIKU_MODEL_ID is set")
    run.set_defaults(func=_run)

    dry = sub.add_parser("dryrun", help="run the handoff contract's examples")
    dry.add_argument("--verbose", action="store_true", help="print expected and actual for every example")
    dry.add_argument("--write", action="store_true", help="rewrite screening/contract/examples.json and schemas.json")
    dry.set_defaults(func=_dryrun)

    intake = sub.add_parser("intake", help="check one typed declaration against the rule")
    intake.add_argument("text", help='typed shorthand, e.g. "cancer independent"')
    intake.add_argument("--age", default="78", help="an age (78) or an age band (70-79)")
    intake.add_argument("--consent", default="current", help="current, withdrawn or missing")
    intake.add_argument("--role", default="patient", help="patient or caregiver")
    intake.set_defaults(func=_intake)

    audit = sub.add_parser("audit", help="archive audit only")
    audit.add_argument("--zip")
    audit.set_defaults(func=_audit)

    check = sub.add_parser("modelcheck", help="one live call to the configured hosted model")
    check.set_defaults(func=_modelcheck)

    say = sub.add_parser("say", help="one patient utterance through the voice turn (dry run unless --send)")
    say.add_argument("text", help='what the patient says, e.g. "Could my daughter call me?"')
    say.add_argument("--participant", default="DEMO-001", help="demo participant (default DEMO-001, Élise)")
    say.add_argument("--send", action="store_true", help="really send through Telegram, to paired chats only")
    say.add_argument("--bindings", help="paired chats file (default: screening/out/restricted/)")
    say.set_defaults(func=_say)

    pair = sub.add_parser("pair", help="pair a real Telegram chat with a demo contact, by invitation link")
    pair.add_argument("--participant", required=True, help="demo participant, e.g. DEMO-001")
    pair.add_argument("--role", required=True, choices=["family_member", "caregiver"])
    pair.add_argument("--minutes", type=int, default=3, help="how long to wait for the phone (default 3)")
    pair.add_argument("--bindings", help="paired chats file (default: screening/out/restricted/)")
    pair.set_defaults(func=_pair)

    args = parser.parse_args(argv)
    load_dotenv()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
