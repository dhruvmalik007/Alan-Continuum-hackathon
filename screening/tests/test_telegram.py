"""The real Telegram sender and the pairing step, against a stand-in for Telegram.

No test here opens a network connection or needs a bot token.
"""

import io
import json
import stat
import tempfile
import traceback
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from screening import telegram
from screening.contacts import Onboarding
from screening.contract import World
from screening.evening import SendError
from screening.turn import TurnEngine

TOKEN = "123456:TEST-not-a-real-token"
ELISE, MARGUERITE = "DEMO-001", "DEMO-010"
FAMILY = {"recipient_id": "DEMO-001-FAM", "role": "family_member", "chat_ref": 555001}


class FakeTelegram:
    """Stands in for api.telegram.org: records calls, answers from a script."""

    def __init__(self, replies=()):
        self.calls, self.replies = [], list(replies)

    def __call__(self, method, payload):
        self.calls.append((method, payload))
        if self.replies:
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return {"ok": True, "result": {"message_id": 100 + len(self.calls)}}


class FakeClock:
    def __init__(self):
        self.t, self.slept = 1000.0, []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.slept.append(round(seconds, 2))
        self.t += seconds


def make(replies=()):
    fake, clock = FakeTelegram(replies), FakeClock()
    return telegram.TelegramBotSender(TOKEN, transport=fake, clock=clock.now, sleep=clock.sleep), fake, clock


def error(code, description=""):
    return {"ok": False, "error_code": code, "description": description}


def say(world, turn, pid, text, uid="u1"):
    ref = world.refs[pid]
    return turn.handle(ref, f"sess-{ref}", {
        "utterance_id": uid, "text": text, "timestamp": world._stamp("15:00"), "language": "en",
        "is_final": True, "transcription_quality": 0.94,
    }, world.at("15:00"))


