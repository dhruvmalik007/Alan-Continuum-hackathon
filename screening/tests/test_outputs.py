"""The files a run produces: register, PDFs, manifests and the handoff agree."""

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from screening import contacts, pdf, pipeline
from screening.medications import counts_line
from screening.schema import VOICE_HANDOFF, validate

PASS_IDS = ["DEMO-001", "DEMO-002", "DEMO-004", "DEMO-005", "DEMO-008", "DEMO-009", "DEMO-010"]
CANCEL_IDS = ["DEMO-003", "DEMO-006", "DEMO-007"]


def squash(text: str) -> str:
    return " ".join(text.split())


class RunOutputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="alf-screening-"))
        cls.report = pipeline.run(out_dir=cls.out, provider="fixture", use_archive=False)
        cls.records = json.loads((cls.out / "restricted" / "patient_records.json").read_text(encoding="utf-8"))
        cls.pages = pdf.extract_text((cls.out / "screening_demo.pdf").read_bytes())
        cls.shareable = pdf.extract_text((cls.out / "screening_demo_shareable.pdf").read_bytes())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def load(self, name):
        return json.loads((self.out / name).read_text(encoding="utf-8"))

    def test_counts_reported_by_the_run(self):
        demo = self.report["demo"]
        self.assertEqual((demo["participants"], demo["PASS"], demo["CANCEL"]), (10, 7, 3))
        self.assertEqual((demo["pass_ids"], demo["cancel_ids"]), (PASS_IDS, CANCEL_IDS))
        self.assertEqual((demo["voice_ready"], demo["contacts_ready"]), (7, 7))
        self.assertEqual((demo["scheduled_check_ins"], demo["scheduled_evening_messages"]), (7, 14))
        self.assertEqual((demo["dry_run_check_ins_sent"], demo["dry_run_telegram_messages"]), (7, 14))
        self.assertEqual(self.report["provider"]["mode"], "offline_fixture")
        self.assertFalse(self.report["real_dispatch"])

    def test_missing_archive_is_marked_unrun_not_guessed(self):
        self.assertEqual(self.report["archive"]["status"], "unrun")
        self.assertIsNone(self.report["archive"]["PASS"])
        self.assertTrue(any("archive audit" in item for item in self.report["not_run"]))
        summary = self.load("archive_summary.json")
        self.assertEqual(summary["status"], "unrun")
        manifest = self.load("analysis_manifest.archive.json")
        self.assertEqual((manifest["count"], manifest["participants"], manifest["status"]), (0, [], "unrun"))
        self.assertIn("ARCHIVE AUDIT UNRUN", squash(self.pages[0]))

    def test_register_has_a_row_per_participant_with_every_column(self):
        rows = self.load("screening_register.json")["rows"]
        self.assertEqual([r["participant_id"] for r in rows], [f"DEMO-{i:03d}" for i in range(1, 11)])
        for row in rows:
            for column in ("origin", "age_or_band", "intake_case", "declared_independence", "declaring_role",
                           "decision", "reason", "evidence", "policy_version", "contact_readiness"):
                self.assertIn(column, row)
            self.assertEqual(row["origin"], "independent_demo")
            self.assertEqual(row["decision"], "PASS" if row["participant_id"] in PASS_IDS else "CANCEL")
            self.assertEqual(row["contact_readiness"],
                             "ready" if row["decision"] == "PASS" else "not_applicable_cancelled")
        with open(self.out / "screening_register.csv", encoding="utf-8", newline="") as handle:
            from_csv = list(csv.DictReader(handle))
        self.assertEqual([(r["participant_id"], r["decision"], r["reason_code"]) for r in from_csv],
                         [(r["participant_id"], r["decision"], r["reason_code"]) for r in rows])

    def test_manifest_and_handoff_are_pass_only(self):
        manifest = self.load("analysis_manifest.demo.json")
        self.assertEqual([p["participant_id"] for p in manifest["participants"]], PASS_IDS)
        handoff = self.load("voice_handoff.json")
        self.assertEqual(handoff["count"], 7)
        refs = self.records["participant_refs"]
        self.assertEqual(sorted(refs[h["participant_ref"]] for h in handoff["handoffs"]), PASS_IDS)
        schedule = self.load("evening_schedule.demo.json")
        self.assertEqual((schedule["check_ins"], schedule["evening_messages"]), (7, 14))
        scheduled = {refs[item["participant_ref"]] for item in schedule["items"]}
        self.assertEqual(sorted(scheduled), PASS_IDS)
        self.assertEqual(sorted(self.load("restricted/contact_plans.json")), sorted(h["contact_plan_ref"] for h in handoff["handoffs"]))
        self.assertEqual(sorted(self.load("restricted/medication_plans.json")), sorted(h["medication_plan_ref"] for h in handoff["handoffs"]))

    def test_cancelled_people_get_no_analysis_but_keep_their_intake(self):
        self.assertEqual(sorted(self.records["note_facts"]), PASS_IDS)
        for pid in CANCEL_IDS:
            self.assertIn(pid, self.records["records"])
            self.assertEqual(self.records["decisions"][pid]["decision"], "CANCEL")
        text = json.dumps(self.load("voice_handoff.json")) + json.dumps(self.load("evening_schedule.demo.json"))
        for pid in CANCEL_IDS:
            self.assertNotIn(pid, text)

    def test_handoff_is_minimal(self):
        handoff = self.load("voice_handoff.json")
        text = json.dumps(handoff, ensure_ascii=False)
        for item in handoff["handoffs"]:
            self.assertEqual(validate(item, VOICE_HANDOFF), [])
            self.assertEqual((item["language"], item["time_zone"]), ("en", "Europe/Paris"))
            self.assertEqual(item["voice_model"], "kyutai/moshiko-pytorch-bf16")
            self.assertEqual(item["emergency"], {"country": "FR", "numbers": ["15", "112"]})
        for record in self.records["records"].values():
            identity = record["identity"]
            for private in (identity["full_name"], identity["preferred_name"], identity["patient_phone"],
                            identity["birth_date"], record["participant_id"]):
                self.assertNotIn(private, text)
            for contact in record["contacts"]:
                self.assertNotIn(contact["full_name"], text)
                self.assertNotIn(contact["phone_e164"], text)
                self.assertNotIn(contact["chat_binding"]["chat_ref"], text)
            for item in record["medications"]["home"]:
                self.assertNotIn(item["generic_name"], text)
        leaky = dict(handoff["handoffs"][0], preferred_name="Élise")
        self.assertTrue(validate(leaky, VOICE_HANDOFF))

    def test_pdf_opens_with_separate_totals(self):
        front = squash(self.pages[0])
        self.assertIn("Totals, source and demo kept separate".upper(), front)
        self.assertIn("Source archive (Thryve synthetic wearables)", front)
        self.assertIn("Independent demo (fictional older adults)", front)
        self.assertIn("7 patient check-ins and 14 Telegram messages", front)
        self.assertIn("10 fictional people, DEMO-001 to DEMO-010", front)
        self.assertEqual(len(self.pages), 11, "one front page and one page per participant")

    def test_each_participant_page_matches_the_json(self):
        rows = {r["participant_id"]: r for r in self.load("screening_register.json")["rows"]}
        plans = self.load("restricted/medication_plans.json")
        summaries = {p["participant_id"]: p["summary"] for p in plans.values()}
        for n, (pid, record) in enumerate(self.records["records"].items(), start=1):
            page = squash(self.pages[n])
            identity = record["identity"]
            self.assertIn(f"{pid} {identity['full_name']}", page)
            self.assertIn(rows[pid]["decision"], page)
            self.assertIn(squash(rows[pid]["reason"]), page)
            self.assertIn(record["intake_case"]["evidence_ref"], page)
            self.assertIn(identity["birth_date"], page)
            self.assertIn(contacts.format_phone(identity["patient_phone"]), page)
            for contact in record["contacts"]:
                self.assertIn(contact["full_name"], page)
                self.assertIn(contact["relationship"], page)
                self.assertIn(contacts.format_phone(contact["phone_e164"]), page)
                self.assertIn("private chat bound", page)
            if pid in PASS_IDS:
                self.assertIn(squash(counts_line(summaries[pid])), page)
                for dose in summaries[pid]["planned_doses"]:
                    self.assertIn(dose["generic_name"], page)
                    self.assertIn(dose["time"], page)
                self.assertIn("18:30 Europe/Paris", page)
                self.assertIn("WEARABLE COVERAGE", page)
                self.assertIn("steps per day", page)
            else:
                self.assertIn("CANCELLED AT INTAKE", page)
                self.assertNotIn("WEARABLE COVERAGE", page)
                self.assertNotIn("Daily counts", page)

    def test_acceptance_example_is_on_the_demo_001_page(self):
        page = squash(self.pages[1])
        self.assertIn("2 active home medicine(s)", page)
        self.assertIn("3 scheduled administration(s) in 3 time slot(s) (08:00, 18:00, 20:00); 3 tablets.", page)
        self.assertIn("still upcoming 20:00", page)

    def test_unresolved_questions_are_shown(self):
        demo_008 = squash(self.pages[8])
        self.assertIn("insulin glargine", demo_008)
        self.assertIn("orders disagree", demo_008)
        self.assertIn("Verify before any reminder is generated.", demo_008)
        self.assertIn("left blank", squash(self.pages[7]))

    def test_shareable_export_masks_routing_fields(self):
        everything = squash(" ".join(self.shareable))
        for record in self.records["records"].values():
            numbers = [record["identity"]["patient_phone"]] + [c["phone_e164"] for c in record["contacts"]]
            for number in numbers:
                self.assertNotIn(contacts.format_phone(number), everything)
                self.assertNotIn(number, everything)
        self.assertIn("+33 6 39 98 ** **", everything)
        self.assertIn("routing fields are masked", everything)

    def test_no_pdf_contains_chat_ids_or_tokens(self):
        for pages in (self.pages, self.shareable):
            text = " ".join(pages)
            for forbidden in ("demo-chat://", "invite:", "chat_ref", "chat_id", "token"):
                self.assertNotIn(forbidden, text)

    def test_two_runs_give_identical_files(self):
        again = Path(tempfile.mkdtemp(prefix="alf-screening-again-"))
        try:
            pipeline.run(out_dir=again, provider="fixture", use_archive=False)
            for name in ("screening_demo.pdf", "screening_demo_shareable.pdf", "screening_register.csv",
                         "voice_handoff.json", "analysis_manifest.demo.json", "evening_schedule.demo.json",
                         "restricted/thryve_senior_demo.json"):
                self.assertEqual((self.out / name).read_bytes(), (again / name).read_bytes(), name)
        finally:
            shutil.rmtree(again, ignore_errors=True)

    def test_a_supplied_schema_3_demo_file_is_loaded(self):
        supplied = Path(tempfile.mkdtemp(prefix="alf-demo-"))
        try:
            source = self.out / "restricted" / "thryve_senior_demo.json"
            shutil.copy(source, supplied / "thryve_senior_demo.json")
            report = pipeline.run(demo_path=str(supplied / "thryve_senior_demo.json"), out_dir=supplied / "out",
                                  provider="none", use_archive=False)
            self.assertTrue(report["demo"]["source"].startswith("loaded "))
            self.assertEqual((report["demo"]["PASS"], report["demo"]["CANCEL"]), (7, 3))
            self.assertEqual((report["provider"]["mode"], report["demo"]["note_facts"]), ("none", 0))
        finally:
            shutil.rmtree(supplied, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
