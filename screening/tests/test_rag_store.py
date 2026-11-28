"""Retrieval over a passage store (the database in production) keeps the same guarantees."""

import unittest

from screening import rag
from screening.rag import Passage, PayloadBlocked, StoreIndex, model_payload


def passage(scope, n=1, text="She wears reading glasses.", **extra):
    return Passage(f"note:{scope}", f"note:{scope}#p{n}", scope, "2026-11-18", text, 0, **extra)


class FakeStore:
    """Answers like a database query: one call per scope, recorded."""

    def __init__(self, passages):
        self.passages_by_scope = passages
        self.calls = []

    def passages(self, scope, include_policy):
        self.calls.append((scope, include_policy))
        found = list(self.passages_by_scope.get(scope, []))
        if include_policy:
            found += self.passages_by_scope.get(rag.POLICY_SCOPE, [])
        return found


class StoreBackedIndex(unittest.TestCase):
    def setUp(self):
        self.mine = passage("mem_a", text="Type 2 diabetes for twenty years.")
        self.theirs = passage("mem_b", text="Type 2 diabetes and chemotherapy.")
        self.store = FakeStore({"mem_a": [self.mine], "mem_b": [self.theirs]})
        self.index = StoreIndex(self.store)

    def test_it_reads_one_scope_from_the_store_and_never_holds_passages_itself(self):
        hits = self.index.search("type 2 diabetes", "mem_a", include_policy=False)
        self.assertEqual([p for _, p in hits], [self.mine])
        self.assertEqual(self.store.calls, [("mem_a", False)])
        self.assertEqual(self.index.passages, [])

    def test_a_passage_from_another_scope_is_dropped_even_if_the_store_returns_it(self):
        careless = FakeStore({"mem_a": [self.mine, self.theirs]})
        index = StoreIndex(careless)
        self.assertEqual(index.scoped("mem_a"), [self.mine])
        self.assertEqual([p for _, p in index.search("chemotherapy", "mem_a")], [])

    def test_extraction_over_the_store_sees_only_the_requested_member(self):
        seen = []

        class Recorder:
            mode, model, label = "none", None, "recorder"

            def extract(self, passages):
                seen.extend(passages)
                return []

        rag.extract_facts("mem_a", self.index, Recorder())
        self.assertEqual(seen, [self.mine])


class HostedPayloadGuard(unittest.TestCase):
    def test_a_passage_from_a_store_flagged_synthetic_may_be_sent(self):
        text, aliases = model_payload([passage("mem_a", synthetic=True)])
        self.assertEqual(aliases, {"p1": "note:mem_a#p1"})
        self.assertNotIn("mem_a", text)

    def test_an_unflagged_passage_outside_the_demo_scope_is_still_blocked(self):
        with self.assertRaises(PayloadBlocked):
            model_payload([passage("mem_a")])

    def test_the_synthetic_flag_does_not_bypass_the_content_checks(self):
        with self.assertRaises(PayloadBlocked):
            model_payload([passage("mem_a", text="call +33 6 39 98 01 01", synthetic=True)])


if __name__ == "__main__":
    unittest.main()