class Sending(unittest.TestCase):
    def test_send_is_a_plain_text_message_to_the_bound_chat(self):
        sender, fake, _ = make()
        ref = sender.send(FAMILY, "Élise would like you to call her.", "key-1")
        self.assertEqual(fake.calls, [("sendMessage", {"chat_id": 555001, "text": "Élise would like you to call her."})])
        self.assertEqual(ref, "555001:101")
        self.assertTrue(sender.real_dispatch)

    def test_an_inert_demo_chat_can_never_be_messaged(self):
        sender, fake, _ = make()
        for chat, code in (("demo-chat://family_member/camille-garnier", "no_real_chat"), (None, "no_real_chat"),
                           ("", "no_real_chat"), (True, "no_real_chat"), ("@camille", "no_real_chat"),
                           (-100123, "chat_not_private"), ("-42", "chat_not_private")):
            with self.assertRaises(SendError) as caught:
                sender.send(dict(FAMILY, chat_ref=chat), "hello", "k")
            self.assertEqual(caught.exception.code, code, chat)
        self.assertEqual(fake.calls, [], "nothing reached Telegram")

    def test_provider_errors_become_stable_codes(self):
        for reply, code in (
            (error(403, "Forbidden: bot was blocked by the user"), "recipient_blocked_bot"),
            (error(400, "Bad Request: chat not found"), "chat_unreachable"),
            (error(400, "Bad Request: message text is empty"), "rejected"),
            (error(429, "Too Many Requests: retry after 3"), "rate_limited"),
            (error(401, "Unauthorized"), "bot_token_rejected"),
            (error(404, "Not Found"), "bot_token_rejected"),
            (error(500, "Internal Server Error"), "provider_error"),
            (SendError("timeout"), "timeout"),
            ("not a dict", "provider_error"),
        ):
            sender, _, _ = make([reply])
            with self.assertRaises(SendError) as caught:
                sender.send(FAMILY, "hello", "k")
            self.assertEqual(caught.exception.code, code, reply)
            self.assertEqual(sender.last_send_error, code)
        sender, _, _ = make([error(500), {"ok": True, "result": {"message_id": 7}}])
        with self.assertRaises(SendError):
            sender.send(FAMILY, "hello", "k")
        sender.send(FAMILY, "hello", "k")
        self.assertIsNone(sender.last_send_error, "cleared by the next success")

    def test_one_chat_is_paced_and_other_chats_are_not(self):
        sender, _, clock = make()
        sender.send(FAMILY, "one", "k1")
        sender.send(FAMILY, "two", "k2")
        sender.send(dict(FAMILY, chat_ref=555002), "three", "k3")
        self.assertEqual(clock.slept, [telegram.MIN_GAP_SECONDS])

    def test_edit_targets_the_message_that_was_sent(self):
        sender, fake, _ = make()
        ref = sender.send(FAMILY, "first", "k")
        sender.edit(FAMILY, ref, "second", "k")
        self.assertEqual(fake.calls[1], ("editMessageText", {"chat_id": 555001, "message_id": 101, "text": "second"}))
        with self.assertRaises(SendError):
            sender.edit(dict(FAMILY, chat_ref=555999), ref, "third", "k")

    def test_the_token_never_shows(self):
        sender, _, _ = make()
        self.assertNotIn("TEST-not-a-real-token", repr(sender) + str(vars(sender).get("last_send_error")))
        with self.assertRaises(ValueError):
            telegram.TelegramBotSender("")

        def refuse(request, timeout):
            raise urllib.error.URLError(f"cannot reach {request.full_url}")

        real = telegram.TelegramBotSender(TOKEN, sleep=lambda s: None)
        with mock.patch("urllib.request.urlopen", refuse):
            try:
                real.send(FAMILY, "hello", "k")
            except SendError as exc:
                shown = "".join(traceback.format_exception(exc)) + str(exc) + repr(exc)
        self.assertNotIn("TEST-not-a-real-token", shown)
        self.assertEqual(real.last_send_error, "network_error")

    def test_the_http_transport_posts_json_and_reads_error_bodies(self):
        seen = {}

        def answer(request, timeout):
            seen.update(url=request.full_url, body=json.loads(request.data), method=request.get_method(),
                        timeout=timeout, content_type=request.get_header("Content-type"))
            return io.BytesIO(json.dumps({"ok": True, "result": {"message_id": 9}}).encode())

        real = telegram.TelegramBotSender(TOKEN, sleep=lambda s: None, timeout=4)
        with mock.patch("urllib.request.urlopen", answer):
            self.assertEqual(real.send(FAMILY, "hello", "k"), "555001:9")
        self.assertEqual(seen, {"url": f"https://api.telegram.org/bot{TOKEN}/sendMessage", "method": "POST",
                                "body": {"chat_id": 555001, "text": "hello"}, "timeout": 4,
                                "content_type": "application/json"})

        def blocked(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(
                json.dumps(error(403, "Forbidden: bot was blocked by the user")).encode()))

        with mock.patch("urllib.request.urlopen", blocked):
            with self.assertRaises(SendError) as caught:
                real.send(FAMILY, "hello", "k")
        self.assertEqual(caught.exception.code, "recipient_blocked_bot")

        def slow(request, timeout):
            raise TimeoutError("timed out")

        with mock.patch("urllib.request.urlopen", slow):
            with self.assertRaises(SendError) as caught:
                real.send(FAMILY, "hello", "k")
        self.assertEqual(caught.exception.code, "timeout")


class ThroughTheEngine(unittest.TestCase):
    def world(self, replies=(), bindings=()):
        sender, fake, _ = make(replies)
        world = World(telegram=sender)
        telegram.apply_bindings(world.demo, list(bindings))
        return world, TurnEngine(world), fake

    def test_a_real_send_is_reported_as_accepted_and_nothing_more(self):
        world, turn, fake = self.world(bindings=[
            {"participant_id": ELISE, "role": "family_member", "chat_id": 555001, "bound_at": "2026-11-28T15:00:00+01:00"}])
        result = say(world, turn, ELISE, "Could my daughter call me?")
        self.assertEqual([(a["recipient_role"], a["status"]) for a in result["actions"]],
                         [("family_member", "provider_accepted")])
        self.assertIn("I sent your daughter a request to call you", result["reply"])
        self.assertEqual(fake.calls, [("sendMessage", {"chat_id": 555001, "text": "Élise would like you to call her."})])

    def test_an_unpaired_contact_fails_once_and_is_not_retried(self):
        world, turn, fake = self.world(bindings=[
            {"participant_id": ELISE, "role": "family_member", "chat_id": 555001, "bound_at": "t"}])
        result = say(world, turn, ELISE, "Please ask my caregiver and my daughter to call me.")
        self.assertEqual(sorted((a["recipient_role"], a["status"]) for a in result["actions"]),
                         [("caregiver", "failed"), ("family_member", "provider_accepted")])
        self.assertIn("wasn't able to send the request to your caregiver", result["reply"])
        turn.retry(world.at("15:05"))
        turn.retry(world.at("15:06"))
        self.assertEqual(len(fake.calls), 1, "only the paired chat was ever contacted")

    def test_blocked_is_final_and_rate_limited_is_retried(self):
        binding = [{"participant_id": ELISE, "role": "family_member", "chat_id": 555001, "bound_at": "t"}]
        world, turn, fake = self.world([error(403, "Forbidden: bot was blocked by the user")], binding)
        result = say(world, turn, ELISE, "Could my daughter call me?")
        self.assertEqual(result["actions"][0]["status"], "failed")
        turn.retry(world.at("15:05"))
        self.assertEqual(len(fake.calls), 1)

        world, turn, fake = self.world([error(429, "Too Many Requests: retry after 2")], binding)
        result = say(world, turn, ELISE, "Could my daughter call me?")
        self.assertEqual(result["actions"][0]["status"], "queued")
        turn.retry(world.at("15:05"))
        self.assertEqual(turn.actions_for(world.refs[ELISE], "u1")[0]["status"], "provider_accepted")
        self.assertEqual(len(fake.calls), 2)

    def test_one_caregiver_chat_receives_each_patients_request_by_name(self):
        both = [{"participant_id": pid, "role": "caregiver", "chat_id": 777, "bound_at": "t"}
                for pid in (ELISE, MARGUERITE)]
        world, turn, fake = self.world(bindings=both)
        say(world, turn, ELISE, "Please ask my caregiver to call me.")
        say(world, turn, MARGUERITE, "Please ask my caregiver to call me.")
        self.assertEqual(fake.calls, [
            ("sendMessage", {"chat_id": 777, "text": "Élise would like you to call her."}),
            ("sendMessage", {"chat_id": 777, "text": "Marguerite would like you to call her."}),
        ])


