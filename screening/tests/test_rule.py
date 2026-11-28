"""The screening rule, the declaration parser, medicine counts and contacts."""

import copy
import dataclasses
import json
import unittest
from pathlib import Path

from screening import contacts, demo, intake, medications
from screening.intake import EligibilityInput, Enrollment, evaluate, parse_declaration

ORACLE = json.loads((Path(__file__).parent / "oracle.json").read_text(encoding="utf-8"))["expected"]
DAY = "2026-11-28"


def rule(age=78, band=None, consent="current", status="independent", role="patient"):
    return evaluate(EligibilityInput(
        age=None if band else age, age_band=band, consent_status=consent,
        independence_status=status, entered_by_role=role,
    ))


def people():
    return {p["participant_id"]: p for p in demo.build_demo()["participants"]}


class AgeConsentDeclaration(unittest.TestCase):
    def test_age_boundaries(self):
        self.assertEqual(rule(age=69).decision, "CANCEL")
        self.assertEqual(rule(age=69).reason_code, "AGE_OUT_OF_RANGE")
        self.assertEqual(rule(age=70).decision, "PASS")
        self.assertEqual(rule(age=100).decision, "PASS")
        self.assertEqual(rule(age=101).decision, "CANCEL")

    def test_band_must_lie_wholly_within_range(self):
        self.assertEqual(rule(band=(70, 79)).decision, "PASS")
        self.assertEqual(rule(band=(91, 100)).decision, "PASS")
        for straddling in ((65, 74), (95, 104), (60, 69), (None, None)):
            decision = rule(band=straddling)
            self.assertEqual(decision.decision, "CANCEL", straddling)
            self.assertEqual(decision.reason_code, "AGE_BAND_NOT_WITHIN_RANGE")
        self.assertEqual(intake.parse_age_band("60-69"), (60, 69))
        self.assertIsNone(intake.parse_age_band("70+"))

    def test_unknown_or_unresolved_age_cancels(self):
        self.assertEqual(rule(age=None).reason_code, "AGE_UNKNOWN")
        self.assertEqual(rule(age=True).reason_code, "AGE_UNKNOWN")
        record = people()["DEMO-001"]
        record["identity"]["age"] = 72          # disagrees with the birth date
        decision = intake.evaluate_record(record)
        self.assertEqual((decision.decision, decision.reason_code), ("CANCEL", "AGE_UNKNOWN"))
        record = people()["DEMO-001"]
        del record["identity"]["age"], record["identity"]["birth_date"]
        self.assertEqual(intake.evaluate_record(record).reason_code, "AGE_UNKNOWN")

    def test_consent_must_be_current(self):
        for status in ("withdrawn", "expired", None, ""):
            decision = rule(consent=status)
            self.assertEqual((decision.decision, decision.reason_code), ("CANCEL", "CONSENT_NOT_CURRENT"))
        record = people()["DEMO-001"]
        del record["consent"]["participation"]
        self.assertEqual(intake.evaluate_record(record).reason_code, "CONSENT_NOT_CURRENT")

    def test_patient_and_caregiver_declarations_are_equivalent(self):
        for status, expected in (("independent", "PASS"), ("not_independent", "CANCEL"), (None, "CANCEL")):
            by_patient, by_caregiver = rule(status=status, role="patient"), rule(status=status, role="caregiver")
            self.assertEqual(by_patient.decision, expected)
            self.assertEqual(by_patient.decision, by_caregiver.decision)
            self.assertEqual(by_patient.reason_code, by_caregiver.reason_code)

    def test_only_the_creator_can_declare(self):
        for role in ("clinician", "model", "relative", None):
            self.assertEqual(rule(role=role).reason_code, "DECLARATION_NOT_BY_CREATOR")

    def test_every_failed_criterion_is_reported(self):
        decision = rule(age=50, consent=None, status=None)
        self.assertEqual(decision.failed, ("AGE_OUT_OF_RANGE", "CONSENT_NOT_CURRENT", "DECLARATION_MISSING"))
        self.assertEqual(decision.reason_code, "AGE_OUT_OF_RANGE")
        self.assertTrue(decision.policy_version.startswith("pilot-policy/"))

    def test_the_rule_reads_exactly_three_things(self):
        fields = {f.name for f in dataclasses.fields(EligibilityInput)}
        self.assertEqual(
            fields, {"age", "age_band", "consent_status", "independence_status", "entered_by_role"}
        )

    def test_decision_carries_source_references(self):
        decision = intake.evaluate_record(people()["DEMO-003"])
        self.assertIn("intake-form:DEMO-003:v1#independence", decision.evidence_refs)
        self.assertIn("record:DEMO-003#consent.participation", decision.evidence_refs)
        self.assertTrue(any(ref.startswith("policy:") for ref in decision.evidence_refs))


