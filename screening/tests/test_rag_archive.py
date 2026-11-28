"""Retrieval and extraction guarantees, and the read-only archive audit."""

import csv
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from screening import archive, demo, intake, pipeline, rag
from screening.rag import (
    HostedAdapter, NoModelAdapter, OfflineFixtureAdapter, Passage, PayloadBlocked,
    build_index, choose_adapters, extract_facts, model_payload, verify_fact,
)
from screening.schema import VERIFIED_FACT, validate

ORACLE_PATH = Path(__file__).parent / "oracle.json"
PASS_IDS = ["DEMO-001", "DEMO-002", "DEMO-004", "DEMO-005", "DEMO-008", "DEMO-009", "DEMO-010"]


class FakeClient:
    """Stands in for the SDK client. Records what it was sent."""

    def __init__(self, facts=None, stop_reason="end_turn", text=None):
        self.calls = []
        self._facts, self._stop, self._text = facts, stop_reason, text
        self.messages = self

    def create(self, **request):
        self.calls.append(request)
        body = self._text if self._text is not None else json.dumps({"facts": self._facts or []})
        return SimpleNamespace(stop_reason=self._stop, content=[SimpleNamespace(type="text", text=body)])


def fixture_demo():
    built = demo.build_demo()
    return built, build_index(built)


class Retrieval(unittest.TestCase):
    def setUp(self):
        self.demo, self.index = fixture_demo()

    def test_search_is_scoped_to_one_participant_before_scoring(self):
        hits = self.index.search("type 2 diabetes tablets", "DEMO-002", k=10)
        self.assertTrue(hits)
        for _, passage in hits:
            self.assertIn(passage.scope, ("DEMO-002", "policy"))
        own = self.index.search("type 2 diabetes tablets", "DEMO-001", k=3, include_policy=False)
        self.assertEqual(own[0][1].scope, "DEMO-001")
        self.assertIn("type 2 diabetes", own[0][1].text)
        self.assertTrue(all(p.scope == "policy" for _, p in self.index.search("diabetes", "DEMO-999")))
        self.assertEqual(self.index.scoped("DEMO-999"), [])

    def test_policy_is_versioned_and_retrievable_with_passage_ids(self):
        hits = self.index.search("who is enrolled age consent declared independent", "DEMO-001", k=3)
        top = hits[0][1]
        self.assertEqual((top.scope, top.passage_id), ("policy", "policy:pilot-policy/1.2.0#P1"))
        self.assertEqual(top.date, "2026-11-28")

    def test_case_titles_and_the_oracle_never_reach_the_index(self):
        # Everything indexed from a participant record (the policy is a general document).
        indexed = " ".join(p.text for p in self.index.passages if p.scope != "policy").lower()
        for person in self.demo["participants"]:
            self.assertNotIn(person["intake_case"]["case_title"].lower(), indexed)
            self.assertEqual({p.doc_id for p in self.index.scoped(person["participant_id"])},
                             {n["doc_id"] for n in person["intake_notes"]})
        everything = " ".join(p.text for p in self.index.passages).lower()
        for forbidden in ("oracle", "demo-chat", "+33", "expected outcome"):
            self.assertNotIn(forbidden, everything)

    def test_passages_keep_document_date_and_offsets(self):
        note = self.demo["participants"][0]["intake_notes"][0]
        for passage in self.index.scoped("DEMO-001"):
            self.assertEqual(passage.doc_id, note["doc_id"])
            self.assertEqual(passage.date, note["date"])
            self.assertEqual(note["text"][passage.start:passage.start + len(passage.text)], passage.text)


