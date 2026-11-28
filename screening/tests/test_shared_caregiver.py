"""One caregiver, several patients, the same Telegram chat with the bot."""

import unittest

from screening import contacts, demo
from screening.contract import World
from screening.evening import DryRunTelegram
from screening.turn import TurnEngine

ELISE, HENRI, MARGUERITE = "DEMO-001", "DEMO-002", "DEMO-010"


class ChatRecorder(DryRunTelegram):
    """Remembers which chat each message would go to. The outbox itself never holds that."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.chats: list[tuple] = []

    def send(self, recipient, text, key):
        ref = super().send(recipient, text, key)
        self.chats.append((recipient["chat_ref"], text))
        return ref


def share_caregiver(record_of, source=ELISE, target=HENRI) -> str:
    """Make `target`'s caregiver the same person, number and chat as `source`'s."""
    mine, theirs = record_of(source)["contacts"][1], record_of(target)["contacts"][1]
    for key in ("full_name", "relationship", "phone_e164"):
        theirs[key] = mine[key]
    theirs["chat_binding"]["chat_ref"] = mine["chat_binding"]["chat_ref"]
    return mine["chat_binding"]["chat_ref"]


def evening(world):
    world.engine.tick(world.at("18:30"))
    world.engine.tick(world.at("19:00"))


def in_chat(world, chat) -> list[str]:
    return sorted(text for ref, text in world.telegram.chats if ref == chat)


def say(world, turn, pid, text, uid):
    ref = world.refs[pid]
    return turn.handle(ref, f"sess-{ref}", {
        "utterance_id": uid, "text": text, "timestamp": world._stamp("15:00"), "language": "en",
        "is_final": True, "transcription_quality": 0.94,
    }, world.at("15:00"))


class OneChatSeveralPatients(unittest.TestCase):
    def setUp(self):
        # In the demo data one visiting nurse follows Élise and Marguerite.
        self.world = World(telegram=ChatRecorder())
        self.chat = self.world.record(ELISE)["contacts"][1]["chat_binding"]["chat_ref"]

    def test_the_demo_has_one_caregiver_following_two_enrolled_patients(self):
        mine, hers = (self.world.record(pid)["contacts"][1] for pid in (ELISE, MARGUERITE))
        for key in ("full_name", "relationship", "phone_e164"):
            self.assertEqual(mine[key], hers[key])
        self.assertEqual(mine["chat_binding"]["chat_ref"], hers["chat_binding"]["chat_ref"])
        self.assertNotEqual(mine["contact_id"], hers["contact_id"], "the link to each patient stays separate")
        self.assertTrue(self.world.enrollment.is_enrolled(ELISE) and self.world.enrollment.is_enrolled(MARGUERITE))

    def test_one_message_per_patient_and_each_names_its_patient(self):
        evening(self.world)
        self.assertEqual(in_chat(self.world, self.chat), [
            "We haven't received Marguerite's evening reply. Could you check in with her?",
            "We haven't received Élise's evening reply. Could you check in with her?",
        ])
        keys = [m["dedupe_key"] for m in self.world.telegram.outbox if m["recipient_ref"].endswith("-CARE")
                and m["dedupe_key"].split("|")[0] in (ELISE, MARGUERITE)]
        self.assertEqual(sorted(k.split("|")[0] for k in keys), [ELISE, MARGUERITE])
        self.assertEqual(len(self.world.telegram.outbox), 14, "still one message per patient and recipient")

    def test_a_replay_does_not_repeat_either_patients_message(self):
        evening(self.world)
        for minute in ("19:00", "19:01", "19:30"):
            self.world.engine.tick(self.world.at(minute))
        self.assertEqual(len(in_chat(self.world, self.chat)), 2)

    def test_each_patient_authorizes_the_caregiver_separately(self):
        self.world.record(MARGUERITE)["contacts"][1]["patient_sharing_authorization"]["authorized"] = False
        evening(self.world)
        self.assertEqual(in_chat(self.world, self.chat),
                         ["We haven't received Élise's evening reply. Could you check in with her?"])
        her_family = [m for m in self.world.telegram.outbox if m["recipient_ref"] == "DEMO-010-FAM"]
        self.assertEqual(len(her_family), 1, "her family member still hears")

    def test_a_callback_request_names_the_patient_who_asked(self):
        turn = TurnEngine(self.world)
        say(self.world, turn, MARGUERITE, "Please ask my caregiver to call me.", "u1")
        say(self.world, turn, ELISE, "Please ask my caregiver to call me.", "u1")
        self.assertEqual(in_chat(self.world, self.chat),
                         ["Marguerite would like you to call her.", "Élise would like you to call her."])

    def test_two_patients_with_the_same_first_name_get_their_full_names(self):
        self.world.record(MARGUERITE)["identity"].update(full_name="Élise Blanc", preferred_name="Élise")
        evening(self.world)
        self.assertEqual(in_chat(self.world, self.chat), [
            "We haven't received Élise Blanc's evening reply. Could you check in with her?",
            "We haven't received Élise Garnier's evening reply. Could you check in with her?",
        ])
        # A chat that only knows one Élise keeps the short name.
        family = self.world.record(ELISE)["contacts"][0]["chat_binding"]["chat_ref"]
        self.assertEqual(in_chat(self.world, family),
                         ["We haven't received Élise's evening reply. Could you check in with her?"])

    def test_a_message_about_one_patient_never_mentions_another(self):
        evening(self.world)
        for text in in_chat(self.world, self.chat):
            self.assertEqual(sum(name in text for name in ("Élise", "Marguerite")), 1, text)

    def test_overview_lists_the_patients_behind_each_chat(self):
        records = [self.world.record(pid) for pid in self.world.refs]
        by_chat = contacts.patients_by_chat(records)
        self.assertEqual(by_chat[self.chat], [ELISE, MARGUERITE])
        self.assertEqual(sum(1 for people in by_chat.values() if len(people) > 1), 1)
        self.assertEqual(len(by_chat), 19, "ten family chats and nine caregiver chats")


class PairingAndValidation(unittest.TestCase):
    def test_one_private_chat_can_be_paired_for_several_patients(self):
        tokens = iter(["t1", "t2", "t3", "t4"])
        onboarding = contacts.Onboarding(token_factory=lambda pid, role: next(tokens))
        chat = {"id": 4242, "type": "private"}
        first = onboarding.handle_start(onboarding.create_invitation(ELISE, "caregiver"), chat, "t")
        second = onboarding.handle_start(onboarding.create_invitation(HENRI, "caregiver"), chat, "t")
        self.assertEqual((first["participant_id"], second["participant_id"]), (ELISE, HENRI))
        self.assertEqual(first["chat_binding"]["chat_ref"], second["chat_binding"]["chat_ref"])
        self.assertEqual(onboarding.patients_of(4242), [(ELISE, "caregiver"), (HENRI, "caregiver")])
        # The same person may be family for one patient and caregiver for another...
        third = onboarding.handle_start(onboarding.create_invitation("DEMO-004", "family_member"), chat, "t")
        self.assertEqual(third["role"], "family_member")
        # ...but one patient's two contacts stay two different chats.
        with self.assertRaises(contacts.OnboardingError) as caught:
            onboarding.handle_start(onboarding.create_invitation(ELISE, "family_member"), chat, "t")
        self.assertEqual(caught.exception.code, "chat_already_bound_to_other_role")

    def test_a_shared_caregiver_is_a_valid_demo_file(self):
        built = demo.build_demo()
        people = {p["participant_id"]: p for p in built["participants"]}
        share_caregiver(people.__getitem__)
        self.assertEqual(demo.demo_problems(built), [])

    def test_one_number_for_two_different_people_is_still_a_problem(self):
        built = demo.build_demo()
        people = {p["participant_id"]: p for p in built["participants"]}
        share_caregiver(people.__getitem__)
        people[HENRI]["contacts"][1]["full_name"] = "Somebody Else"
        self.assertTrue(any("two different contacts" in p for p in demo.demo_problems(built)))
        built = demo.build_demo()
        people = {p["participant_id"]: p for p in built["participants"]}
        people[HENRI]["identity"]["patient_phone"] = people[ELISE]["identity"]["patient_phone"]
        self.assertTrue(any("patient telephone numbers repeat" in p for p in demo.demo_problems(built)))
        built = demo.build_demo()
        people = {p["participant_id"]: p for p in built["participants"]}
        people[HENRI]["contacts"][1]["chat_binding"]["chat_ref"] = people[ELISE]["contacts"][1]["chat_binding"]["chat_ref"]
        self.assertTrue(any("one chat" in p for p in demo.demo_problems(built)),
                        "two different people cannot share a chat")


if __name__ == "__main__":
    unittest.main()