class SameRuleForEveryCondition(unittest.TestCase):
    def test_active_cancer_follows_the_declaration(self):
        record = people()["DEMO-004"]                     # active colorectal cancer on treatment
        self.assertEqual(intake.evaluate_record(record).decision, "PASS")
        record["intake_case"]["independence_status"] = "not_independent"
        self.assertEqual(intake.evaluate_record(record).decision, "CANCEL")
        record["intake_case"]["independence_status"] = None
        self.assertEqual(intake.evaluate_record(record).decision, "CANCEL")

    def test_independent_diabetes_passes(self):
        self.assertEqual(intake.evaluate_record(people()["DEMO-001"]).decision, "PASS")

    def test_typed_cancer_examples(self):
        for text, expected in (
            ("cancer independent", "PASS"), ("independent cancer", "PASS"),
            ("cancer not independent", "CANCEL"), ("cancer", "CANCEL"),
            ("diabetes independent", "PASS"),
        ):
            self.assertEqual(rule(status=parse_declaration(text).status).decision, expected, text)

    def test_a_different_diagnosis_cannot_change_the_result(self):
        for pid, record in people().items():
            before = intake.evaluate_record(record)
            for swap in ("Alzheimer's disease", "active metastatic cancer", "type 1 diabetes", None):
                changed = copy.deepcopy(record)
                changed["conditions"] = {"status": "recorded" if swap else "none_reported", "items": (
                    [{"name": swap, "clinical_status": "active", "detail": "", "source": "x"}] if swap else []
                )}
                changed["intake_case"]["condition_summary"] = swap or "nothing"
                changed["intake_case"]["case_title"] = swap or "nothing"
                changed["medications"] = {"home_list_status": "unknown", "home": []}
                changed["intake_notes"] = [{"doc_id": "n", "date": DAY, "text": "She is independent. He is not."}]
                changed["wearable"] = None
                after = intake.evaluate_record(changed)
                self.assertEqual((before.decision, before.reason_code), (after.decision, after.reason_code), pid)


class TypedShorthand(unittest.TestCase):
    def status(self, text, **kw):
        return parse_declaration(text, **kw).status

    def test_affirmative_tag_at_either_end(self):
        for text in ("cancer independent", "independent cancer", "Independent", "cancer, independent",
                     "cancer - independent", "cancer (independent)", "cancer independent."):
            self.assertEqual(self.status(text), "independent", text)

    def test_case_and_surrounding_space_are_normalised(self):
        for text in ("  CANCER   Independent ", "\tindependent\tcancer\n", "INDEPENDENT", "Cancer  INDEPENDENT  "):
            self.assertEqual(self.status(text), "independent", repr(text))

    def test_negation_takes_precedence(self):
        for text in ("cancer not independent", "non-independent", "non independent", "nonindependent",
                     "not_independent", "Not independent", "cancer no longer independent",
                     "cancer isn't independent", "not really independent", "dependent"):
            self.assertEqual(self.status(text), "not_independent", text)

    def test_contradictory_tags_carry_no_tag(self):
        for text in ("independent cancer, not independent", "independent / not independent",
                     "independent dependent", "cancer independent non-independent"):
            parsed = parse_declaration(text)
            self.assertIsNone(parsed.status, text)
            self.assertEqual(parsed.outcome, "contradictory")

    def test_uncertain_answers_carry_no_tag(self):
        for text in ("independent?", "maybe independent", "probably independent", "cancer independent maybe",
                     "mostly independent", "independent with help", "not sure if independent", "unsure",
                     "cancer independent i think", "don't know"):
            self.assertIsNone(self.status(text), text)

    def test_blank_carries_no_tag(self):
        for text in ("", "   ", None, "cancer"):
            self.assertIsNone(self.status(text), repr(text))

    def test_a_mention_is_not_a_tag(self):
        for text in ("her son says she is independent", "she is still very independent",
                     "independent living, cancer", "lives in an independent flat, cancer",
                     "independently mobile, cancer", "cancer-independent", "independence good"):
            self.assertIsNone(self.status(text), text)

    def test_only_the_declaration_field_can_carry_the_tag(self):
        for source in ("diagnosis", "clinical_note", "relative_description", "conversation", "model_output"):
            parsed = parse_declaration("cancer independent", source=source)
            self.assertIsNone(parsed.status, source)
            self.assertEqual(parsed.outcome, "source_cannot_set_declaration")

    def test_a_compound_diagnosis_is_not_a_negation(self):
        self.assertEqual(self.status("insulin-dependent diabetes independent"), "independent")

    def test_the_form_has_no_preselected_answer(self):
        self.assertIsNone(intake.PRESELECTED)
        self.assertEqual(intake.CHOICES, ("Independent", "Not independent"))
        self.assertIn("usual accessibility aids", intake.QUESTION)
        blank = intake.declaration_fields(None, "patient", "2026-11-18T10:00:00+01:00", "ref")
        self.assertIsNone(blank["independence_status"])
        chosen = intake.declaration_fields("Independent", "caregiver", "2026-11-18T10:00:00+01:00", "ref")
        self.assertEqual((chosen["independence_status"], chosen["entered_by_role"]), ("independent", "caregiver"))

    def test_the_tag_is_appended_to_the_case_label(self):
        self.assertEqual(intake.case_label("cancer", "independent"), "cancer independent")
        self.assertEqual(intake.case_label("cancer", "not_independent"), "cancer not independent")
        self.assertEqual(intake.case_label("cancer", None), "cancer")


