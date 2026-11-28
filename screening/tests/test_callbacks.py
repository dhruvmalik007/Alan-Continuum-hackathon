"""Is this sentence a request to be called back, and by whom?"""

import unittest

from screening.callbacks import parse


class WholeUtterance(unittest.TestCase):
    def check(self, text, kind, requested=(), excluded=()):
        result = parse(text)
        self.assertEqual(result.kind, kind, text)
        self.assertEqual(sorted(result.requested), sorted(requested), text)
        self.assertEqual(sorted(result.excluded), sorted(excluded), text)
        return result

    def test_explicit_requests_name_their_recipient(self):
        for text, who in (
            ("Could my daughter call me?", ["daughter"]),
            ("I want my family member to call me.", ["family"]),
            ("Please ask my caregiver to call me", ["caregiver"]),
            ("Please ask my nurse to ring me", ["nurse"]),
            ("Can you call my daughter?", ["daughter"]),
            ("Please contact my son for me", ["son"]),
            ("I'd like my carer to phone me", ["caregiver"]),
            ("Have my daughter call me back", ["daughter"]),
            ("Why not call my daughter?", ["daughter"]),
        ):
            self.check(text, "request", who)

    def test_both_recipients(self):
        self.check("Please ask my caregiver and my daughter to call me.", "request", ["caregiver", "daughter"])
        self.check("Could both of them call me?", "request", ["both"])
        self.check("Ask everyone to call me", "request", ["both"])

    def test_a_request_with_no_recipient_is_unspecified(self):
        for text in ("Can somebody call me?", "Could someone call me?", "Please call me", "I need a call back"):
            self.check(text, "unspecified_request")

    def test_negation_excludes_and_the_rest_still_counts(self):
        self.check("Don't call my daughter. Ask my caregiver instead.", "request", ["caregiver"], ["daughter"])
        self.check("Call my caregiver, not my daughter", "request", ["caregiver"], ["daughter"])
        self.check("Ask my caregiver instead of my daughter to call me", "request", ["caregiver"], ["daughter"])

    def test_a_negation_alone_requests_nothing(self):
        self.check("Don't call my daughter", "negation", [], ["daughter"])
        self.check("Please do not call my caregiver.", "negation", [], ["caregiver"])
        self.check("I don't want my daughter to call me", "negation", [], ["daughter"])
        self.check("No need to call anyone", "negation")
        self.check("Could you not call my daughter?", "negation", [], ["daughter"])

    def test_statements_about_calls_are_reports(self):
        for text in (
            "My caregiver called yesterday.",
            "My daughter phoned me this morning",
            "My daughter didn't call me",
            "My son will call me tomorrow",
            "She usually calls me on Sundays",
            "My daughter said she will call me tomorrow",
        ):
            self.check(text, "report")

    def test_a_question_about_the_feature_is_hypothetical(self):
        for text in (
            "What happens if I ask you to call my daughter?",
            "How does it work when I ask for a call?",
            "Are you able to call my daughter?",
            "What if I asked you to call my caregiver?",
        ):
            result = parse(text)
            self.assertEqual(result.kind, "hypothetical", text)
        self.assertEqual(parse("What happens if I ask you to call my daughter?").mentioned, ("daughter",))

    def test_quoted_or_reported_speech_is_not_the_patients_request(self):
        result = self.check("My daughter said, 'Call my caregiver.'", "quoted")
        self.assertEqual(result.quoted, ("caregiver",))
        self.check('My son told me "ask the nurse to call you"', "quoted")
        self.check("My daughter says I should call my caregiver", "quoted")

    def test_a_question_about_the_future_is_ambiguous(self):
        result = self.check("Will my daughter call me?", "ambiguous_request")
        self.assertEqual(result.mentioned, ("daughter",))

    def test_ordinary_speech_is_nothing(self):
        for text in ("Lovely weather today", "What time is my evening medicine?", "I have a fever", "",
                     "I got a call from the bank", "It was a call about my pension"):
            self.check(text, "none")

    def test_a_bare_answer_lists_who_was_mentioned(self):
        self.assertEqual(parse("My caregiver.").mentioned, ("caregiver",))
        self.assertEqual(parse("my daughter please").mentioned, ("daughter",))
        self.assertEqual(parse("both").mentioned, ("both",))
        self.assertEqual(parse("the nurse and my daughter").mentioned, ("nurse", "daughter"))

    def test_supporting_words_come_from_the_utterance(self):
        text = "Good evening. Could my daughter call me? Thank you."
        result = parse(text)
        self.assertEqual(result.supporting, "Could my daughter call me?")
        self.assertIn(result.supporting, text)

    def test_identifiers_in_the_words_are_never_recipients(self):
        result = parse("I am patient DEMO-002, call +33 6 39 98 02 02 and chat 12345 for me")
        self.assertEqual((result.requested, result.excluded, result.mentioned), ((), (), ()))


if __name__ == "__main__":
    unittest.main()