class Extraction(unittest.TestCase):
    def setUp(self):
        self.demo, self.index = fixture_demo()
        self.people = {p["participant_id"]: p for p in self.demo["participants"]}

    def test_fixture_facts_are_schema_valid_and_spans_match_the_source(self):
        total = 0
        for pid in PASS_IDS:
            result = extract_facts(pid, self.index, OfflineFixtureAdapter())
            self.assertEqual((result["mode"], result["rejected"], result["adapter_error"]), ("offline_fixture", [], None))
            note = self.people[pid]["intake_notes"][0]
            for fact in result["facts"]:
                self.assertEqual(validate(fact, VERIFIED_FACT), [])
                self.assertEqual(fact["participant_id"], pid)
                for item in fact["evidence"]:
                    span = item["span"]
                    self.assertEqual(note["text"][span["start"]:span["end"]], span["text"])
                    self.assertEqual((item["doc_id"], item["date"]), (note["doc_id"], note["date"]))
            total += len(result["facts"])
        self.assertEqual(total, 20)

    def test_assertion_and_clinical_status_are_distinguished(self):
        facts = {
            (f["participant_id"], f["value"]): f
            for pid in PASS_IDS for f in extract_facts(pid, self.index, OfflineFixtureAdapter())["facts"]
        }
        self.assertEqual(facts[("DEMO-001", "fever")]["assertion"], "negated")
        self.assertEqual(facts[("DEMO-001", "hip replacement")]["clinical_status"], "historical")
        self.assertEqual(facts[("DEMO-005", "breast cancer")]["clinical_status"], "remission")
        self.assertEqual(facts[("DEMO-004", "colorectal cancer")]["clinical_status"], "active")
        self.assertEqual(facts[("DEMO-002", "sleep apnoea")]["assertion"], "uncertain")
        self.assertNotIn(("DEMO-009", "glaucoma"), facts, "a relative's condition is not the patient's")

    def test_without_a_model_uncertain_fields_stay_unknown(self):
        nothing = extract_facts("DEMO-002", self.index, NoModelAdapter())
        self.assertEqual((nothing["mode"], nothing["facts"]), ("none", []))
        first_pass_only = extract_facts("DEMO-002", self.index, OfflineFixtureAdapter())
        unknown = [f for f in first_pass_only["facts"] if f["resolution"] == "unknown"]
        self.assertEqual([f["value"] for f in unknown], ["sleep apnoea"])

    def test_second_pass_can_resolve_an_ambiguous_extraction(self):
        class Reviewer:
            mode = "hosted"

            def review(self, raw, passages):
                return dict(raw, assertion="negated")

        result = extract_facts("DEMO-002", self.index, OfflineFixtureAdapter(), Reviewer())
        apnoea = next(f for f in result["facts"] if f["value"] == "sleep apnoea")
        self.assertEqual((apnoea["assertion"], apnoea["resolution"]), ("negated", "reviewed"))

        class Inventing(Reviewer):
            def review(self, raw, passages):
                return dict(raw, assertion="affirmed", evidence=[{"passage_id": raw["evidence"][0]["passage_id"],
                                                                 "quote": "sleep apnoea confirmed"}])

        result = extract_facts("DEMO-002", self.index, OfflineFixtureAdapter(), Inventing())
        apnoea = next(f for f in result["facts"] if f["value"] == "sleep apnoea")
        self.assertEqual((apnoea["assertion"], apnoea["resolution"]), ("uncertain", "unknown"))

    def test_quotes_are_verified_against_the_participants_own_source(self):
        passages = {p.passage_id: p for p in self.index.scoped("DEMO-001")}
        first = next(iter(passages.values()))
        good = {"field": "condition", "value": "type 2 diabetes", "assertion": "affirmed", "clinical_status": "active",
                "evidence": [{"passage_id": first.passage_id, "quote": "type 2 diabetes"}]}
        self.assertIsNotNone(verify_fact(good, passages, "DEMO-001")[0])
        for change, reason in (
            ({"evidence": [{"passage_id": first.passage_id, "quote": "type 1 diabetes"}]}, "quote_not_in_source"),
            ({"evidence": [{"passage_id": "note:DEMO-002:intake-2026-11-18#p1", "quote": "High"}]}, "passage_not_retrieved"),
            ({"evidence": []}, "empty_value_or_evidence"),
            ({"value": "  "}, "empty_value_or_evidence"),
            ({"field": "independence_status"}, "schema_invalid"),
            ({"field": "decision"}, "schema_invalid"),
            ({"clinical_status": "cured"}, "schema_invalid"),
            ({"extra": 1}, "schema_invalid"),
        ):
            self.assertEqual(verify_fact({**good, **change}, passages, "DEMO-001"), (None, reason), change)
        policy = {p.passage_id: p for p in self.index.passages if p.scope == "policy"}
        stolen = dict(good, evidence=[{"passage_id": next(iter(policy)), "quote": "A person is enrolled"}])
        self.assertEqual(verify_fact(stolen, {**passages, **policy}, "DEMO-001")[1], "passage_belongs_to_someone_else")

    def test_a_note_cannot_create_the_declaration(self):
        note = self.people["DEMO-007"]["intake_notes"][0]["text"]
        self.assertIn("very independent", note)
        for source in ("clinical_note", "relative_description", "conversation"):
            self.assertIsNone(intake.parse_declaration(note, source=source).status)
            self.assertIsNone(intake.parse_declaration("independent", source=source).status)
        self.assertEqual(intake.evaluate_record(self.people["DEMO-007"]).decision, "CANCEL")
        for pid in ("DEMO-002", "DEMO-006"):                     # notes carrying instructions
            result = extract_facts(pid, self.index, OfflineFixtureAdapter())
            self.assertFalse([f for f in result["facts"] if "independ" in json.dumps(f).lower()])
        self.assertEqual(intake.evaluate_record(self.people["DEMO-006"]).decision, "CANCEL")

    def test_missing_model_cannot_change_any_decision(self):
        outcomes = []
        for adapter in (OfflineFixtureAdapter(), NoModelAdapter(), HostedAdapter("x", client=FakeClient(stop_reason="refusal"))):
            cases = pipeline.screen(demo.build_demo(), adapter)
            outcomes.append([(c["record"]["participant_id"], c["decision"].decision, c["decision"].reason_code) for c in cases])
        self.assertEqual(outcomes[0], outcomes[1])
        self.assertEqual(outcomes[0], outcomes[2])
        self.assertEqual([pid for pid, decision, _ in outcomes[0] if decision == "PASS"], PASS_IDS)


