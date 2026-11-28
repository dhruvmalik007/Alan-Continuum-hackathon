"""The demo PDF: totals first, then one page per participant.

Two copies are written from the same records. The local copy shows the
fictional telephone numbers; the shareable export masks them. Neither copy
ever contains a chat reference, an invitation or a token: those fields are
simply not read here.
"""

from __future__ import annotations

from . import POLICY_VERSION
from .contacts import format_phone, mask_phone, telegram_setup_text
from .evening import CHECKIN_OPTIONS
from .intake import INDEPENDENT_MEANS, QUESTION
from .medications import LIST_EMPTY, LIST_UNKNOWN, counts_line, is_active, order_issues, strength_text
from .pdf import AMBER, BOLD, GREEN, GREY, ITALIC, PDF, RED, Flow, text_width
from .rag import declaration_evidence

STATUS_WORDS = {
    "recorded": None, "none_reported": "none reported", "none_known": "none known", "unknown": "unknown",
}


def _phone(number: str, shareable: bool) -> str:
    return mask_phone(number) if shareable else format_phone(number)


def _listed(block: dict, render=str) -> str:
    word = STATUS_WORDS.get(block.get("status"), block.get("status"))
    items = block.get("items") or []
    return "; ".join(render(i) for i in items) if items else (word or "none recorded")


def _front(flow: Flow, ctx: dict, shareable: bool) -> None:
    archive, cases = ctx["archive"], ctx["cases"]
    passed = [c for c in cases if c["decision"].passed]
    flow.title("ALF screening module: demo run")
    flow.para(
        f"Reference date {ctx['date']}. Policy {POLICY_VERSION}. "
        + ("SHAREABLE EXPORT: routing fields are masked." if shareable
           else "LOCAL COPY: fictional telephone numbers are shown in full."),
        8.5, color=GREY,
    )
    flow.para(
        "Every person, contact, telephone number, note, order and wearable reading in the demo is invented. "
        "This is a hackathon demonstration, not clinical documentation.",
        8.5, ITALIC, GREY,
    )

    flow.heading("Totals, source and demo kept separate")
    if archive["status"] == "audited":
        people = archive["participants"]
        bands = ", ".join(f"{band}: {n}" for band, n in people["by_age_band"].items())
        screening = archive["screening"]
        a_status = "audited read-only; " + (
            "matches the verified version" if archive["version_match"]
            else "VERSION MISMATCH: " + ", ".join(archive["version_mismatches"])
        )
        a_rows = [
            f"{people['unique_ids']:,} synthetic people, wearable data for 2025",
            f"age bands only ({bands})",
            str(screening["PASS"]),
            f"{screening['CANCEL']:,}",
            "none: no participant is enrolled",
            "no age band lies within 70-100; the archive holds no consent and no declaration",
        ]
    else:
        a_status = "ARCHIVE AUDIT UNRUN: " + archive.get("reason", "archive not available")
        a_rows = ["not audited"] * 6
    reasons = sorted({c["decision"].reason_code for c in cases if not c["decision"].passed})
    flow.table(
        ["", "Source archive (Thryve synthetic wearables)", "Independent demo (fictional older adults)"],
        [
            ["Status", a_status, ctx["demo_note"]],
            ["Participants", a_rows[0], f"{len(cases)} fictional people, DEMO-001 to DEMO-010"],
            ["Age information", a_rows[1], "exact ages 70 to 100, with birth dates"],
            ["PASS", a_rows[2], str(len(passed))],
            ["CANCEL", a_rows[3], str(len(cases) - len(passed))],
            ["Voice-ready (simulated)", "not applicable", str(sum(1 for c in cases if c["voice_ready"]))],
            ["Evening schedule per day", a_rows[4],
             f"{ctx['schedule']['check_ins']} patient check-ins and {ctx['schedule']['evening_messages']} "
             "Telegram messages"],
            ["Why people were cancelled", a_rows[5], ", ".join(reasons) or "nobody cancelled"],
        ],
        [0.2, 0.4, 0.4],
    )

    if archive["status"] == "audited":
        flow.heading("What the archive cannot answer")
        missing = [m["field"] for m in archive["fields"]["missing_for_the_pilot"] if m["absent"]]
        flow.para("Absent from the archive: " + ", ".join(missing) + ".", 8.5)
        flow.para(
            "Behaviour-cluster names describe activity and sleep habits only. No diagnosis, fever or need for "
            "supervision is inferred from steps, sleep, heart rate or a cluster name.", 8.5)
        flow.para(
            "Terms: for use within the hackathon only. " + (archive["terms"]["deletion_instruction"] or ""), 8.5)

    flow.heading("The rule")
    flow.para(
        "PASS exactly when the recorded age is 70 to 100 inclusive, participation consent is current, and the "
        "account creator declared the patient independent. Anything else is CANCEL. Conditions and medicines "
        "are descriptive only: they never pass or cancel anyone.", 8.5)
    flow.para(f"Question asked at account creation: {QUESTION} {INDEPENDENT_MEANS}", 8.5)
    flow.para(f"Note extraction: {ctx['provider']['label']}.", 8.5)

    flow.heading("Screening register")
    flow.table(
        ["ID", "Age", "Intake case label", "Declared by", "Decision", "Reason", "Contacts"],
        [
            [
                c["record"]["participant_id"],
                c["record"]["identity"]["age"],
                c["record"]["intake_case"]["case_label"],
                (c["record"]["intake_case"]["independence_status"] or "left blank").replace("_", " ")
                + " / " + (c["record"]["intake_case"]["entered_by_role"] or "?"),
                c["decision"].decision,
                c["decision"].reason_code,
                {"not_applicable_cancelled": "n/a"}.get(c["readiness"]["state"], c["readiness"]["state"]),
            ]
            for c in cases
        ],
        [0.11, 0.05, 0.24, 0.17, 0.08, 0.26, 0.09],
        7.5,
    )


