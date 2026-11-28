"""Home-medicine counts for one day, computed by code from structured orders.

What this module will and will not say:

* It counts what is *planned*. A planned dose is never reported as taken or
  missed. Only a patient-reported event can say "taken" or "skipped", and an
  unanswered check-in establishes nothing.
* Only a structured source order defines a dose and a time. An item with no
  order, or with orders that disagree, is flagged for verification and left
  out of the totals until someone has checked it.
* It displays a schedule. It sends nothing during the day.
"""

from __future__ import annotations

import re

_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")

LIST_RECONCILED = "reconciled"
LIST_EMPTY = "explicitly_empty"      # someone confirmed there are no home medicines
LIST_UNKNOWN = "unknown"             # nobody has reconciled the list yet


def is_active(item: dict, day: str) -> bool:
    """ISO dates compare correctly as strings."""
    start, end = item.get("active_from"), item.get("active_to")
    return bool(start) and start <= day and (end is None or day <= end)


def order_issues(item: dict) -> list[str]:
    """Why this item cannot be scheduled yet. Empty means the order is usable."""
    out = []
    source = item.get("source") or {}
    if source.get("type") != "structured_order" or not source.get("ref"):
        out.append("no structured source order")
    freq = item.get("frequency") or {}
    kind = freq.get("type")
    if kind == "scheduled":
        times = item.get("local_times") or []
        qty = item.get("quantity_per_intake") or {}
        if not times:
            out.append("the order gives no intake time")
        for t in times:
            if not _TIME.fullmatch(str(t)):
                out.append(f"intake time {t!r} is not HH:MM")
        if len(set(times)) != len(times):
            out.append("the order repeats an intake time")
        if not qty.get("value") or not qty.get("unit"):
            out.append("the order gives no quantity per intake")
        if times and freq.get("times_per_day") not in (None, len(times)):
            out.append("frequency and listed intake times disagree")
    elif kind != "as_needed":
        out.append("frequency is missing")
    for other in item.get("conflicting_orders") or []:
        same = (
            other.get("local_times") == item.get("local_times")
            and other.get("quantity_per_intake") == item.get("quantity_per_intake")
        )
        if not same:
            out.append(
                f"orders disagree: {source.get('ref')} says "
                f"{_dose_text(item.get('quantity_per_intake'), item.get('local_times'))}, "
                f"{other.get('ref')} says "
                f"{_dose_text(other.get('quantity_per_intake'), other.get('local_times'))}"
            )
    return out


def _dose_text(qty, times) -> str:
    qty = qty or {}
    plural = "" if qty.get("value") == 1 else "s"
    return f"{_num(qty.get('value'))} {qty.get('unit')}{plural} at {', '.join(times or []) or 'no time'}"


