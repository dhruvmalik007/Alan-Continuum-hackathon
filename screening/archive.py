"""Read-only audit of the Thryve hackathon archive: what it can and cannot answer.

The ZIP is opened with `zipfile` in read mode and nothing is extracted to
disk. `users.csv`, the bundled README and the licence are read; each user's
relative data paths are resolved inside the ZIP; daily and epoch files are
read on demand, a few at a time.

The summary this module returns holds counts and field names only. It carries
no participant row, so it can be written next to the demo outputs without
putting archive data anywhere new.

A metric is always interpreted by its table *and* its type ID. Type 2000 is
"minutes asleep" in a daily file and "an interval during which the user was
asleep" in an epoch file. Reading one as the other is the classic mistake.
"""

from __future__ import annotations

import csv
import hashlib
import io
import posixpath
import re
import statistics
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import POLICY_VERSION
from .intake import AGE_MAX, AGE_MIN, EligibilityInput, evaluate, parse_age_band

ZIP_STEM = "hackathon_thryve_wearable_data_1k"
ZIP_NAME = f"{ZIP_STEM}.zip"

# Column order as it is in the supplied file (the README lists them in a
# slightly different order).
USERS_COLUMNS = [
    "user_id", "gender", "age_band", "profile", "profile_name", "data_source", "data_source_id",
    "daily_data_types", "first_day", "last_day", "days_with_data", "daily_file",
    "epoch_data_types", "epoch_file",
]
DAILY_COLUMNS = ["day", "data_type_id", "data_type", "value"]
EPOCH_COLUMNS = ["start", "end", "data_type_id", "data_type", "value"]

# The facts verified for the supplied version. A different input is reported
# as a version mismatch rather than silently accepted.
EXPECTED = {
    "users": 1000,
    "age_bands": {"20-29": 100, "30-39": 252, "40-49": 300, "50-59": 248, "60-69": 100},
    "data_year": [2025],
    "eligible_at_recorded_age": 0,
}

# (table, type ID) -> name, unit, how to read the value
METRICS = {
    ("daily", 1000): ("Steps", "steps per day", "integer"),
    ("daily", 2000): ("SleepDuration", "minutes asleep", "integer"),
    ("daily", 2100): ("SleepStartTime", "local wall-clock time, no time zone", "timestamp"),
    ("daily", 2101): ("SleepEndTime", "local wall-clock time, no time zone", "timestamp"),
    ("daily", 3001): ("HeartRateResting", "beats per minute", "integer"),
    ("daily", 3030): ("VO2max", "ml/kg/min, as the device estimates it", "decimal"),
    ("epoch", 1000): ("Steps", "steps in the 15-minute interval", "decimal"),
    ("epoch", 1011): ("ActiveBurnedCalories", "kcal in the 15-minute interval", "decimal"),
    ("epoch", 3000): ("HeartRate", "mean beats per minute over the interval", "integer"),
    ("epoch", 2000): ("SleepStateBinary", "interval asleep (value is always true)", "flag"),
    ("epoch", 2001): ("SleepInBedBinary", "interval in bed (value is always true)", "flag"),
    ("epoch", 2002): ("SleepREMBinary", "interval in REM sleep (value is always true)", "flag"),
    ("epoch", 2003): ("SleepDeepBinary", "interval in deep sleep (value is always true)", "flag"),
    ("epoch", 2005): ("SleepLightBinary", "interval in light sleep (value is always true)", "flag"),
    ("epoch", 2006): ("SleepAwakeBinary", "interval awake in bed (value is always true)", "flag"),
}

# What the pilot needs and the archive does not hold, and how each was looked for.
_ABSENT = [
    ("exact age", r"^(age|age_years|exact_age)$", "only age_band, in 10-year bands"),
    ("birth date", r"birth|dob", "no such column"),
    ("diagnoses", r"diagnos|condition|icd|disease", "no such column; behaviour clusters are not diagnoses"),
    ("prescriptions", r"prescri|medic|drug|dose", "no such column"),
    ("check-in ability (independence declaration)", r"independ|check.?in|supervis|autonom", "no such column"),
    ("consent", r"consent", "no such column"),
    ("phone numbers", r"phone|msisdn|mobile|tel$", "no such column"),
    ("Telegram accounts", r"telegram|chat", "no such column"),
]
_TEMPERATURE = re.compile(r"temp", re.I)
_TZ_SUFFIX = re.compile(r"(Z|[+-]\d{2}:?\d{2})$")