class EditsAreReEvaluated(unittest.TestCase):
    def setUp(self):
        self.enrollment = Enrollment()
        for record in people().values():
            self.enrollment.submit(record, at="2026-11-18T10:00:00+01:00")

    def test_answering_the_blank_question_enrols(self):
        self.assertFalse(self.enrollment.is_enrolled("DEMO-007"))
        decision = self.enrollment.edit_declaration("DEMO-007", "Independent", "patient", "2026-11-29T09:00:00+01:00")
        self.assertEqual(decision.decision, "PASS")
        self.assertEqual(self.enrollment.records["DEMO-007"]["intake_case"]["case_label"], "memory concerns independent")

    def test_cancelling_invalidates_pending_actions(self):
        calls = []
        self.enrollment.on_cancel(lambda pid, reason: calls.append((pid, reason)))
        self.assertTrue(self.enrollment.schedule("DEMO-001", {"type": "checkin"}))
        self.assertTrue(self.enrollment.schedule("DEMO-001", {"type": "evening_message"}))
        decision = self.enrollment.edit_declaration("DEMO-001", "cancer not independent", "patient", "2026-11-28T12:00:00+01:00")
        self.assertEqual(decision.decision, "CANCEL")
        self.assertEqual(self.enrollment.pending_for("DEMO-001"), [])
        self.assertEqual(len(self.enrollment.pending_for("DEMO-001", "invalidated")), 2)
        self.assertEqual(calls, [("DEMO-001", "DECLARED_NOT_INDEPENDENT")])

    def test_cancelled_person_gets_nothing_scheduled_but_keeps_the_intake(self):
        self.assertFalse(self.enrollment.schedule("DEMO-003", {"type": "checkin"}))
        self.assertIn("DEMO-003", self.enrollment.records)
        self.assertEqual(self.enrollment.decisions["DEMO-003"].decision, "CANCEL")

    def test_withdrawing_consent_cancels_and_restoring_it_re_enrols(self):
        self.assertEqual(self.enrollment.set_consent("DEMO-002", "withdrawn", "t1").reason_code, "CONSENT_NOT_CURRENT")
        self.assertEqual(self.enrollment.set_consent("DEMO-002", "current", "t2").decision, "PASS")
        trail = [h for h in self.enrollment.history if h["participant_id"] == "DEMO-002"]
        self.assertEqual([h["decision"] for h in trail], ["PASS", "CANCEL", "PASS"])

    def test_uncertain_or_contradictory_edit_cancels(self):
        for typed in ("independent?", "independent, not independent", ""):
            decision = self.enrollment.edit_declaration("DEMO-005", typed, "patient", "t")
            self.assertEqual((decision.decision, decision.reason_code), ("CANCEL", "DECLARATION_MISSING"), typed)