def _num(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def strength_text(item: dict) -> str:
    strength = item.get("strength") or {}
    return strength.get("text") or f"{_num(strength.get('value'))} {strength.get('unit')}"


def daily_summary(meds: dict | None, day: str) -> dict:
    """Counts for `day`. Unknown stays unknown: a missing list is not zero."""
    meds = meds or {}
    status = meds.get("home_list_status", LIST_UNKNOWN)
    summary = {
        "date": day,
        "home_list_status": status,
        "active_home_medicines": None,
        "scheduled_medicines": None,
        "as_needed_medicines": None,
        "medicines_needing_verification": None,
        "scheduled_administrations": None,
        "distinct_intake_times": None,
        "intake_times": [],
        "quantities_by_unit": {},
        "planned_doses": [],
        "as_needed": [],
        "needs_verification": [],
        "clinic_administered": list(meds.get("clinic_administered") or []),
        "adherence": "unknown",
        "reminders_enabled": False,
        "display_only": True,
    }
    if status == LIST_UNKNOWN:
        summary["needs_verification"].append(
            {"medicine_id": None, "generic_name": None,
             "issues": ["the home medicine list has not been reconciled"]}
        )
        return summary

    active = [m for m in meds.get("home") or [] if is_active(m, day)]
    doses, prn, flagged = [], [], []
    scheduled_ids = set()
    for item in active:
        issues = order_issues(item)
        if issues:
            flagged.append({
                "medicine_id": item["medicine_id"],
                "generic_name": item["generic_name"],
                "issues": issues,
            })
            continue
        if item["frequency"]["type"] == "as_needed":
            prn.append({
                "medicine_id": item["medicine_id"],
                "generic_name": item["generic_name"],
                "strength": strength_text(item),
                "note": item["frequency"].get("text", "as needed"),
            })
            continue
        scheduled_ids.add(item["medicine_id"])
        for t in sorted(item["local_times"]):
            doses.append({
                "dose_id": f"{item['medicine_id']}@{day}T{t}",
                "medicine_id": item["medicine_id"],
                "generic_name": item["generic_name"],
                "strength": strength_text(item),
                "time": t,
                "quantity": dict(item["quantity_per_intake"]),
                "source_ref": item["source"]["ref"],
            })
    doses.sort(key=lambda d: (d["time"], d["medicine_id"]))

    by_unit: dict[str, float] = {}
    for dose in doses:
        unit = dose["quantity"]["unit"]
        by_unit[unit] = by_unit.get(unit, 0) + dose["quantity"]["value"]

    times = sorted({d["time"] for d in doses})
    summary.update({
        "active_home_medicines": len({m["medicine_id"] for m in active}),
        "scheduled_medicines": len(scheduled_ids),
        "as_needed_medicines": len(prn),
        "medicines_needing_verification": len(flagged),
        # Two medicines at 08:00 are two administrations in one time slot.
        # Two tablets of one medicine at 08:00 are one administration.
        "scheduled_administrations": len(doses),
        "distinct_intake_times": len(times),
        "intake_times": times,
        "quantities_by_unit": {u: _num(v) for u, v in sorted(by_unit.items())},
        "planned_doses": doses,
        "as_needed": prn,
        "needs_verification": flagged,
    })
    return summary


def dose_timeline(meds: dict | None, day: str, now_hhmm: str, reports=()) -> list[dict]:
    """Each planned dose beside whatever the patient reported about it.

    `schedule_state` only says whether the planned time has gone by. It says
    nothing about whether the dose was taken: that needs a patient report.
    """
    reported = {
        r["dose_id"]: r for r in reports
        if r.get("reported_by") == "patient" and r.get("status") in ("taken", "skipped")
    }
    out = []
    for dose in daily_summary(meds, day)["planned_doses"]:
        report = reported.get(dose["dose_id"])
        out.append({
            **dose,
            "schedule_state": "upcoming" if dose["time"] > now_hhmm else "time_passed",
            "patient_report": report,
            "adherence": f"reported_{report['status']}" if report else "unknown",
        })
    return out


def counts_line(summary: dict) -> str:
    """One sentence for the PDF and the console."""
    if summary["home_list_status"] == LIST_UNKNOWN:
        return "Home medicine list not reconciled: counts unknown."
    if summary["home_list_status"] == LIST_EMPTY:
        return "Home medicine list confirmed empty: 0 medicines, 0 scheduled administrations."
    qty = ", ".join(f"{v} {u}{'s' if v != 1 else ''}" for u, v in summary["quantities_by_unit"].items())
    return (
        f"{summary['active_home_medicines']} active home medicine(s) "
        f"({summary['scheduled_medicines']} scheduled, {summary['as_needed_medicines']} as needed, "
        f"{summary['medicines_needing_verification']} needing verification); "
        f"{summary['scheduled_administrations']} scheduled administration(s) in "
        f"{summary['distinct_intake_times']} time slot(s)"
        + (f" ({', '.join(summary['intake_times'])})" if summary["intake_times"] else "")
        + (f"; {qty}" if qty else "")
        + "."
    )