class Pairing(unittest.TestCase):
    NAMES = {ELISE: "Élise", MARGUERITE: "Marguerite"}

    def start(self, onboarding, code, chat_id=777, chat_type="private"):
        update = {"update_id": 1, "message": {"message_id": 5, "chat": {"id": chat_id, "type": chat_type},
                                              "text": f"/start {code}".strip()}}
        return telegram.handle_update(update, onboarding, "2026-11-28T15:10:00+01:00", self.NAMES)

    def test_start_with_an_invitation_binds_the_private_chat_and_always_replies(self):
        onboarding = Onboarding()
        first = self.start(onboarding, onboarding.create_invitation(ELISE, "caregiver"))
        self.assertEqual((first["action"], first["chat_id"]), ("bound", 777))
        self.assertEqual(first["binding"], {"participant_id": ELISE, "role": "caregiver", "chat_id": 777,
                                            "bound_at": "2026-11-28T15:10:00+01:00"})
        self.assertEqual(first["reply"], "Connected. You will receive updates about Élise here.")
        second = self.start(onboarding, onboarding.create_invitation(MARGUERITE, "caregiver"))
        self.assertEqual(second["reply"], "Connected. You will receive updates about Élise and Marguerite here.")

    def test_every_other_branch_replies_and_binds_nothing(self):
        onboarding = Onboarding()
        code = onboarding.create_invitation(ELISE, "caregiver")
        self.start(onboarding, code)
        cases = (
            (self.start(onboarding, code), "already used"),
            (self.start(onboarding, "never-issued"), "don't recognise"),
            (self.start(onboarding, ""), "invitation link"),
            (self.start(onboarding, onboarding.create_invitation(ELISE, "family_member")), "other contact"),
            (self.start(onboarding, onboarding.create_invitation(MARGUERITE, "caregiver"), chat_type="group"),
             "private chat"),
        )
        for result, words in cases:
            self.assertEqual(result["action"], "reply")
            self.assertIn(words, result["reply"])
            self.assertNotIn("binding", result)
        plain = telegram.handle_update({"message": {"chat": {"id": 777, "type": "private"}, "text": "hello"}},
                                       onboarding, "t", self.NAMES)
        self.assertEqual((plain["action"], plain["chat_id"]), ("reply", 777))
        self.assertEqual(telegram.handle_update({"update_id": 3}, onboarding, "t", self.NAMES), {"action": "ignore"})

    def test_deep_link_and_invitation_code_fit_telegrams_rules(self):
        code = Onboarding().create_invitation(ELISE, "caregiver")
        self.assertRegex(code, r"^[A-Za-z0-9_-]{1,64}$")
        self.assertEqual(telegram.deep_link("alan_continuum_bot", code),
                         f"https://t.me/alan_continuum_bot?start={code}")