CAUTIONS = [
    "The data is synthetic; its composition is fixed by design and describes no real user base.",
    "Behaviour-cluster names describe activity and sleep habits. They are not diagnoses or risk scores.",
    "No diagnosis, fever or supervision need is inferred from steps, sleep, heart rate or a cluster name.",
    "Timestamps are local wall-clock times with no time zone and are kept that way.",
    "A day or interval with no row is missing, not zero.",
]


def find_zip(explicit: str | None = None) -> Path | None:
    """The explicit --zip path, else the working directory, else ~/Downloads."""
    if explicit:
        path = Path(explicit).expanduser()
        return path if path.is_file() else None
    for folder in (Path.cwd(), Path.home() / "Downloads"):
        exact = folder / ZIP_NAME
        if exact.is_file():
            return exact
        copies = sorted(folder.glob(f"{ZIP_STEM}*(1).zip"))
        if copies:
            return copies[0]
    return None


def interpret(table: str, type_id: int) -> dict:
    """What a type ID means in this table. Unknown stays unknown."""
    name, unit, kind = METRICS.get((table, int(type_id)), (None, "unknown", "text"))
    return {"table": table, "data_type_id": int(type_id), "data_type": name, "unit": unit, "value_kind": kind}


def typed_value(table: str, type_id: int, raw: str):
    """Convert one `value` cell according to its table and type together."""
    kind = interpret(table, type_id)["value_kind"]
    if kind == "integer":
        return int(float(raw))
    if kind == "decimal":
        return float(raw)
    if kind == "flag":
        return raw.strip().lower() == "true"
    if kind == "timestamp":
        return naive_timestamp(raw)
    return raw


def naive_timestamp(raw: str) -> datetime:
    """A source timestamp, kept without a time zone. One with a zone is refused."""
    if _TZ_SUFFIX.search(raw.strip()):
        raise ValueError(f"timestamp {raw!r} carries a time zone; the source format has none")
    return datetime.fromisoformat(raw.strip())


class Archive:
    """The ZIP, opened read-only. Use as a context manager."""

    def __init__(self, path):
        self.path = Path(path)
        self._zip = zipfile.ZipFile(self.path, "r")
        self.names = [n for n in self._zip.namelist() if not n.endswith("/")]
        self._name_set = set(self.names)
        users = [n for n in self.names if posixpath.basename(n) == "users.csv"]
        if len(users) != 1:
            raise ValueError(f"expected one users.csv in the archive, found {len(users)}")
        self.users_name = users[0]
        self.root = posixpath.dirname(self.users_name)
        self.readme_name = self._first(lambda b: b.lower().startswith("readme"))
        self.license_name = self._first(lambda b: b.lower().startswith("licen"))
        self.read_on_demand: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._zip.close()

    def _first(self, wanted):
        for name in self.names:
            if posixpath.dirname(name) == self.root and wanted(posixpath.basename(name)):
                return name
        return None

    def text(self, name: str | None) -> str:
        return self._zip.read(name).decode("utf-8", "replace") if name else ""

    def _rows(self, name: str):
        with self._zip.open(name) as handle:
            yield from csv.DictReader(io.TextIOWrapper(handle, "utf-8-sig"))

    def users(self) -> list[dict]:
        return list(self._rows(self.users_name))

    def resolve(self, relative: str) -> tuple[str | None, bool]:
        """A users.csv path, resolved inside the ZIP. (name, exists)."""
        if not relative or relative.startswith("/") or ".." in relative.split("/"):
            return None, False
        name = posixpath.normpath(posixpath.join(self.root, relative))
        return name, name in self._name_set

    def header(self, name: str) -> list[str]:
        with self._zip.open(name) as handle:
            return next(csv.reader(io.TextIOWrapper(handle, "utf-8-sig")), [])

    def table(self, name: str):
        """Rows of one daily or epoch file, read only when asked for."""
        self.read_on_demand.append(name)
        return self._rows(name)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _deletion_sentence(*texts: str) -> str | None:
    for text in texts:
        match = re.search(r"[^.\n]*\bDelete\b[^.\n]*\.", text)
        if match:
            return match.group(0).strip()
    return None


def _type_ids(cell: str) -> list[int]:
    return [int(tok) for tok in (cell or "").split() if tok.isdigit()]