def _medicine_rows(meds: dict, day: str) -> list:
    rows = []
    for item in meds.get("home") or []:
        if not is_active(item, day):
            continue
        issues = order_issues(item)
        scheduled = item["frequency"]["type"] == "scheduled"
        times = ", ".join(item["local_times"]) if scheduled else "as needed"
        qty = item["quantity_per_intake"]
        rows.append([
            item["generic_name"] + (" (VERIFY)" if issues else ""),
            strength_text(item),
            f"{item['form']}, {item['route']}",
            f"{qty['value']} {qty['unit']}{'s' if qty['value'] != 1 else ''}",
            times,
            item["frequency"].get("text", ""),
            item["source"]["ref"],
        ])
    return rows


def _number(value) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def _wearable_rows(types: list) -> list:
    """One row per type; the two sleep clock times share a row."""
    rows, clock = [], [t for t in types if t["data_type_id"] in (2100, 2101)]
    for t in types:
        if t["data_type_id"] == 2101 and len(clock) == 2:
            continue
        label = f"{t['data_type']} ({t['data_type_id']})"
        if t["data_type_id"] == 2100 and len(clock) == 2:
            label = "SleepStartTime / SleepEndTime (2100 / 2101)"
        days = f"{t['days_with_value']} of {t['days_in_window']}"
        if not t["days_with_value"]:
            days += " (not recorded by this device)"
        rows.append([
            label, t["unit"], days,
            f"{_number(t['min'])} to {_number(t['max'])}" if "min" in t else "-",
            _number(t["median"]) if "median" in t else "-",
        ])
    return rows