class Bindings(unittest.TestCase):
    def test_bindings_replace_only_the_paired_contacts_chat(self):
        world = World()
        before = world.record(ELISE)["contacts"][0]["chat_binding"]["chat_ref"]
        applied = telegram.apply_bindings(world.demo, [
            {"participant_id": ELISE, "role": "caregiver", "chat_id": 777, "bound_at": "t"},
            {"participant_id": "DEMO-999", "role": "caregiver", "chat_id": 1, "bound_at": "t"},
        ])
        self.assertEqual(applied, 1)
        family, caregiver = world.record(ELISE)["contacts"]
        self.assertEqual(family["chat_binding"]["chat_ref"], before)
        self.assertEqual((caregiver["chat_binding"]["chat_ref"], caregiver["chat_binding"]["simulated"]), (777, False))
        self.assertTrue(caregiver["chat_binding"]["verified"])

    def test_the_bindings_file_is_private_and_round_trips(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "restricted" / "telegram_bindings.json"
            self.assertEqual(telegram.load_bindings(path), [])
            telegram.save_binding(path, {"participant_id": ELISE, "role": "caregiver", "chat_id": 777, "bound_at": "t"})
            telegram.save_binding(path, {"participant_id": MARGUERITE, "role": "caregiver", "chat_id": 777, "bound_at": "t"})
            telegram.save_binding(path, {"participant_id": ELISE, "role": "caregiver", "chat_id": 778, "bound_at": "t2"})
            saved = telegram.load_bindings(path)
            self.assertEqual([(b["participant_id"], b["chat_id"]) for b in saved], [(MARGUERITE, 777), (ELISE, 778)])
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)


def start_update(code, chat_id=777, update_id=40):
    return {"update_id": update_id, "message": {"message_id": 1, "chat": {"id": chat_id, "type": "private"},
                                                "text": f"/start {code}"}}


def ok(result):
    return {"ok": True, "result": result}


class WaitingForThePhone(unittest.TestCase):
    def test_polls_until_the_invitation_is_opened_then_confirms_in_the_chat(self):
        onboarding = Onboarding(token_factory=lambda pid, role: "CODE123")
        code = onboarding.create_invitation(ELISE, "caregiver")
        sender, fake, _ = make([ok([]), ok([start_update(code)]), ok({"message_id": 2}), ok([])])
        binding = telegram.wait_for_pairing(sender, onboarding, {ELISE: "Élise"}, lambda: "2026-11-28T15:30:00+01:00")
        self.assertEqual(binding, {"participant_id": ELISE, "role": "caregiver", "chat_id": 777,
                                   "bound_at": "2026-11-28T15:30:00+01:00"})
        self.assertEqual([method for method, _ in fake.calls], ["getUpdates", "getUpdates", "sendMessage", "getUpdates"])
        self.assertEqual(fake.calls[2][1], {"chat_id": 777, "text": "Connected. You will receive updates about Élise here."})
        self.assertEqual(fake.calls[3][1], {"offset": 41, "timeout": 0}, "the update is acknowledged")

    def test_a_stranger_gets_an_answer_and_nothing_is_bound(self):
        onboarding = Onboarding(token_factory=lambda pid, role: "CODE123")
        onboarding.create_invitation(ELISE, "caregiver")
        sender, fake, _ = make([ok([start_update("WRONG", chat_id=999)]), ok({"message_id": 2})] + [ok([])] * 3)
        self.assertIsNone(telegram.wait_for_pairing(sender, onboarding, {}, lambda: "t", rounds=3))
        self.assertIn("don't recognise", fake.calls[1][1]["text"])
        self.assertEqual(onboarding.patients_of(999), [])

    def test_a_bot_with_a_webhook_fails_loudly(self):
        sender, _, _ = make([error(409, "Conflict: can't use getUpdates method while webhook is active")])
        with self.assertRaises(SendError) as caught:
            telegram.wait_for_pairing(sender, Onboarding(), {}, lambda: "t")
        self.assertEqual(caught.exception.code, "webhook_active")

    def test_earlier_pairings_still_count_in_a_later_run(self):
        onboarding = Onboarding(token_factory=lambda pid, role: f"code-{pid}-{role}")
        onboarding.restore([{"participant_id": ELISE, "role": "caregiver", "chat_id": 777, "bound_at": "t"}])
        self.assertEqual(onboarding.patients_of(777), [(ELISE, "caregiver")])
        again = telegram.handle_update(start_update(onboarding.create_invitation(MARGUERITE, "caregiver")),
                                       onboarding, "t", {ELISE: "Élise", MARGUERITE: "Marguerite"})
        self.assertEqual(again["reply"], "Connected. You will receive updates about Élise and Marguerite here.")
        clash = telegram.handle_update(start_update(onboarding.create_invitation(ELISE, "family_member")),
                                       onboarding, "t", {})
        self.assertIn("other contact", clash["reply"])


