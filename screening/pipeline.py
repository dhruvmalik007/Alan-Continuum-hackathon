"""From the inputs to the files: audit, screen, describe, export.

Order matters and is the same every run:

  1. audit the archive, if a ZIP is available (otherwise mark it unrun)
  2. load or create the ten demo people
  3. screen each one from age, consent and declaration
  4. for PASS only: medicine counts, wearable coverage, note facts
  5. write the register, the PDFs, the manifests and the handoff

Archive counts and demo counts are never added together.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
import os
import statistics
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import (
    APP_VERSION, CHECKIN_REPLY_SCHEMA, CONTRACT_VERSION, HANDOFF_SCHEMA, POLICY_VERSION,
    REFERENCE_DATE, VOICE_MODEL_ID,
)
from . import archive as archive_mod
from .contacts import readiness
from .demo import DEMO_FILENAME, load_demo
from .evening import (
    CHECKIN_OPTIONS, DryRunCheckin, DryRunTelegram, EveningEngine, build_plan, local_to_utc,
)
from .intake import evaluate_record
from .medications import daily_summary, dose_timeline
from .rag import build_index, choose_adapters, extract_facts
from .report import write_pdf
from .schema import VOICE_HANDOFF, validate
from .voice import emergency_numbers

DEFAULT_OUT = Path("screening") / "out"
VIEW_TIME = "19:00"
# The speech-to-speech checkpoint named in the contract is English only.
VOICE_LANGUAGES = ("en", "fr")
_WEARABLE_TYPES = (1000, 2000, 2100, 2101, 3001)


def _mac(label: str, participant_id: str, length: int) -> str:
    key = os.environ.get("SCREENING_PSEUDONYM_KEY", "alf-demo-only-key").encode()
    return hmac.new(key, f"{label}|{participant_id}".encode(), hashlib.sha256).hexdigest()[:length]


def participant_ref(participant_id: str) -> str:
    """The pseudonym that crosses to the voice and Telegram side (`mem_...`)."""
    return "mem_" + _mac("participant", participant_id, 8)


def medication_plan_ref(participant_id: str) -> str:
    return "medplan_" + _mac("medication-plan", participant_id, 12)


def contact_plan_ref(participant_id: str) -> str:
    return "contactplan_" + _mac("contact-plan", participant_id, 12)


def wearable_summary(wearable: dict) -> dict:
    """Coverage and units per daily type. Describes; infers nothing."""
    columns = wearable["daily"]["columns"]
    at = {name: i for i, name in enumerate(columns)}
    by_type: dict[int, list] = {}
    for row in wearable["daily"]["rows"]:
        by_type.setdefault(int(row[at["data_type_id"]]), []).append(row)
    window = wearable["window"]
    types = []
    for type_id in _WEARABLE_TYPES:
        meta = archive_mod.interpret("daily", type_id)   # table and type together
        rows = by_type.get(type_id, [])
        entry = {
            "data_type_id": type_id,
            "data_type": meta["data_type"],
            "unit": meta["unit"],
            "days_with_value": len({row[at["day"]] for row in rows}),
            "days_in_window": window["days"],
        }
        values = [archive_mod.typed_value("daily", type_id, row[at["value"]]) for row in rows]
        if values and meta["value_kind"] in ("integer", "decimal"):
            entry.update(min=min(values), max=max(values), median=statistics.median(values))
        types.append(entry)
    return {
        "synthetic": True,
        "data_source": wearable["data_source"],
        "window": window,
        "types": types,
        "interpretation": "descriptive only; not used for screening or to infer diagnosis, fever or supervision",
    }


def voice_ready(record: dict, passed: bool) -> bool:
    return bool(
        passed
        and record["identity"].get("language") in VOICE_LANGUAGES
        and "voice" in (record.get("preferences") or {}).get("checkin_methods", [])
    )


def _unresolved(case: dict) -> list[str]:
    record, decision = case["record"], case["decision"]
    if not decision.passed:
        out = [f"Enrollment cancelled: {decision.reason}."]
        if "DECLARATION_MISSING" in decision.failed:
            out.append(
                "The independence question was left blank. The patient or a caregiver can answer it; "
                "the intake is then re-evaluated."
            )
        if "DECLARED_NOT_INDEPENDENT" in decision.failed:
            out.append(
                "Declared not independent. If that changes, the patient or a caregiver can edit the "
                "declaration; the intake is then re-evaluated."
            )
        return out
    out = []
    for item in case["medication"]["needs_verification"]:
        name = item["generic_name"] or "home medicine list"
        out.append(f"{name}: {'; '.join(item['issues'])}. Verify before any reminder is generated.")
    for fact in case["facts"]["facts"]:
        if fact["resolution"] == "unknown":
            out.append(
                f"Note mentions {fact['value']} without settling it "
                f"(\"{fact['evidence'][0]['span']['text']}\"). Left unknown: no second-pass model configured."
            )
    if case["facts"]["adapter_error"]:
        out.append("Note extraction did not run; note-derived facts stay unknown.")
    if record["allergies"]["status"] == "unknown":
        out.append("Allergy status is unknown.")
    return out


def screen(demo: dict, adapter, reviewer=None, day: str = REFERENCE_DATE) -> list[dict]:
    """Decide for all ten, then describe the PASS cases only."""
    index = build_index(demo)
    cases = []
    for record in demo["participants"]:
        decision = evaluate_record(record)
        ready = readiness(record, decision.passed)
        ref = participant_ref(record["participant_id"])
        case = {
            "record": record,
            "decision": decision,
            "readiness": ready,
            "participant_ref": ref,
            "voice_ready": voice_ready(record, decision.passed),
            "plan": build_plan(record, decision.passed, ready, ref),
            "medication": None, "timeline": None, "wearable": None, "facts": None,
        }
        if decision.passed:   # CANCEL stops here: no further analysis
            case["medication"] = daily_summary(record["medications"], day)
            case["timeline"] = dose_timeline(record["medications"], day, VIEW_TIME)
            case["wearable"] = wearable_summary(record["wearable"])
            case["facts"] = extract_facts(record["participant_id"], index, adapter, reviewer)
        case["unresolved"] = _unresolved(case)
        cases.append(case)
    return cases


def register_rows(cases: list[dict]) -> list[dict]:
    rows = []
    for case in cases:
        record, decision, intake = case["record"], case["decision"], case["record"]["intake_case"]
        rows.append({
            "participant_id": record["participant_id"],
            "origin": record["origin"],
            "age_or_band": record["identity"].get("age") or record["identity"].get("age_band"),
            "intake_case": intake["condition_summary"],
            "case_label": intake["case_label"],
            "declared_independence": intake["independence_status"],
            "declaring_role": intake["entered_by_role"],
            "decision": decision.decision,
            "reason_code": decision.reason_code,
            "reason": decision.reason,
            "evidence": "; ".join(decision.evidence_refs),
            "policy_version": decision.policy_version,
            "contact_readiness": case["readiness"]["state"],
            "voice_ready": case["voice_ready"],
        })
    return rows


def handoff(case: dict) -> dict:
    """The minimal voice handoff. Private detail stays in the restricted record."""
    record = case["record"]
    identity, prefs = record["identity"], record["preferences"]
    pid = record["participant_id"]
    return {
        "schema_version": HANDOFF_SCHEMA,
        "participant_ref": case["participant_ref"],
        "language": identity["language"],
        "time_zone": identity["time_zone"],
        "checkin": {
            "methods": list(prefs["checkin_methods"]),
            "checkin_time_local": prefs["checkin_time_local"],
            "update_time_local": prefs["update_time_local"],
            "reply_options": list(CHECKIN_OPTIONS),
            "accessibility": list(identity["accessibility_aids"]),
            "paused": bool(prefs.get("paused", False)),
        },
        "medication_plan_ref": medication_plan_ref(pid),
        "contact_plan_ref": contact_plan_ref(pid),
        "emergency": {"country": identity["country"], "numbers": list(emergency_numbers(identity["country"]))},
        "voice_model": VOICE_MODEL_ID,
        "policy_version": POLICY_VERSION,
    }


def restricted_plans(cases: list[dict]) -> tuple[dict, dict]:
    """What the opaque references resolve to. Written under restricted/ only."""
    contact_plans, medication_plans = {}, {}
    for case in cases:
        if not case["decision"].passed:
            continue
        record = case["record"]
        pid = record["participant_id"]
        contact_plans[contact_plan_ref(pid)] = {
            "participant_id": pid,
            "participant_ref": case["participant_ref"],
            "display_name": record["identity"]["preferred_name"],
            "pronouns": record["identity"]["pronouns"],
            "recipients": record["contacts"],
        }
        medication_plans[medication_plan_ref(pid)] = {
            "participant_id": pid,
            "participant_ref": case["participant_ref"],
            "summary": case["medication"],
        }
    return contact_plans, medication_plans


def simulate_day(cases: list[dict], local_day: date) -> dict:
    """A complete, unpaused day in dry run: everyone is sent a check-in and replies."""
    telegram, checkins = DryRunTelegram(), DryRunCheckin()
    engine = EveningEngine(lambda: [c["plan"] for c in cases], checkins, telegram)
    planned = engine.plan_day(local_day)
    tz = ZoneInfo("Europe/Paris")
    engine.tick(local_to_utc(local_day, "18:30", tz))
    reply_at = local_to_utc(local_day, "18:40", tz)
    for case in cases:
        if case["plan"]["enrolled"] and case["plan"]["schedule_active"]:
            engine.on_reply({
                "schema_version": CHECKIN_REPLY_SCHEMA,
                "event_id": f"sim-reply-{case['participant_ref']}",
                "participant_ref": case["participant_ref"],
                "session_id": f"sess-{case['participant_ref']}",
                "timestamp": reply_at.astimezone(tz).isoformat(),
                "channel": "button", "choice": "ok", "speaker": "patient",
            }, reply_at)
    engine.tick(local_to_utc(local_day, "19:00", tz))
    engine.tick(local_to_utc(local_day, "19:01", tz))   # a second tick sends nothing new
    return {"planned": planned, "checkins": checkins.sent, "outbox": telegram.outbox}


def _public_plan_item(item: dict) -> dict:
    return {k: v for k, v in item.items() if k != "participant_id"}


def _dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False, default=str)
        handle.write("\n")


def run(zip_path=None, demo_path=None, out_dir=None, provider: str = "auto", use_archive: bool = True) -> dict:
    """Run everything and write the files. Returns the run report."""
    out = Path(out_dir or DEFAULT_OUT)
    restricted = out / "restricted"
    restricted.mkdir(parents=True, exist_ok=True)
    not_run = []

    # 1. the archive
    found = archive_mod.find_zip(zip_path) if use_archive else None
    if found is None:
        why = "disabled with --no-archive" if not use_archive else (
            f"{zip_path} not found" if zip_path else
            f"{archive_mod.ZIP_NAME} not found in the working directory or ~/Downloads"
        )
        archive_summary = archive_mod.unrun(why)
        not_run.append(f"archive audit ({why})")
    else:
        archive_summary = archive_mod.audit(found)

    # 2. the demo people
    demo, demo_note = load_demo(demo_path)

    # 3-4. screen, then describe the PASS cases
    adapter, reviewer, provider_notes = choose_adapters(provider)
    cases = screen(demo, adapter, reviewer)
    passed = [c for c in cases if c["decision"].passed]
    if adapter.mode != "hosted":
        not_run.append("hosted model extraction (no model called; see provider mode)")
    if reviewer is None:
        not_run.append("second-pass review of ambiguous extractions (REVIEW_MODEL_ID not configured)")

    day = date.fromisoformat(REFERENCE_DATE)
    simulated = simulate_day(cases, day)
    schedule = {
        "check_ins": sum(1 for i in simulated["planned"] if i["type"] == "checkin"),
        "evening_messages": sum(1 for i in simulated["planned"] if i["type"] == "evening_message"),
    }
    ctx = {
        "archive": archive_summary, "cases": cases, "demo_note": demo_note, "date": REFERENCE_DATE,
        "view_time": VIEW_TIME, "schedule": schedule,
        "provider": {"mode": adapter.mode, "label": adapter.label, "model": adapter.model},
    }

    # 5. the files
    handoffs = [handoff(c) for c in passed if c["voice_ready"]]
    for item in handoffs:
        problems = validate(item, VOICE_HANDOFF)
        if problems:
            raise ValueError(f"handoff does not match the contract: {problems}")
    contact_plans, medication_plans = restricted_plans(cases)
    rows = register_rows(cases)

    _dump(out / "archive_summary.json", archive_summary)
    _dump(out / "screening_register.json", {
        "policy_version": POLICY_VERSION, "reference_date": REFERENCE_DATE,
        "origin": "independent_demo", "synthetic": True, "rows": rows,
    })
    with open(out / "screening_register.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    write_pdf(out / "screening_demo.pdf", ctx, shareable=False)
    write_pdf(out / "screening_demo_shareable.pdf", ctx, shareable=True)
    _dump(out / "analysis_manifest.demo.json", {
        "origin": "independent_demo", "synthetic": True, "policy_version": POLICY_VERSION,
        "reference_date": REFERENCE_DATE, "count": len(passed),
        "participants": [
            {
                "participant_id": c["record"]["participant_id"],
                "participant_ref": c["participant_ref"],
                "decision": "PASS",
                "wearable": {
                    "synthetic": True,
                    "data_source": c["wearable"]["data_source"],
                    "window": c["wearable"]["window"],
                    "types_with_values": [t["data_type_id"] for t in c["wearable"]["types"] if t["days_with_value"]],
                },
                "note_facts": len(c["facts"]["facts"]),
                "evidence_refs": list(c["decision"].evidence_refs),
            }
            for c in passed
        ],
    })
    _dump(out / "analysis_manifest.archive.json", {
        "origin": "archive", "status": archive_summary["status"], "policy_version": POLICY_VERSION,
        "count": 0, "participants": [],
        "note": (
            "Empty on purpose: no archive participant meets the rule. An empty manifest is a successful result."
            if archive_summary["status"] == "audited" else
            "The archive audit did not run, so no archive participant was evaluated."
        ),
    })
    _dump(out / "voice_handoff.json", {
        "contract_version": CONTRACT_VERSION, "origin": "independent_demo", "synthetic": True,
        "reference_date": REFERENCE_DATE, "count": len(handoffs), "handoffs": handoffs,
    })
    _dump(out / "evening_schedule.demo.json", {
        "local_date": REFERENCE_DATE, "default_time_zone": "Europe/Paris", "dispatch": "dry run only",
        **schedule, "items": [_public_plan_item(i) for i in simulated["planned"]],
    })
    _dump(out / "dryrun_complete_day.json", {
        "note": "Dry run. Nothing was sent. Every patient replied before 19:00.",
        "check_ins_sent": len(simulated["checkins"]),
        "telegram_messages": len(simulated["outbox"]),
        "check_ins": simulated["checkins"],
        "telegram_outbox": simulated["outbox"],
    })
    _dump(restricted / DEMO_FILENAME, demo)
    _dump(restricted / "patient_records.json", {
        "notice": "RESTRICTED. Full fictional records and decisions. Not for sharing.",
        "participant_refs": {c["participant_ref"]: c["record"]["participant_id"] for c in cases},
        "decisions": {c["record"]["participant_id"]: c["decision"].as_dict() for c in cases},
        "note_facts": {c["record"]["participant_id"]: c["facts"] for c in passed},
        "records": {c["record"]["participant_id"]: c["record"] for c in cases},
    })
    _dump(restricted / "contact_plans.json", contact_plans)
    _dump(restricted / "medication_plans.json", medication_plans)

    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "run_report.json")
    report = {
        "app_version": APP_VERSION,
        "ran_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "reference_date": REFERENCE_DATE,
        "policy_version": POLICY_VERSION,
        "contract_version": CONTRACT_VERSION,
        "archive": {
            "status": archive_summary["status"],
            "zip": str(found) if found else None,
            "participants": (archive_summary.get("participants") or {}).get("unique_ids"),
            "by_age_band": (archive_summary.get("participants") or {}).get("by_age_band"),
            "PASS": (archive_summary.get("screening") or {}).get("PASS"),
            "CANCEL": (archive_summary.get("screening") or {}).get("CANCEL"),
            "version_match": archive_summary.get("version_match"),
            "version_mismatches": archive_summary.get("version_mismatches", []),
        },
        "demo": {
            "source": demo_note,
            "participants": len(cases),
            "PASS": len(passed),
            "CANCEL": len(cases) - len(passed),
            "pass_ids": [c["record"]["participant_id"] for c in passed],
            "cancel_ids": [c["record"]["participant_id"] for c in cases if not c["decision"].passed],
            "voice_ready": sum(1 for c in cases if c["voice_ready"]),
            "contacts_ready": sum(1 for c in cases if c["readiness"]["state"] == "ready"),
            "scheduled_check_ins": schedule["check_ins"],
            "scheduled_evening_messages": schedule["evening_messages"],
            "dry_run_check_ins_sent": len(simulated["checkins"]),
            "dry_run_telegram_messages": len(simulated["outbox"]),
            "note_facts": sum(len(c["facts"]["facts"]) for c in passed),
            "note_facts_left_unknown": sum(
                1 for c in passed for f in c["facts"]["facts"] if f["resolution"] == "unknown"
            ),
        },
        "provider": {
            "mode": adapter.mode, "label": adapter.label, "model": adapter.model,
            "review": getattr(reviewer, "label", "none"), "notes": provider_notes,
        },
        "real_dispatch": False,
        "not_run": not_run,
        "files": [{"path": str(p), "bytes": p.stat().st_size} for p in files],
    }
    _dump(out / "run_report.json", report)
    report["files"].append({"path": str(out / "run_report.json"), "bytes": (out / "run_report.json").stat().st_size})
    return report