class TheTenDemoPeople(unittest.TestCase):
    def test_outcomes_match_the_oracle(self):
        for pid, record in people().items():
            want = ORACLE[pid]
            decision = intake.evaluate_record(record)
            self.assertEqual(decision.decision, want["decision"], pid)
            self.assertEqual(record["identity"]["age"], want["age"], pid)
            self.assertEqual(record["intake_case"]["entered_by_role"], want["entered_by"], pid)
            self.assertEqual(record["intake_case"]["independence_status"], want["declaration"], pid)

    def test_seven_pass_three_cancel(self):
        decisions = [intake.evaluate_record(r).decision for r in people().values()]
        self.assertEqual((decisions.count("PASS"), decisions.count("CANCEL")), (7, 3))

    def test_file_is_schema_3_and_labelled_synthetic(self):
        built = demo.build_demo()
        self.assertEqual(demo.demo_problems(built), [])
        self.assertEqual(built["schema_version"], "3.0")
        self.assertTrue(all(p["synthetic"] and p["wearable"]["synthetic"] for p in built["participants"]))
        self.assertEqual(built["participants"][0]["wearable"]["daily"]["columns"],
                         ["day", "data_type_id", "data_type", "value"])
        self.assertEqual(json.dumps(built), json.dumps(demo.build_demo()), "generation is deterministic")

    def test_the_oracle_is_not_in_the_demo_file(self):
        text = json.dumps(demo.build_demo())
        for word in ('"decision"', '"expected"', "oracle", '"PASS"', '"CANCEL"'):
            self.assertNotIn(word, text)

    def test_required_patient_record_fields(self):
        for record in people().values():
            identity = record["identity"]
            for key in ("full_name", "preferred_name", "birth_date", "age", "reference_date", "patient_phone",
                        "city", "country", "time_zone", "language", "living_situation",
                        "accessible_checkin_method"):
                self.assertTrue(identity.get(key), key)
            for key in ("condition_summary", "entered_by_role", "submitted_at", "evidence_ref"):
                self.assertTrue(record["intake_case"].get(key), key)
            for key in ("conditions", "allergies", "support_needs", "consent"):
                self.assertIn(key, record)


class Medicines(unittest.TestCase):
    def summary(self, pid):
        return medications.daily_summary(people()[pid]["medications"], DAY)

    def test_acceptance_example_demo_001(self):
        s = self.summary("DEMO-001")
        self.assertEqual(s["active_home_medicines"], 2)
        self.assertEqual(s["scheduled_administrations"], 3)
        self.assertEqual(s["distinct_intake_times"], 3)
        self.assertEqual(s["quantities_by_unit"], {"tablet": 3})
        self.assertEqual([(d["generic_name"], d["time"]) for d in s["planned_doses"]],
                         [("metformin", "08:00"), ("metformin", "18:00"), ("atorvastatin", "20:00")])
        timeline = medications.dose_timeline(people()["DEMO-001"]["medications"], DAY, "19:00")
        self.assertEqual([t["schedule_state"] for t in timeline], ["time_passed", "time_passed", "upcoming"])

    def test_two_medicines_at_one_time_are_two_administrations_one_slot(self):
        s = self.summary("DEMO-002")
        self.assertEqual((s["scheduled_administrations"], s["distinct_intake_times"]), (2, 1))

    def test_two_tablets_of_one_medicine_are_one_administration(self):
        s = self.summary("DEMO-010")
        self.assertEqual((s["active_home_medicines"], s["scheduled_administrations"]), (1, 3))
        self.assertEqual(s["quantities_by_unit"], {"tablet": 6})

    def test_as_needed_items_stay_out_of_scheduled_totals(self):
        s = self.summary("DEMO-004")
        self.assertEqual((s["active_home_medicines"], s["scheduled_medicines"], s["as_needed_medicines"]), (2, 1, 1))
        self.assertEqual(s["scheduled_administrations"], 1)
        self.assertEqual(s["quantities_by_unit"], {"tablet": 1})
        self.assertEqual(s["as_needed"][0]["generic_name"], "ondansetron")

    def test_clinic_therapy_is_recorded_separately(self):
        s = self.summary("DEMO-004")
        self.assertEqual([t["name"] for t in s["clinic_administered"]], ["intravenous chemotherapy"])
        self.assertNotIn("intravenous chemotherapy", [d["generic_name"] for d in s["planned_doses"]])

    def test_quantities_are_grouped_by_unit(self):
        self.assertEqual(self.summary("DEMO-005")["quantities_by_unit"], {"capsule": 1, "tablet": 1})

    def test_conflicting_orders_are_flagged_and_not_scheduled(self):
        s = self.summary("DEMO-008")
        self.assertEqual(s["medicines_needing_verification"], 1)
        self.assertEqual(s["needs_verification"][0]["generic_name"], "insulin glargine")
        self.assertIn("orders disagree", s["needs_verification"][0]["issues"][0])
        self.assertNotIn("insulin glargine", [d["generic_name"] for d in s["planned_doses"]])
        self.assertEqual(s["quantities_by_unit"], {"tablet": 2})

    def test_missing_order_is_flagged(self):
        meds = people()["DEMO-001"]["medications"]
        meds["home"][0]["source"] = {"type": "note", "ref": "note:1"}
        meds["home"][1]["local_times"] = []
        s = medications.daily_summary(meds, DAY)
        self.assertEqual(s["medicines_needing_verification"], 2)
        self.assertEqual(s["scheduled_administrations"], 0)
        self.assertFalse(s["reminders_enabled"])

    def test_empty_list_is_zero_and_unknown_list_is_unknown(self):
        empty, unknown = self.summary("DEMO-009"), self.summary("DEMO-007")
        self.assertEqual((empty["home_list_status"], empty["active_home_medicines"], empty["scheduled_administrations"]),
                         ("explicitly_empty", 0, 0))
        self.assertEqual(unknown["home_list_status"], "unknown")
        self.assertIsNone(unknown["active_home_medicines"])
        self.assertIsNone(unknown["scheduled_administrations"])

    def test_only_medicines_active_on_the_day_count(self):
        meds = people()["DEMO-001"]["medications"]
        meds["home"][0]["active_to"] = "2026-11-27"
        meds["home"][1]["active_from"] = "2026-11-29"
        self.assertEqual(medications.daily_summary(meds, DAY)["active_home_medicines"], 0)
        self.assertEqual(medications.daily_summary(meds, "2026-11-27")["active_home_medicines"], 1)

    def test_planned_is_not_taken(self):
        meds = people()["DEMO-001"]["medications"]
        timeline = medications.dose_timeline(meds, DAY, "23:59")
        self.assertTrue(all(t["adherence"] == "unknown" and t["patient_report"] is None for t in timeline))
        dose = timeline[0]["dose_id"]
        reports = [
            {"dose_id": dose, "status": "taken", "reported_by": "patient", "event_ref": "evt-1"},
            {"dose_id": timeline[1]["dose_id"], "status": "taken", "reported_by": "caregiver"},
            {"dose_id": timeline[2]["dose_id"], "status": "missed", "reported_by": "patient"},
        ]
        after = medications.dose_timeline(meds, DAY, "23:59", reports)
        self.assertEqual([t["adherence"] for t in after], ["reported_taken", "unknown", "unknown"])
        self.assertEqual(medications.daily_summary(meds, DAY)["adherence"], "unknown")


