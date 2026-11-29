"""Patient-only voice input and the evening routine, on a fake clock."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from screening import contract, evening, voice
from screening.contract import DAY, World
from screening.evening import DryRunCheckin, DryRunTelegram, EveningEngine, local_to_utc
from screening.schema import PATIENT_SPEECH_EVENT, validate

PID = "DEMO-001"
TODAY = DAY.isoformat()


def route(text, **kw):
    return voice.decide(voice.interpret(text), text=text, **kw)


class ContractExamples(unittest.TestCase):
    def test_every_example_behaves_as_the_contract_says(self):
        result = contract.run_examples()
        failed = [e["id"] for e in result["examples"] if not e["ok"]]
        self.assertEqual(failed, [])
        self.assertEqual(len(result["examples"]), 23)
        self.assertEqual(result["examples"][-1]["id"], "E14")

    def test_committed_contract_files_match_the_code(self):
        for name, text in contract.contract_files().items():
            on_disk = (contract.CONTRACT_DIR / name).read_text(encoding="utf-8")
            self.assertEqual(on_disk, text, f"{name} is stale: run python3 -m screening dryrun --write")


class PatientOnlySymptoms(unittest.TestCase):
    def one(self, text):
        interpretation = voice.interpret(text)
        self.assertEqual(len(interpretation["symptoms"]), 1, text)
        return interpretation["symptoms"][0]

    def test_current_first_person(self):
        for text in ("I have a high fever.", "I've got a fever", "I feel feverish", "I am running a temperature",
                     "I've had a fever since yesterday", "I still have a fever", "I can't shake this fever"):
            s = self.one(text)
            self.assertEqual((s["subject"], s["assertion"], s["temporality"]), ("patient", "affirmed", "current"), text)
            self.assertEqual(route(text)["route"], "assessment_offer", text)

    def test_past_first_person(self):
        for text in ("I had a fever yesterday.", "Yesterday I had a fever", "I was feverish last night",
                     "I got a fever last week", "My fever is gone"):
            s = self.one(text)
            self.assertEqual((s["subject"], s["temporality"]), ("patient", "past"), text)
            outcome = route(text)
            self.assertEqual(outcome["route"], "record_only", text)
            self.assertFalse([a for a in outcome["actions"] if a["type"] != "record.symptom_self_report"])

    def test_negated_first_person_raises_no_alert(self):
        for text in ("I don't have a fever.", "No fever.", "I have no fever", "I haven't got a fever",
                     "I do not have a fever today"):
            s = self.one(text)
            self.assertEqual((s["subject"], s["assertion"]), ("patient", "negated"), text)
            outcome = route(text)
            self.assertEqual(outcome["route"], "record_only", text)
            self.assertEqual([a["type"] for a in outcome["actions"]], ["record.symptom_self_report"])

    def test_past_symptom_keeps_the_patients_words_about_now(self):
        outcome = route("I had a fever yesterday. I feel better today.")
        self.assertEqual(outcome["record"]["current_state_description"], "I feel better today.")
        self.assertEqual(outcome["record"]["symptoms"][0]["onset"], "yesterday")

    def test_temperature_is_unknown_unless_the_patient_states_it(self):
        self.assertEqual(route("I have a high fever.")["record"]["temperature"], {"status": "unknown"})
        stated = route("I have a fever of 39.5")["record"]["temperature"]
        self.assertEqual(stated, {"status": "patient_reported", "value": 39.5, "unit": None})
        with_unit = route("I have a fever, 38.9 degrees celsius")["record"]["temperature"]
        self.assertEqual((with_unit["value"], with_unit["unit"]), (38.9, "C"))
        self.assertEqual(route("I have had a fever for 3 days")["record"]["temperature"], {"status": "unknown"})

    def test_someone_elses_symptom_is_not_the_patients(self):
        for text in ("My husband has a fever.", "She has a fever", "My daughter can barely breathe"):
            outcome = route(text)
            self.assertEqual(outcome["route"], "continue", text)
            self.assertIsNone(outcome["record"])
            self.assertEqual(outcome["actions"], [])
            self.assertTrue(outcome["not_about_patient"])

    def test_emergency_copy_is_fixed_immediate_and_claims_nothing(self):
        outcome = route("I have a fever and I can barely breathe.")
        self.assertEqual(outcome["route"], "emergency")
        self.assertTrue(outcome["say"]["fixed"])
        text = outcome["say"]["text"]
        self.assertEqual(text, voice.emergency_instruction("FR"))
        self.assertIn("15 or 112", text)
        for claim in ("dispatched", "on the way", "on its way", "has been called", "is coming", "ambulance"):
            self.assertNotIn(claim, text.lower())
        self.assertEqual((outcome["waits_on"], outcome["uses_retrieval"]), ([], False))
        notify = outcome["actions"][0]
        self.assertEqual((notify["kind"], notify["blocking"]), ("urgent_notice", False))
        self.assertFalse(outcome["model_may_reply"])

    def test_other_red_flags_and_their_denials(self):
        for text in ("I can't breathe", "I am very short of breath", "I have chest pain", "My chest feels tight"):
            self.assertEqual(route(text)["route"], "emergency", text)
        for text in ("I have no trouble breathing", "I'm not short of breath", "I don't have chest pain",
                     "My breathing is fine"):
            self.assertNotEqual(route(text)["route"], "emergency", text)
        self.assertEqual(route("I was short of breath last night but I feel fine now")["route"], "assessment_offer")

    def test_callback_goes_to_the_named_contact(self):
        self.assertEqual(route("I want my family member to call me.")["actions"][0]["to_roles"], ["family_member"])
        self.assertEqual(route("Please ask my nurse to call me")["actions"][0]["to_roles"], ["caregiver"])
        self.assertEqual(route("Could someone call me?")["route"], "clarify_recipient")
        self.assertEqual(route("Could someone call me?")["actions"], [])
        self.assertEqual(route("My daughter didn't call me")["route"], "continue")

    def test_a_fever_tells_family_and_caregiver_at_once_but_is_not_an_emergency(self):
        outcome = route("I have a high fever.")
        self.assertEqual(outcome["route"], "assessment_offer")
        notices = [a for a in outcome["actions"] if a["type"] == "telegram.notify"]
        self.assertEqual([(a["kind"], a["to_roles"], a["delivery"]) for a in notices],
                         [("health_notice", ["family_member", "caregiver"], "immediate")])
        self.assertNotIn("15", outcome["say"]["text"])
        w = World()
        _, sent = w.hear(w.speech(PID, "I have a high fever."))
        self.assertEqual([m["role"] for m in sent], ["family_member", "caregiver"])
        for message in sent:
            self.assertNotIn("fever", message["text"].lower())
        for quiet in ("I don't have a fever.", "I had a fever yesterday. I feel better today."):
            self.assertFalse([a for a in route(quiet)["actions"] if a["type"] == "telegram.notify"], quiet)

    def test_emergency_guidance_is_on_every_outcome(self):
        for text in ("lovely weather", "I have a high fever.", "I don't have a fever.", ""):
            self.assertEqual(route(text)["emergency_guidance"],
                             {"always_available": True, "text": "In an emergency, call 15 or 112."})
        self.assertEqual(voice.emergency_numbers("DE"), ("112",))

    def test_unclear_speech_repeats_then_hands_off(self):
        self.assertEqual(route("mm uh", quality=0.3)["route"], "repeat_request")
        self.assertEqual(route("mm uh", quality=0.3, unclear_count=2)["route"], "human_handoff")
        self.assertEqual(route("", quality=None)["route"], "repeat_request")
        # A red flag is never downgraded to "please repeat".
        self.assertEqual(route("I can barely breathe", quality=0.3)["route"], "emergency")


class EventStream(unittest.TestCase):
    def setUp(self):
        self.w = World()

    def test_a_valid_event_matches_the_schema(self):
        event = self.w.speech(PID, "I have a high fever.")
        self.assertEqual(validate(event, PATIENT_SPEECH_EVENT), [])
        for key in ("schema_version", "event_id", "participant_ref", "session_id", "timestamp", "is_final", "text"):
            self.assertIn(key, event)
        outcome, _ = self.w.hear(event)
        self.assertTrue(outcome["accepted"])

    def test_model_speech_never_enters_the_stream(self):
        for override in ({"speaker": "assistant"}, {"speaker": "moshi"}, {"source": "moshi_text_stream"},
                         {"source": "tts"}, {"speaker": "caregiver"}):
            event = self.w.speech(PID, "I have a fever and I can barely breathe.", **override)
            outcome, sent = self.w.hear(event)
            self.assertFalse(outcome["accepted"], override)
            self.assertEqual(sent, [])
        self.assertEqual(self.w.telegram.outbox, [])

    def test_event_must_be_bound_to_the_authenticated_patient_session(self):
        other = f"sess-{self.w.refs['DEMO-002']}"
        outcome, _ = self.w.hear(self.w.speech(PID, "I have a high fever.", session_id=other))
        self.assertEqual(outcome["reject_code"], "session_not_bound_to_patient")
        self.w.sessions.open("sess-carer", self.w.refs[PID], role="caregiver")
        outcome, _ = self.w.hear(self.w.speech(PID, "I have a high fever.", session_id="sess-carer"))
        self.assertEqual(outcome["reject_code"], "session_not_bound_to_patient")
        self.w.sessions.open("sess-anon", self.w.refs[PID], authenticated=False)
        outcome, _ = self.w.hear(self.w.speech(PID, "I have a high fever.", session_id="sess-anon"))
        self.assertEqual(outcome["reject_code"], "session_not_bound_to_patient")

    def test_cancelled_people_and_bad_events_are_refused(self):
        outcome, _ = self.w.hear(self.w.speech("DEMO-003", "I have a high fever."))
        self.assertEqual(outcome["reject_code"], "participant_not_enrolled")
        broken = self.w.speech(PID, "hello")
        del broken["timestamp"]
        self.assertEqual(self.w.hear(broken)[0]["reject_code"], "schema_invalid")
        extra = self.w.speech(PID, "hello", phone="+33639980101")
        self.assertEqual(self.w.hear(extra)[0]["reject_code"], "schema_invalid")

    def test_outcome_does_not_echo_the_transcript(self):
        text = "I have a high fever and my neighbour's cat is called Biscuit."
        outcome, _ = self.w.hear(self.w.speech(PID, text))
        self.assertNotIn("Biscuit", json.dumps(outcome))


class EveningRoutine(unittest.TestCase):
    def test_complete_day_is_seven_check_ins_and_fourteen_messages(self):
        done = contract.complete_day()
        w = done["world"]
        self.assertEqual(sum(1 for i in done["planned"] if i["type"] == "checkin"), 7)
        self.assertEqual(sum(1 for i in done["planned"] if i["type"] == "evening_message"), 14)
        self.assertEqual((len(w.checkins.sent), len(w.telegram.outbox)), (7, 14))
        self.assertTrue(all(m["dry_run"] for m in w.telegram.outbox))
        self.assertFalse(DryRunTelegram.real_dispatch)

    def test_nothing_is_sent_before_18_30_or_twice_after(self):
        w = World()
        self.assertEqual(w.engine.tick(w.at("18:29")), [])
        self.assertEqual(len(w.checkins.sent), 0)
        for minute in ("18:30", "18:30", "18:45", "18:59"):
            w.engine.tick(w.at(minute))
        self.assertEqual(len(w.checkins.sent), 7)
        self.assertEqual(w.telegram.outbox, [])
        for minute in ("19:00", "19:00", "19:30", "23:00"):
            w.engine.tick(w.at(minute))
        self.assertEqual(len(w.telegram.outbox), 14)
        self.assertEqual(len({m["dedupe_key"] for m in w.telegram.outbox}), 14)

    def test_on_time_absent_and_failed(self):
        w = World(checkins=DryRunCheckin(fail_times={"DEMO-004": 99}))
        w.engine.tick(w.at("18:30"))
        w.engine.on_reply(w.reply("DEMO-001", "ok", "18:50", channel="voice"), w.at("18:50"))
        w.engine.tick(w.at("19:00"))
        kinds = {
            pid: {i["kind"] for i in w.engine.store["evening"].values() if i["participant_id"] == pid}
            for pid in ("DEMO-001", "DEMO-002", "DEMO-004")
        }
        self.assertEqual(kinds, {"DEMO-001": {"replied"}, "DEMO-002": {"no_reply"}, "DEMO-004": {"technical"}})
        text = w.sent("DEMO-004", "evening")[0]["text"]
        self.assertIn("could not send", text)
        self.assertNotIn("reply", w.sent("DEMO-004", "evening")[0]["text"].split("could not send")[0])

    def test_late_reply_edits_instead_of_sending_again(self):
        w = World()
        w.engine.tick(w.at("18:30"))
        w.engine.tick(w.at("19:00"))
        result = w.engine.on_reply(w.reply("DEMO-002", "ok", "19:40"), w.at("19:40"))
        self.assertTrue(result["late"])
        self.assertEqual(len(w.sent("DEMO-002", "evening")), 2)
        self.assertEqual(len(w.sent("DEMO-002", "evening", "editMessageText")), 2)
        self.assertEqual(w.engine.store["checkins"][f"DEMO-002|{TODAY}"]["incident"]["status"], "resolved_by_late_reply")

    def test_late_reply_when_the_message_cannot_be_edited(self):
        w = World(telegram=DryRunTelegram(fail_edit=True))
        w.engine.tick(w.at("18:30"))
        w.engine.tick(w.at("19:00"))
        before = len(w.telegram.outbox)
        result = w.engine.on_reply(w.reply("DEMO-002", "ok", "19:40"), w.at("19:40"))
        self.assertEqual([e["edited"] for e in result["edits"]], [False, False])
        self.assertEqual(len(w.telegram.outbox), before, "no second routine message is sent")
        item = w.engine.store["evening"][f"DEMO-002|{TODAY}|DEMO-002-FAM|evening"]
        self.assertEqual((item["kind"], item["edit_error"]), ("no_reply", "simulated_edit_failure"))

    def test_each_failed_recipient_retries_alone_and_gives_up_after_three(self):
        w = World(telegram=DryRunTelegram(fail_times={"DEMO-001-CARE": 99}))
        w.engine.tick(w.at("18:30"))
        for minute in ("19:00", "19:01", "19:02", "19:03", "19:04"):
            w.engine.tick(w.at(minute))
        store = w.engine.store["evening"]
        self.assertEqual(store[f"DEMO-001|{TODAY}|DEMO-001-FAM|evening"]["attempts"], 1)
        failed = store[f"DEMO-001|{TODAY}|DEMO-001-CARE|evening"]
        self.assertEqual((failed["status"], failed["attempts"]), ("failed", 3))
        self.assertEqual(len(w.sent("DEMO-001", "evening")), 1)
        self.assertEqual(len(w.telegram.outbox), 13)

    def test_duplicate_and_unauthenticated_replies(self):
        w = World()
        w.engine.tick(w.at("18:30"))
        reply = w.reply("DEMO-001", "ok", "18:40")
        self.assertEqual(w.engine.on_reply(reply, w.at("18:40"))["status"], "recorded")
        self.assertEqual(w.engine.on_reply(reply, w.at("18:41"))["status"], "duplicate_ignored")
        stolen = dict(w.reply("DEMO-002", "ok", "18:42"), session_id=f"sess-{w.refs['DEMO-001']}")
        self.assertEqual(w.engine.on_reply(stolen, w.at("18:42"))["reason"], "session_not_bound_to_patient")
        wrong = dict(w.reply("DEMO-002", "ok", "18:43"), speaker="caregiver")
        self.assertEqual(w.engine.on_reply(wrong, w.at("18:43"))["reason"], "schema_invalid")
        cancelled = w.reply("DEMO-003", "ok", "18:44")
        self.assertEqual(w.engine.on_reply(cancelled, w.at("18:44"))["reason"], "participant_not_enrolled")
        w.engine.tick(w.at("19:00"))
        self.assertEqual({m["text"] for m in w.sent("DEMO-002", "evening")},
                         {"We haven't received Henri's evening reply. Could you check in with him?"})

    def test_reply_before_any_check_in_is_not_counted(self):
        w = World()
        self.assertEqual(w.engine.on_reply(w.reply("DEMO-001", "ok", "17:00"), w.at("17:00"))["status"], "no_open_checkin")

    def test_state_survives_a_restart(self):
        w = World()
        w.engine.tick(w.at("18:30"))
        w.engine.tick(w.at("19:00"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            w.engine.save(path)
            fresh_telegram, fresh_checkins = DryRunTelegram(), DryRunCheckin()
            restarted = EveningEngine(w.plans, fresh_checkins, fresh_telegram, store=EveningEngine.load_store(path))
            restarted.tick(w.at("19:05"))
            restarted.tick(w.at("21:00"))
        self.assertEqual((fresh_checkins.sent, fresh_telegram.outbox), ([], []))

    def test_pause_and_withdrawal(self):
        w = World()
        w.record("DEMO-001")["preferences"]["paused"] = True
        w.engine.tick(w.at("18:30"))
        w.enrollment.set_consent("DEMO-002", "withdrawn", "2026-11-28T18:40:00+01:00")
        w.engine.tick(w.at("19:00"))
        self.assertEqual(len(w.checkins.sent), 6)
        self.assertEqual(w.sent("DEMO-001", "evening") + w.sent("DEMO-002", "evening"), [])
        self.assertEqual(len(w.telegram.outbox), 10)

    def test_patient_chosen_evening_times(self):
        self.assertTrue(evening.valid_evening_times("17:45", "18:15"))
        self.assertFalse(evening.valid_evening_times("19:00", "18:30"))
        self.assertFalse(evening.valid_evening_times("18:30", "18:30"))
        self.assertFalse(evening.valid_evening_times("25:00", "26:00"))
        w = World()
        w.record("DEMO-001")["preferences"].update(checkin_time_local="17:45", update_time_local="18:15")
        w.engine.tick(w.at("17:45"))
        self.assertEqual([c["participant_ref"] for c in w.checkins.sent], [w.refs["DEMO-001"]])
        w.engine.tick(w.at("18:15"))
        self.assertEqual(len(w.telegram.outbox), 2)

    def test_other_time_zones_use_the_patients_own_clock(self):
        w = World()
        w.record("DEMO-001")["identity"]["time_zone"] = "America/New_York"
        w.engine.tick(w.at("18:30"))                                  # 12:30 in New York
        self.assertEqual(len(w.checkins.sent), 6)
        new_york = ZoneInfo("America/New_York")
        w.engine.tick(local_to_utc(DAY, "18:30", new_york))
        self.assertEqual(len(w.checkins.sent), 7)

    def test_daylight_saving_changes(self):
        paris = ZoneInfo("Europe/Paris")

        def utc(day, hhmm):
            return local_to_utc(date.fromisoformat(day), hhmm, paris).strftime("%H:%M")

        self.assertEqual((utc("2026-03-28", "18:30"), utc("2026-03-29", "18:30")), ("17:30", "16:30"))
        self.assertEqual((utc("2026-10-24", "19:00"), utc("2026-10-25", "19:00")), ("17:00", "18:00"))
        self.assertEqual(utc("2026-03-29", "02:30"), "01:30")        # a wall time that does not exist
        self.assertEqual(utc("2026-10-25", "02:30"), "00:30")        # one that happens twice: the first
        for day in ("2026-03-29", "2026-10-25"):
            w = World()
            d = date.fromisoformat(day)
            for hhmm in ("18:30", "18:31", "19:00", "19:01"):
                w.engine.tick(w.at(hhmm, d))
            self.assertEqual((len(w.checkins.sent), len(w.telegram.outbox)), (7, 14), day)
            self.assertTrue(all(f"|{day}|" in m["dedupe_key"] for m in w.telegram.outbox))

    def test_engine_that_starts_after_the_window_reports_a_technical_status(self):
        w = World()
        w.engine.tick(w.at("19:10"))
        self.assertEqual(w.checkins.sent, [])
        self.assertEqual({i["kind"] for i in w.engine.store["evening"].values()}, {"technical"})

    def test_naive_clock_is_refused(self):
        from datetime import datetime

        with self.assertRaises(ValueError):
            World().engine.tick(datetime(2026, 11, 28, 18, 30))

    def test_messages_carry_no_clinical_content_and_no_destination(self):
        w = contract.mixed_day()
        private = set()
        for person in w.demo["participants"]:
            private.update(c["name"].lower() for c in person["conditions"]["items"])
            private.update(m["generic_name"].lower() for m in person["medications"]["home"])
        for message in w.telegram.outbox:
            self.assertFalse([term for term in private if term in message["text"].lower()])
            self.assertNotIn("demo-chat://", json.dumps(message))
            self.assertNotIn("+33", json.dumps(message))


if __name__ == "__main__":
    unittest.main()