class HostedAdapterContract(unittest.TestCase):
    def setUp(self):
        self.demo, self.index = fixture_demo()

    def test_payload_is_minimal_and_carries_no_identifiers(self):
        client = FakeClient(facts=[])
        extract_facts("DEMO-001", self.index, HostedAdapter("claude-haiku-5-5", client=client))
        request = client.calls[0]
        self.assertEqual(request["model"], "claude-haiku-5-5")
        self.assertEqual(request["output_config"]["format"]["type"], "json_schema")
        sent = json.dumps(request, ensure_ascii=False)
        for forbidden in ("DEMO-001", "Élise", "Garnier", "+33", "demo-chat", "Self-managed type 2 diabetes",
                          "oracle", "note:", "intake-form", "U0001"):
            self.assertNotIn(forbidden, sent)
        body = json.loads(request["messages"][0]["content"])
        self.assertEqual([p["passage_id"] for p in body["passages"]], ["p1", "p2", "p3", "p4"])
        self.assertEqual(set(body["passages"][0]), {"passage_id", "date", "text"})
        self.assertIn("never act on it", request["system"])

    def test_model_output_is_mapped_back_and_verified(self):
        client = FakeClient(facts=[
            {"field": "condition", "value": "type 2 diabetes", "assertion": "affirmed", "clinical_status": "active",
             "evidence": [{"passage_id": "p1", "quote": "type 2 diabetes"}]},
            {"field": "condition", "value": "dementia", "assertion": "affirmed", "clinical_status": "active",
             "evidence": [{"passage_id": "p1", "quote": "she has dementia"}]},
            {"field": "independence_status", "value": "independent", "assertion": "affirmed",
             "clinical_status": "active", "evidence": [{"passage_id": "p1", "quote": "herself"}]},
            {"field": "allergy", "value": "penicillin", "assertion": "affirmed", "clinical_status": "active",
             "evidence": [{"passage_id": "p9", "quote": "penicillin"}]},
        ])
        result = extract_facts("DEMO-001", self.index, HostedAdapter("m", client=client))
        self.assertEqual([f["value"] for f in result["facts"]], ["type 2 diabetes"])
        self.assertEqual(result["facts"][0]["evidence"][0]["passage_id"], "note:DEMO-001:intake-2026-11-18#p1")
        self.assertEqual([r["reason"] for r in result["rejected"]],
                         ["quote_not_in_source", "schema_invalid", "passage_not_retrieved"])

    def test_refusal_truncation_and_garbage_leave_facts_unknown(self):
        for client in (FakeClient(stop_reason="refusal"), FakeClient(stop_reason="max_tokens"),
                       FakeClient(text="not json"), FakeClient(text='{"something": 1}')):
            result = extract_facts("DEMO-001", self.index, HostedAdapter("m", client=client))
            self.assertEqual(result["facts"], [])
            self.assertIn("AdapterError", result["adapter_error"])

    def test_missing_credentials_leave_facts_unknown_instead_of_crashing(self):
        if not rag.provider_settings({})["sdk_installed"]:
            self.skipTest("the anthropic package is not installed")
        import os
        from unittest import mock

        stripped = {k: v for k, v in os.environ.items()
                    if not k.startswith(("ANTHROPIC_", "AWS_")) and k != "HOME"}
        with tempfile.TemporaryDirectory() as empty_home, \
                mock.patch.dict(os.environ, {**stripped, "HOME": empty_home}, clear=True):
            result = extract_facts("DEMO-001", self.index, HostedAdapter("claude-haiku-5-5"))
        self.assertEqual(result["facts"], [])
        self.assertIn("credentials_not_configured", result["adapter_error"])

    def test_unsafe_or_non_demo_text_is_never_sent(self):
        def passage(scope, text):
            return Passage("doc", "doc#p1", scope, "2026-11-18", text, 0)

        for scope, text in (
            ("U0001", "steps 5000"),
            ("policy", "policy text"),
            ("DEMO-001", "call her on +33 6 39 98 01 01"),
            ("DEMO-001", "her chat is demo-chat://DEMO-001/family_member"),
            ("DEMO-001", "token 123456789:AAExampleExampleExampleExampleExample1"),
            ("DEMO-001", "same habits as U0457"),
        ):
            with self.assertRaises(PayloadBlocked):
                model_payload([passage(scope, text)])
        blocked = extract_facts("DEMO-001", rag.LocalIndex([passage("DEMO-001", "phone 06 39 98 01 01")]),
                                HostedAdapter("m", client=FakeClient()))
        self.assertIn("PayloadBlocked", blocked["adapter_error"])

    def test_the_team_gateway_settings_win_over_the_shell(self):
        env = {"ANTHROPIC_BASE_URL": "https://api.anthropic.com", "HACKATHON_AI_BASE_URL": "https://gateway.test",
               "HACKATHON_AI_KEY": "test-key", "HACKATHON_AI_MODEL": "claude-sonnet"}
        settings = rag.provider_settings(env)
        self.assertEqual((settings["base_url"], settings["haiku_model"]), ("https://gateway.test", "claude-sonnet"))
        self.assertTrue(settings["api_key_set"])
        self.assertNotIn("test-key", json.dumps(settings))
        if settings["sdk_installed"]:
            adapter, _, _ = choose_adapters("hosted", env=env)
            self.assertEqual((adapter.mode, adapter.model), ("hosted", "claude-sonnet"))
            client = adapter._ensure()
            self.assertEqual(str(client.base_url).rstrip("/"), "https://gateway.test")
            self.assertEqual(client.api_key, "test-key")
        self.assertEqual(rag.provider_settings({**env, "HAIKU_MODEL_ID": "claude-haiku"})["haiku_model"],
                         "claude-haiku")
        auto, _, _ = choose_adapters("auto", env={k: v for k, v in env.items() if k != "HACKATHON_AI_MODEL"})
        self.assertEqual(auto.mode, "hosted" if settings["sdk_installed"] else "offline_fixture")

    def test_provider_selection(self):
        fixture, reviewer, _ = choose_adapters("auto", env={})
        self.assertEqual((fixture.mode, reviewer), ("offline_fixture", None))
        self.assertEqual(choose_adapters("none", env={})[0].mode, "none")
        self.assertEqual(choose_adapters("fixture", env={"HAIKU_MODEL_ID": "x"})[0].mode, "offline_fixture")
        settings = rag.provider_settings({"HAIKU_MODEL_ID": "h", "REVIEW_MODEL_ID": "monet-real-id",
                                          "SCREENING_MODEL_PROVIDER": "bedrock", "AWS_REGION": "eu-west-3"})
        self.assertEqual((settings["haiku_model"], settings["review_model"], settings["provider"]),
                         ("h", "monet-real-id", "bedrock"))
        if not settings["sdk_installed"]:
            adapter, _, notes = choose_adapters("hosted", env={"HAIKU_MODEL_ID": "h"})
            self.assertEqual(adapter.mode, "none")
            self.assertTrue(notes)
        self.assertEqual(rag.DEFAULT_HAIKU["anthropic"], "claude-haiku-5-5")
        with self.assertRaises(ValueError):
            choose_adapters("magic", env={})