class Contacts(unittest.TestCase):
    def test_one_family_member_and_one_caregiver_each(self):
        for pid, record in people().items():
            self.assertEqual(sorted(c["role"] for c in record["contacts"]), ["caregiver", "family_member"], pid)
            self.assertEqual(contacts.contact_issues(record, require_fiction_range=True), [], pid)
            for contact in record["contacts"]:
                self.assertTrue(contact["full_name"] and contact["relationship"])

    def test_fictional_numbers_and_the_one_shared_caregiver(self):
        records = people()
        patients = [r["identity"]["patient_phone"] for r in records.values()]
        theirs = [c["phone_e164"] for r in records.values() for c in r["contacts"]]
        self.assertEqual(len(set(patients)), 10)
        self.assertFalse(set(patients) & set(theirs))
        for number in patients + theirs:
            self.assertRegex(number, r"^\+3363998\d{4}$")
        # One caregiver follows two patients with one number; nobody else repeats.
        self.assertEqual(len(theirs), 20)
        self.assertEqual(len(set(theirs)), 19)
        repeated = {n for n in theirs if theirs.count(n) > 1}
        shared = [(pid, c["full_name"], c["role"]) for pid, r in records.items()
                  for c in r["contacts"] if c["phone_e164"] in repeated]
        self.assertEqual(shared, [("DEMO-001", "Nadia Benali", "caregiver"),
                                  ("DEMO-010", "Nadia Benali", "caregiver")])

    def test_two_private_chat_bindings_make_a_pass_ready(self):
        for pid, record in people().items():
            passed = ORACLE[pid]["decision"] == "PASS"
            state = contacts.readiness(record, passed)
            if passed:
                self.assertEqual((state["state"], state["verified_private_chat_bindings"]), ("ready", 2), pid)
                self.assertTrue(state["evening_schedule_active"])
            else:
                self.assertEqual(state["state"], "not_applicable_cancelled")
                self.assertFalse(state["evening_schedule_active"])
            for contact in record["contacts"]:
                self.assertTrue(contact["chat_binding"]["chat_ref"].startswith("demo-chat://"))
                self.assertEqual(contact["chat_binding"]["chat_type"], "private")

    def test_incomplete_onboarding_blocks_the_schedule(self):
        for breakage in ("bot", "binding", "group", "opt_in", "no_telegram"):
            record = people()["DEMO-001"]
            contact = record["contacts"][1]
            if breakage == "bot":
                contact["bot_started_at"] = None
            elif breakage == "binding":
                contact["chat_binding"]["verified"] = False
            elif breakage == "group":
                contact["chat_binding"]["chat_type"] = "group"
            elif breakage == "opt_in":
                contact["recipient_opt_in"]["opted_in"] = False
            else:
                contact["uses_telegram"] = False
            state = contacts.readiness(record, True)
            self.assertEqual(state["state"], "blocked", breakage)
            self.assertFalse(state["evening_schedule_active"])
            self.assertFalse(contacts.can_dispatch(contact, contacts.SCOPE_EVENING))

    def test_missing_notification_permission_blocks_the_schedule(self):
        record = people()["DEMO-001"]
        record["consent"]["notification_permission"]["granted"] = False
        self.assertEqual(contacts.readiness(record, True)["state"], "blocked")

    def test_revoked_permission_stops_that_contact_only(self):
        record = people()["DEMO-001"]
        family, caregiver = record["contacts"]
        family["patient_sharing_authorization"]["authorized"] = False
        self.assertFalse(contacts.can_dispatch(family, contacts.SCOPE_EVENING))
        self.assertTrue(contacts.can_dispatch(caregiver, contacts.SCOPE_EVENING))
        state = contacts.readiness(record, True)
        self.assertEqual((state["state"], state["recipients_authorized_now"]), ("ready", 1))
        caregiver["patient_sharing_authorization"]["scope"] = ["evening_status"]
        self.assertFalse(contacts.can_dispatch(caregiver, contacts.SCOPE_URGENT))

    def test_wrong_contact_shapes_are_reported(self):
        record = people()["DEMO-001"]
        record["contacts"][1]["role"] = "family_member"
        self.assertTrue(any("caregiver" in issue for issue in contacts.contact_issues(record)))
        record = people()["DEMO-001"]
        record["contacts"][1]["phone_e164"] = record["contacts"][0]["phone_e164"]
        self.assertIn("telephone numbers are not distinct", contacts.contact_issues(record))

    def test_single_use_invitation_in_a_private_chat(self):
        tokens = iter(["tok-family", "tok-care", "tok-group", "tok-spare"])
        onboarding = contacts.Onboarding(token_factory=lambda pid, role: next(tokens))
        family = onboarding.create_invitation("DEMO-001", "family_member")
        care = onboarding.create_invitation("DEMO-001", "caregiver")
        bound = onboarding.handle_start(family, {"id": "chat-A", "type": "private"}, "2026-11-20T18:11:30+01:00")
        self.assertEqual(bound["role"], "family_member")
        self.assertTrue(bound["chat_binding"]["verified"])
        self.assertEqual(bound["chat_binding"]["chat_ref"], "chat-A")
        self.assertTrue(bound["recipient_opt_in"]["opted_in"])
        for token, chat, code in (
            (family, {"id": "chat-B", "type": "private"}, "invitation_already_used"),
            ("never-issued", {"id": "chat-B", "type": "private"}, "unknown_invitation"),
            (care, {"id": "chat-A", "type": "private"}, "chat_already_bound_to_other_role"),
            (onboarding.create_invitation("DEMO-002", "caregiver"), {"id": "g", "type": "group"}, "chat_not_private"),
        ):
            with self.assertRaises(contacts.OnboardingError) as caught:
                onboarding.handle_start(token, chat, "t")
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(onboarding.handle_start(care, {"id": "chat-C", "type": "private"}, "t")["role"], "caregiver")

    def test_masking(self):
        self.assertEqual(contacts.format_phone("+33639980101"), "+33 6 39 98 01 01")
        self.assertEqual(contacts.mask_phone("+33639980101"), "+33 6 39 98 ** **")
        line = contacts.telegram_setup_text(people()["DEMO-001"]["contacts"][0])
        self.assertNotIn("demo-chat", line)
        self.assertNotIn("invite", line)


if __name__ == "__main__":
    unittest.main()
