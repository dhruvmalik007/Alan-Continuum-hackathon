"""The deterministic safety floor must do its job, and must fail loudly if it can't.

Two concerns, both from the Goldfish review of 2026-11-13:
  1. Natural French phrasings that a patient would actually use must escalate.
  2. An empty or truncated rule set must not degrade silently.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

# Self-contained: import the sibling module so this suite runs from anywhere with
# no package layout and no installed project.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules  # noqa: E402


class TestNaturalPhrasings:
    """A patient says "j'ai du mal à respirer", not "difficulté respiratoire"."""

    @pytest.mark.parametrize(
        ("utterance", "expected"),
        [
            ("douleur thoracique", "douleur thoracique"),
            ("j'ai une douleur thoracique depuis ce matin", "douleur thoracique"),
            ("j'ai du mal à respirer", "difficulté à respirer"),
            ("mal a respirer", "difficulté à respirer"),
            ("je suis essoufflée", "difficulté à respirer"),
            ("je suis tombée cette nuit", "chute"),
            ("j'ai chuté dans la salle de bain", "chute"),
            ("je me suis cassé la figure", "chute"),
            ("je me suis cogné la tête", "choc à la tête"),
            ("ça saigne beaucoup", "saignement important"),
            ("mon mollet est gonflé", "signe de phlébite"),
            ("je ne sais plus quel jour on est", "confusion"),
            ("je veux mourir", "détresse suicidaire"),
        ],
    )
    def test_escalates(self, utterance: str, expected: str) -> None:
        assert rules.find_red_flag(utterance) == expected

    @pytest.mark.parametrize(
        "utterance",
        [
            "je ne saigne pas",
            "je n'ai pas de fièvre",
            "pas de chute",
            "je ne suis pas essoufflée",
            "non, je ne suis pas confuse",
        ],
    )
    def test_negations_do_not_escalate(self, utterance: str) -> None:
        assert rules.find_red_flag(utterance) is None


class TestRuleSetInvariant:
    """A gate that silently stops escalating is worse than one that refuses to start."""

    def test_validate_passes_on_the_shipped_rules(self) -> None:
        rules.validate()

    def test_rule_count_has_a_floor(self) -> None:
        assert len(rules.RED_FLAGS) >= rules._MIN_RED_FLAGS

    def test_empty_rule_set_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rules, "RED_FLAGS", [])
        with pytest.raises(RuntimeError, match="incomplete"):
            rules.validate()

    def test_a_failing_canary_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Simulate a rule set that is present but no longer covers the canaries."""
        monkeypatch.setattr(rules, "RED_FLAGS", [("zzz_never_matches", "nothing")] * 15)
        with pytest.raises(RuntimeError, match="canary failed"):
            rules.validate()

    def test_invariant_runs_at_import(self) -> None:
        """The check is not opt-in; importing the module is enough."""
        source = (
            __import__("pathlib").Path(rules.__file__).read_text(encoding="utf-8")
        )
        assert "\nvalidate()\n" in source


class TestPainScore:
    """A fabricated pain score is reported to the family as fact.

    Found by the EGM tech-debt lens: the old implementation took the first digit
    in the sentence, so "j'ai mal au dos depuis 8 jours" became pain 8/10.
    """

    @pytest.mark.parametrize(
        ("utterance", "expected"),
        [
            ("j'ai mal à 7/10", 7),
            ("j'ai mal 6 sur 10", 6),
            ("douleur à 4", 4),
            ("j'ai mal, 9", 9),
        ],
    )
    def test_real_scores_parse(self, utterance: str, expected: int) -> None:
        assert rules.pain_score(utterance) == expected

    @pytest.mark.parametrize(
        "utterance",
        [
            "j'ai mal au dos depuis 8 jours",
            "j'ai mal depuis 3 semaines",
            "j'ai mal au genou depuis 10 ans",
            "j'ai mal, j'ai pris 2 comprimés",
            "j'ai mal, je prends 3 cachets",
            "j'ai mal et je dors 6 heures",
        ],
    )
    def test_durations_and_doses_are_not_scores(self, utterance: str) -> None:
        assert rules.pain_score(utterance) is None

    @pytest.mark.parametrize(
        "utterance",
        [
            "j'ai pris 2 comprimés ce matin",
            "je prends 3 cachets",
            "j'ai bien dormi",
            "un peu mal",
        ],
    )
    def test_no_score_without_a_pain_context(self, utterance: str) -> None:
        assert rules.pain_score(utterance) is None


class TestSafetyRouteFailsClosed:
    """No match must never be reported as anything other than 'no red flag found'."""

    def test_benign_text_returns_none(self) -> None:
        assert rules.find_red_flag("bonjour, j'ai bien dormi") is None

    def test_rule_labels_are_unique_enough_to_act_on(self) -> None:
        labels = [label for _, label in rules.RED_FLAGS]
        assert labels
        assert all(label.strip() for label in labels)