def _participant(flow: Flow, case: dict, ctx: dict, shareable: bool) -> None:
    record, decision = case["record"], case["decision"]
    identity, intake = record["identity"], record["intake_case"]
    pid = record["participant_id"]

    flow.y -= 16
    flow.page.text(flow.margin, flow.y, f"{pid}   {identity['full_name']}", 15, BOLD)
    flow.badge(decision.decision, GREEN if decision.passed else RED)
    flow.y -= 13
    flow.page.text(
        flow.margin, flow.y,
        f"Synthetic profile of a fictional person. Preferred name: {identity['preferred_name']}.",
        8, ITALIC, GREY,
    )

    flow.heading("Identity and preferences")
    flow.pairs([
        ("Born", identity["birth_date"]),
        ("Age", f"{identity['age']} on {identity['reference_date']}"),
        ("City", f"{identity['city']}, {identity['country']}"),
        ("Time zone", identity["time_zone"]),
        ("Language", identity["language"]),
        ("Patient phone", _phone(identity["patient_phone"], shareable) + " (fictional)"),
        ("Living situation", identity["living_situation"]),
        ("Check-in method", identity["accessible_checkin_method"]),
        ("Accessibility aids", ", ".join(identity["accessibility_aids"]) or "none recorded"),
        ("Wearable source", f"{record['wearable']['data_source']} (synthetic)" if record.get("wearable") else "none"),
    ])

    flow.heading("Intake")
    consent = record["consent"]
    flow.pairs([("Condition summary", intake["condition_summary"]), ("Case label", intake["case_label"])])
    flow.pairs([
        ("Declaration", declaration_evidence(record)),
        ("Conditions", _listed(record["conditions"], lambda c: f"{c['name']} ({c['clinical_status']}; {c['detail']})")),
    ], columns=1)
    flow.pairs([
        ("Allergies", _listed(record["allergies"])),
        ("Support needs", _listed(record["support_needs"])),
        ("Consent", f"participation {consent['participation']['status']}; notifications "
                    + ("granted" if consent["notification_permission"]["granted"] else "not granted")),
        ("Policy", f"{decision.policy_version}, reason code {decision.reason_code}"),
    ])

    flow.heading("Screening")
    flow.para(f"{decision.decision}: {decision.reason}.", 9, BOLD, GREEN if decision.passed else RED)
    flow.para("Evidence: " + "; ".join(decision.evidence_refs), 8)

    state = {"not_applicable_cancelled": "not applicable, enrollment cancelled"}.get(
        case["readiness"]["state"], case["readiness"]["state"])
    flow.heading(f"Telegram contacts (readiness: {state})")
    flow.table(
        ["Role", "Name", "Relationship", "Phone (fictional)", "Telegram setup"],
        [
            [
                c["role"].replace("_", " "), c["full_name"], c["relationship"],
                _phone(c["phone_e164"], shareable), telegram_setup_text(c),
            ]
            for c in record["contacts"]
        ],
        [0.13, 0.17, 0.17, 0.17, 0.36],
        7.5,
    )

    if not decision.passed:
        flow.heading("Cancelled at intake")
        flow.para(
            "No medication analysis, wearable summary, voice handoff or scheduled message is produced for this "
            "person. The intake is kept so that the declaration can be corrected, and it is re-evaluated on "
            "every edit.", 8.5)
        flow.heading("Unresolved questions")
        for line in case["unresolved"]:
            flow.para("- " + line, 8.5, color=AMBER)
        return

    meds, summary = record["medications"], case["medication"]
    flow.heading(f"Home medicines on {summary['date']}")
    if summary["home_list_status"] == LIST_UNKNOWN:
        flow.para("The home medicine list has not been reconciled. Counts are unknown, not zero.", 8.5)
    elif summary["home_list_status"] == LIST_EMPTY:
        flow.para("The home medicine list was confirmed empty.", 8.5)
    else:
        flow.table(
            ["Medicine", "Strength", "Form, route", "Per intake", "Times", "Frequency", "Source order"],
            _medicine_rows(meds, summary["date"]),
            [0.16, 0.1, 0.16, 0.09, 0.11, 0.15, 0.23],
            7.5,
        )
    flow.para("Daily counts: " + counts_line(summary), 8.5, BOLD)
    if summary["planned_doses"]:
        gone = list(dict.fromkeys(t["time"] for t in case["timeline"] if t["schedule_state"] == "time_passed"))
        ahead = list(dict.fromkeys(t["time"] for t in case["timeline"] if t["schedule_state"] == "upcoming"))
        flow.para(
            f"At {ctx['view_time']}: planned times passed {', '.join(gone) or 'none'}; "
            f"still upcoming {', '.join(ahead) or 'none'}. Planned doses only: no patient report is recorded, "
            "so adherence is unknown.", 8)
    for therapy in summary["clinic_administered"]:
        flow.para(
            f"Clinic-administered, recorded separately and not a home medicine: {therapy['name']}, "
            f"{therapy['setting']}, {therapy['schedule_note']} ({therapy['source']['ref']}).", 8)

    flow.heading("Local evening schedule")
    by_role = {c["role"]: c["full_name"] for c in record["contacts"]}
    prefs = record["preferences"]
    state = "active" if case["readiness"]["evening_schedule_active"] else "not active"
    flow.para(
        f"{prefs['checkin_time_local']} {identity['time_zone']}: one in-app check-in "
        f"({' / '.join(CHECKIN_OPTIONS)}). {prefs['update_time_local']}: one private Telegram update each to "
        f"{by_role.get('family_member')} (family member) and {by_role.get('caregiver')} (caregiver). "
        f"Schedule {state}. No daytime medicine messages are sent.", 8.5)

    flow.heading("Unresolved questions")
    if case["unresolved"]:
        for line in case["unresolved"]:
            flow.para("- " + line, 8.5, color=AMBER)
    else:
        flow.para("None.", 8.5)

    wearable = case["wearable"]
    flow.heading("Wearable coverage (synthetic readings, descriptive only)")
    flow.table(
        ["Type (ID)", "Unit", "Days with a value", "Range", "Median"],
        _wearable_rows(wearable["types"]),
        [0.3, 0.27, 0.21, 0.12, 0.1],
        7.5,
    )
    flow.para(
        f"{wearable['data_source']} (fictional), {wearable['window']['first_day']} to "
        f"{wearable['window']['last_day']}. A day with no row is missing, not zero. Nothing here is used to "
        "infer a diagnosis, a fever or a need for supervision.", 8, color=GREY)

    facts = case["facts"]
    short = {"offline_fixture": "offline fixture, no model called", "none": "no model configured"}.get(
        facts["mode"], f"hosted model {facts['model']}")
    flow.heading(f"Facts from the intake note ({short})")
    if facts["facts"]:
        flow.table(
            ["Field", "Value", "Assertion", "Status", "Supporting span (passage)"],
            [
                [
                    f["field"].replace("_", " "), f["value"],
                    f["assertion"] + (" (left unknown)" if f["resolution"] == "unknown" else ""),
                    f["clinical_status"],
                    f"\"{f['evidence'][0]['span']['text']}\" ({f['evidence'][0]['passage_id'].split('#')[-1]}, "
                    f"{f['evidence'][0]['date']})",
                ]
                for f in facts["facts"]
            ],
            [0.13, 0.19, 0.15, 0.1, 0.43],
            7.5,
        )
    else:
        flow.para("No note-derived facts: they stay unknown.", 8.5)


def write_pdf(path, ctx: dict, shareable: bool = False) -> None:
    title = "ALF screening demo" + (" (shareable export)" if shareable else " (local copy)")
    footer = "ALF screening module  |  synthetic demo data  |  " + (
        "shareable export, routing fields masked" if shareable else "local copy"
    )
    pdf = PDF(title)
    flow = Flow(pdf, footer)
    _front(flow, ctx, shareable)
    for case in ctx["cases"]:
        flow.new_page()
        _participant(flow, case, ctx, shareable)
    pdf.save(path)


# text_width is re-exported for callers that size their own labels.
__all__ = ["write_pdf", "text_width"]