class CommandLine(unittest.TestCase):
    def run_cli(self, argv, env=None):
        from contextlib import redirect_stdout

        from screening.__main__ import main

        out = io.StringIO()
        with mock.patch.dict("os.environ", env or {}, clear=False), redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def test_say_is_a_dry_run_unless_asked(self):
        code, out = self.run_cli(["say", "Could my daughter call me?"])
        self.assertEqual(code, 0)
        self.assertIn("Demo mode: I recorded a request for your daughter to call you.", out)
        self.assertIn("family_member", out)
        self.assertIn("Dry run: nothing was sent.", out)

    def test_send_needs_a_bot_token_and_says_how(self):
        with mock.patch("screening.__main__.load_dotenv", lambda: []):
            code, out = self.run_cli(["say", "Could my daughter call me?", "--send"], env={"TELEGRAM_BOT_TOKEN": ""})
        self.assertEqual(code, 2)
        self.assertIn("TELEGRAM_BOT_TOKEN", out)

    def test_send_goes_only_to_paired_chats_and_never_prints_them(self):
        sender, fake, _ = make()
        with tempfile.TemporaryDirectory() as folder:
            bindings = Path(folder) / "telegram_bindings.json"
            telegram.save_binding(bindings, {"participant_id": ELISE, "role": "family_member", "chat_id": 555001, "bound_at": "t"})
            with mock.patch("screening.telegram.TelegramBotSender", lambda token: sender), \
                    mock.patch("screening.__main__.load_dotenv", lambda: []):
                code, out = self.run_cli(
                    ["say", "Please ask my caregiver and my daughter to call me.", "--send", "--bindings", str(bindings)],
                    env={"TELEGRAM_BOT_TOKEN": TOKEN})
        self.assertEqual(code, 0)
        self.assertEqual(fake.calls, [("sendMessage", {"chat_id": 555001, "text": "Élise would like you to call her."})])
        self.assertIn("REAL SEND", out)
        self.assertIn("provider_accepted", out)
        self.assertIn("failed", out, "the unpaired caregiver is reported, not hidden")
        for private in ("555001", TOKEN, "TEST-not-a-real-token"):
            self.assertNotIn(private, out)

    def test_pair_prints_the_link_waits_and_saves_without_showing_the_chat(self):
        with tempfile.TemporaryDirectory() as folder:
            bindings = Path(folder) / "telegram_bindings.json"
            sender, fake, _ = make([ok({"username": "test_bot"}), ok([start_update("CODE123", chat_id=777)]),
                                    ok({"message_id": 2}), ok([])])
            with mock.patch("screening.telegram.TelegramBotSender", lambda token: sender), \
                    mock.patch("secrets.token_urlsafe", lambda n: "CODE123"), \
                    mock.patch("screening.__main__.load_dotenv", lambda: []):
                code, out = self.run_cli(
                    ["pair", "--participant", MARGUERITE, "--role", "caregiver", "--bindings", str(bindings)],
                    env={"TELEGRAM_BOT_TOKEN": TOKEN})
            saved = telegram.load_bindings(bindings)
        self.assertEqual(code, 0)
        self.assertIn("https://t.me/test_bot?start=CODE123", out)
        self.assertIn("Paired", out)
        self.assertEqual([(b["participant_id"], b["role"], b["chat_id"]) for b in saved], [(MARGUERITE, "caregiver", 777)])
        self.assertNotIn("777", out)
        self.assertNotIn(TOKEN, out)

    def test_pair_explains_a_webhook_conflict_and_a_missing_token(self):
        sender, _, _ = make([ok({"username": "test_bot"}), error(409, "Conflict")])
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch("screening.telegram.TelegramBotSender", lambda token: sender), \
                mock.patch("screening.__main__.load_dotenv", lambda: []):
            code, out = self.run_cli(["pair", "--participant", ELISE, "--role", "caregiver",
                                      "--bindings", str(Path(folder) / "b.json")], env={"TELEGRAM_BOT_TOKEN": TOKEN})
            self.assertEqual(code, 1)
            self.assertIn("webhook", out)
            code, out = self.run_cli(["pair", "--participant", ELISE, "--role", "caregiver"], env={"TELEGRAM_BOT_TOKEN": ""})
        self.assertEqual(code, 2)
        self.assertIn("TELEGRAM_BOT_TOKEN", out)


if __name__ == "__main__":
    unittest.main()