def _sample_table(archive: Archive, name: str, table: str) -> dict:
    """Read one data file and describe it: types, units, date span, time zones."""
    seen: Counter = Counter()
    first = last = None
    with_zone = 0
    stamp_columns = ["day"] if table == "daily" else ["start", "end"]
    for row in archive.table(name):
        type_id = int(row["data_type_id"])
        seen[(type_id, row["data_type"])] += 1
        for column in stamp_columns:
            stamp = row[column]
            if _TZ_SUFFIX.search(stamp) and "T" in stamp:
                with_zone += 1
            first = stamp if first is None or stamp < first else first
            last = stamp if last is None or stamp > last else last
        if interpret(table, type_id)["value_kind"] == "timestamp" and _TZ_SUFFIX.search(row["value"]):
            with_zone += 1
    return {
        "file": name,
        "rows": sum(seen.values()),
        "types": [
            {**interpret(table, type_id), "name_in_file": label, "rows": count,
             "name_matches_catalog": interpret(table, type_id)["data_type"] == label}
            for (type_id, label), count in sorted(seen.items())
        ],
        "first": first,
        "last": last,
        "values_with_time_zone": with_zone,
    }


def audit(zip_path) -> dict:
    """Open the archive read-only and report what it holds. No rows are returned."""
    path = Path(zip_path)
    with Archive(path) as archive:
        readme, licence = archive.text(archive.readme_name), archive.text(archive.license_name)
        header = archive.header(archive.users_name)
        rows = archive.users()

        ids = [r.get("user_id", "") for r in rows]
        bands = Counter(r.get("age_band", "") for r in rows)

        resolved = {"daily": [], "epoch": []}
        problems = []
        for row in rows:
            for table, column in (("daily", "daily_file"), ("epoch", "epoch_file")):
                name, exists = archive.resolve(row.get(column, ""))
                expected_tail = f"{table}/{row.get('user_id')}.csv"
                if not exists or not name.endswith(expected_tail):
                    problems.append(f"{row.get('user_id')}: {column} does not resolve to {expected_tail}")
                else:
                    resolved[table].append(name)
        referenced = set(resolved["daily"]) | set(resolved["epoch"])
        data_files = [n for n in archive.names if re.search(r"/(daily|epoch)/[^/]+\.csv$", "/" + n)]
        unreferenced = [n for n in data_files if n not in referenced]

        years = sorted({int(r[c][:4]) for r in rows for c in ("first_day", "last_day") if r.get(c)})
        days = [int(r["days_with_data"]) for r in rows if (r.get("days_with_data") or "").isdigit()]

        by_source: dict[str, dict] = {}
        for row in rows:
            source = by_source.setdefault(
                row.get("data_source", "?"), {"users": 0, "daily": Counter(), "epoch": Counter()}
            )
            source["users"] += 1
            source["daily"].update(_type_ids(row.get("daily_data_types")))
            source["epoch"].update(_type_ids(row.get("epoch_data_types")))
        all_type_ids = {
            (table, type_id) for s in by_source.values() for table in ("daily", "epoch") for type_id in s[table]
        }

        # Read a few files on demand: the first user of each data source.
        samples = {"daily": [], "epoch": []}
        first_of_source = {}
        for row in sorted(rows, key=lambda r: r.get("user_id", "")):
            first_of_source.setdefault(row.get("data_source"), row)
        for row in first_of_source.values():
            for table, column in (("daily", "daily_file"), ("epoch", "epoch_file")):
                name, exists = archive.resolve(row.get(column, ""))
                if exists:
                    samples[table].append(_sample_table(archive, name, table))
        daily_header = archive.header(resolved["daily"][0]) if resolved["daily"] else []
        epoch_header = archive.header(resolved["epoch"][0]) if resolved["epoch"] else []

        # The screening rule, applied to each participant at their recorded age.
        decisions, reasons, wholly_in_range = Counter(), Counter(), 0
        for row in rows:
            band = parse_age_band(row.get("age_band"))
            if band and band[0] >= AGE_MIN and band[1] <= AGE_MAX:
                wholly_in_range += 1
            decision = evaluate(EligibilityInput(age_band=band or (None, None)))
            decisions[decision.decision] += 1
            reasons.update(decision.failed)

        columns = [c.lower() for c in header]
        missing = []
        for label, pattern, note in _ABSENT:
            found = [c for c in columns if re.search(pattern, c)]
            missing.append({"field": label, "absent": not found, "checked": f"users.csv columns ({note})"})
        sampled_names = {t["name_in_file"] for group in samples.values() for s in group for t in s["types"]}
        catalog_names = {METRICS[key][0] for key in all_type_ids if key in METRICS}
        temperature = [n for n in sampled_names | catalog_names if _TEMPERATURE.search(n or "")]
        missing.append({
            "field": "temperature measurements",
            "absent": not temperature,
            "checked": "data type IDs listed in users.csv and the type names in the files read",
        })

        sampled_zone = sum(s["values_with_time_zone"] for group in samples.values() for s in group)
        checks = [
            ("users in users.csv", EXPECTED["users"], len(rows)),
            ("unique user IDs", EXPECTED["users"], len(set(ids))),
            ("age-band counts", EXPECTED["age_bands"], dict(sorted(bands.items()))),
            ("one daily file per user", EXPECTED["users"], len(set(resolved["daily"]))),
            ("one epoch file per user", EXPECTED["users"], len(set(resolved["epoch"]))),
            ("data files not referenced by users.csv", 0, len(unreferenced)),
            ("year covered", EXPECTED["data_year"], years),
            ("participants whose age band lies within 70-100", EXPECTED["eligible_at_recorded_age"], wholly_in_range),
            ("participants passing the rule", 0, decisions["PASS"]),
            ("users.csv columns", USERS_COLUMNS, header),
            ("daily columns", DAILY_COLUMNS, daily_header),
            ("epoch columns", EPOCH_COLUMNS, epoch_header),
            ("fields the pilot needs that are absent", len(missing), sum(1 for m in missing if m["absent"])),
            ("sampled values carrying a time zone", 0, sampled_zone),
        ]
        acceptance = [{"check": c, "expected": e, "actual": a, "ok": e == a} for c, e, a in checks]
        mismatches = [c["check"] for c in acceptance if not c["ok"]]

        return {
            "status": "audited",
            "origin": "archive",
            "zip": {
                "path": str(path),
                "bytes": path.stat().st_size,
                "sha256": _sha256(path),
                "opened": "read-only with zipfile; nothing extracted to disk",
            },
            "files_used": {
                "users": archive.users_name,
                "readme": archive.readme_name,
                "license": archive.license_name,
                "data_paths_resolved": {"daily": len(resolved["daily"]), "epoch": len(resolved["epoch"])},
                "data_files_read_on_demand": list(archive.read_on_demand),
                "path_problems": problems[:20],
            },
            "participants": {
                "rows": len(rows),
                "unique_ids": len(set(ids)),
                "duplicate_ids": len(ids) - len(set(ids)),
                "id_range": [min(ids), max(ids)] if ids else [],
                "by_age_band": dict(sorted(bands.items())),
                "by_gender": dict(sorted(Counter(r.get("gender", "") for r in rows).items())),
                "by_data_source": {k: v["users"] for k, v in sorted(by_source.items())},
                "behaviour_clusters_descriptive_only": dict(
                    sorted(Counter(r.get("profile_name", "") for r in rows).items())
                ),
            },
            "fields": {
                "users_csv": header,
                "daily": daily_header,
                "epoch": epoch_header,
                "missing_for_the_pilot": missing,
            },
            "coverage": {
                "first_day": min((r["first_day"] for r in rows if r.get("first_day")), default=None),
                "last_day": max((r["last_day"] for r in rows if r.get("last_day")), default=None),
                "days_with_data": {
                    "min": min(days), "median": statistics.median(days), "max": max(days),
                } if days else None,
                "by_data_source": {
                    source: {
                        "users": info["users"],
                        "daily_types": {
                            f"{t} {METRICS.get(('daily', t), ('?',))[0]}": n for t, n in sorted(info["daily"].items())
                        },
                        "epoch_types": {
                            f"{t} {METRICS.get(('epoch', t), ('?',))[0]}": n for t, n in sorted(info["epoch"].items())
                        },
                    }
                    for source, info in sorted(by_source.items())
                },
            },
            "metric_catalog": [interpret(table, type_id) for table, type_id in sorted(METRICS)],
            "files_sampled": samples,
            "screening": {
                "policy_version": POLICY_VERSION,
                "evaluated": len(rows),
                "PASS": decisions["PASS"],
                "CANCEL": decisions["CANCEL"],
                "age_band_wholly_within_70_100": wholly_in_range,
                "failed_criteria": dict(sorted(reasons.items())),
                "note": (
                    "Every participant is cancelled at their recorded age band. The archive also holds no "
                    "consent and no independence declaration, so no participant could be enrolled from it."
                ),
            },
            "acceptance_checks": acceptance,
            "version_match": not mismatches,
            "version_mismatches": mismatches,
            "terms": {
                "summary": "For use within the hackathon only; do not pass on or publish.",
                "deletion_instruction": _deletion_sentence(licence, readme),
                "license_file": archive.license_name,
            },
            "cautions": CAUTIONS,
        }


def unrun(reason: str) -> dict:
    """The summary written when the ZIP is not available."""
    return {
        "status": "unrun",
        "origin": "archive",
        "reason": reason,
        "note": "The archive audit did not run. Only the independent demo was produced.",
        "screening": None,
        "acceptance_checks": [],
        "version_match": None,
    }