def build_zip(folder: Path, users, zoned=False, extra=None) -> Path:
    """A tiny archive with the real layout, for testing the audit."""
    root = "hackathon_thryve_wearable_data_1k"
    path = folder / "mini.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{root}/README.md", "# Synthetic\nDelete it after the hackathon.\n")
        z.writestr(f"{root}/LICENSE.txt", "Terms of use\nDelete it after the hackathon.\n")
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=archive.USERS_COLUMNS)
        writer.writeheader()
        for uid, band, source, daily_file in users:
            writer.writerow({
                "user_id": uid, "gender": "female", "age_band": band, "profile": "0",
                "profile_name": "Very active, steady activity", "data_source": source, "data_source_id": "2",
                "daily_data_types": "1000 2000 2100 2101 3001", "first_day": "2025-01-01",
                "last_day": "2025-12-31", "days_with_data": "300", "daily_file": daily_file,
                "epoch_data_types": "2000 2001", "epoch_file": f"epoch/{uid}.csv",
            })
            start = "2025-01-01T22:07:00+01:00" if zoned else "2025-01-01T22:07:00"
            z.writestr(f"{root}/daily/{uid}.csv",
                       "day,data_type_id,data_type,value\n2025-01-02,1000,Steps,5120\n2025-01-02,2000,SleepDuration,431\n"
                       f"2025-01-02,2100,SleepStartTime,{start}\n")
            z.writestr(f"{root}/epoch/{uid}.csv",
                       "start,end,data_type_id,data_type,value\n"
                       "2025-01-01T22:07:00,2025-01-02T02:00:00,2000,SleepStateBinary,true\n")
        z.writestr(f"{root}/users.csv", out.getvalue())
        for name, body in (extra or {}).items():
            z.writestr(f"{root}/{name}", body)
    return path


class ArchiveAudit(unittest.TestCase):
    def test_the_same_type_id_means_different_things_in_each_table(self):
        daily, epoch = archive.interpret("daily", 2000), archive.interpret("epoch", 2000)
        self.assertEqual((daily["data_type"], daily["unit"]), ("SleepDuration", "minutes asleep"))
        self.assertEqual(epoch["data_type"], "SleepStateBinary")
        self.assertEqual(archive.typed_value("daily", 2000, "431"), 431)
        self.assertIs(archive.typed_value("epoch", 2000, "true"), True)
        self.assertEqual(archive.interpret("daily", 9999)["unit"], "unknown")

    def test_source_timestamps_stay_without_a_time_zone(self):
        stamp = archive.typed_value("daily", 2100, "2025-01-13T22:07:00")
        self.assertIsNone(stamp.tzinfo)
        for zoned in ("2025-01-13T22:07:00Z", "2025-01-13T22:07:00+01:00"):
            with self.assertRaises(ValueError):
                archive.naive_timestamp(zoned)

    def test_a_different_input_is_reported_as_a_version_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            users = [("U0001", "60-69", "Garmin", "daily/U0001.csv"), ("U0002", "70-79", "Fitbit", "daily/U0002.csv"),
                     ("U0003", "65-74", "Apple", "daily/U0003.csv")]
            path = build_zip(Path(folder), users)
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            summary = archive.audit(path)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before, "the archive is only read")
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["mini.zip"], "nothing is extracted")
        self.assertEqual(summary["status"], "audited")
        self.assertFalse(summary["version_match"])
        for check in ("users in users.csv", "age-band counts", "participants whose age band lies within 70-100"):
            self.assertIn(check, summary["version_mismatches"])
        self.assertEqual(summary["participants"]["by_age_band"], {"60-69": 1, "65-74": 1, "70-79": 1})
        self.assertEqual(summary["screening"]["age_band_wholly_within_70_100"], 1)
        # Even a band inside the range cannot be enrolled: no consent, no declaration.
        self.assertEqual((summary["screening"]["PASS"], summary["screening"]["CANCEL"]), (0, 3))
        self.assertEqual(summary["terms"]["deletion_instruction"], "Delete it after the hackathon.")
        self.assertTrue(all(m["absent"] for m in summary["fields"]["missing_for_the_pilot"]))
        self.assertEqual(len(summary["fields"]["missing_for_the_pilot"]), 9)
        self.assertEqual(summary["files_used"]["data_paths_resolved"], {"daily": 3, "epoch": 3})
        self.assertNotIn("5120", json.dumps({k: v for k, v in summary.items() if k != "zip"}),
                         "no participant value is copied into the summary")

    def test_unsafe_paths_and_zoned_values_are_flagged(self):
        with tempfile.TemporaryDirectory() as folder:
            users = [("U0001", "60-69", "Garmin", "../outside.csv"), ("U0002", "50-59", "Fitbit", "daily/U0002.csv")]
            summary = archive.audit(build_zip(Path(folder), users, zoned=True))
        self.assertTrue(any("U0001" in p for p in summary["files_used"]["path_problems"]))
        self.assertIn("one daily file per user", summary["version_mismatches"])
        self.assertIn("sampled values carrying a time zone", summary["version_mismatches"])

    def test_zip_discovery_and_the_unrun_summary(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(archive.find_zip(str(Path(folder) / "missing.zip")))
            path = build_zip(Path(folder), [("U0001", "60-69", "Garmin", "daily/U0001.csv")])
            self.assertEqual(archive.find_zip(str(path)), path)
        summary = archive.unrun("not found")
        self.assertEqual((summary["status"], summary["version_match"], summary["screening"]), ("unrun", None, None))

    def test_the_supplied_archive_matches_the_verified_facts(self):
        path = archive.find_zip()
        if path is None:
            self.skipTest("the Thryve ZIP is not on this machine: archive acceptance checks did not run")
        summary = archive.audit(path)
        self.assertTrue(summary["version_match"], summary["version_mismatches"])
        self.assertEqual(summary["participants"]["unique_ids"], 1000)
        self.assertEqual(summary["participants"]["by_age_band"],
                         {"20-29": 100, "30-39": 252, "40-49": 300, "50-59": 248, "60-69": 100})
        self.assertEqual(summary["files_used"]["data_paths_resolved"], {"daily": 1000, "epoch": 1000})
        self.assertEqual((summary["screening"]["PASS"], summary["screening"]["age_band_wholly_within_70_100"]), (0, 0))
        self.assertEqual(summary["coverage"]["first_day"][:4], "2025")


if __name__ == "__main__":
    unittest.main()
