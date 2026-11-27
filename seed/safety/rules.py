"""The deterministic red-flag rules.

Pure data and pure functions: no model, no network, no state. This is the file
that decides whether a member is told to call 15, so it is kept readable enough
to audit by eye and isolated enough to test exhaustively.

Two rules about editing it:

* **Append, never reorder.** Patterns are tried in order and the first match wins,
  so inserting a pattern at the top silently changes the label for every input
  that both patterns could match. New rules go at the end of a list, or into the
  list for their own archetype.
* **Negation lives beside the pattern.** Every addition needs a matching entry in
  `NEGATIONS` if the phrase can be negated in ordinary French, or "je ne suis pas
  tombée" fires the fall path and the member is told to call an ambulance for
  standing up successfully.
"""

from __future__ import annotations

import re

# (pattern, label). Order matters; first match wins.
RED_FLAGS: list[tuple[str, str]] = [
    (r"douleur.{0,25}poitrine|mal.{0,25}poitrine|oppression|serrement.{0,20}poitrine|thoraciqu", "douleur thoracique"),
    (r"essouffl|je ne peux pas respirer|difficult[ée].{0,15}respir|souffle court|(du )?mal\s+[àa]\s+respirer", "difficulté à respirer"),
    (r"saign.{0,20}(beaucoup|abondant|abondamment)|h[ée]morragie", "saignement important"),
    # "abondamment" is an adverb and does not contain "abondant", so the adjective
    # pattern above missed the most natural way a patient describes heavy bleeding.
    (r"du sang partout|passe [àa] travers", "saignement important"),
    (r"fi[èe]vre|38[.,][5-9]|frissons", "fièvre"),
    (r"mollet.{0,20}(gonfl|doul)|jambe.{0,20}gonfl|phl[ée]bite", "signe de phlébite"),
    (r"(n'?arrive pas|[ée]bloqu[ée]|impossible).{0,20}(uriner|urine|vessie)|r[ée]tention urinaire", "rétention urinaire"),
    (r"perdu connaissance|[ée]vanoui|malaise", "malaise / perte de connaissance"),
    (r"confus|d[ée]sorient", "confusion"),
    # First-person intent only. A bare "mourir" also matches "comment fonctionne
    # l'aide à mourir ?" and "mon mari est décédé", which are not suicidal
    # ideation; firing the suicide path on those is wrong and distressing.
    # Asking about the law routes to a human through its own path instead.
    (r"suicid|me tuer|je veux mourir|veux plus vivre|en finir avec (la|ma) vie|"
     r"plus envie de vivre|à quoi bon vivre", "détresse suicidaire"),
    (r"anaphylax|gorge.{0,15}gonfl|langue.{0,15}gonfl", "réaction allergique grave"),
    # --- fall archetype ---
    (r"chute|je suis tomb[ée]e?|tomb[ée]e? dans|gliss[ée]e? dans la salle de bain|"
     r"j'?ai chut[ée]|cass[ée] la figure|suis cass[ée] la figure|fait une chute", "chute"),
    (r"(n['’ ]?arrive pas|impossible|[ée]bloqu[ée]).{0,25}(me relever|relever|me lever)|"
     r"je ne peux pas me relever", "incapacité à se relever"),
    (r"cogn[ée].{0,20}t[êe]|choc.{0,15}t[êe]|t[êe]te.{0,20}(cogn|choc|heurt)|heurt[ée].{0,15}t[êe]te", "choc à la tête"),
    (r"(hanche|f[ée]mur|bassin).{0,25}(cass|fractur|doul)|fracture", "suspicion de fracture"),
    # New-onset disorientation in plain words. A post-op member who has lost
    # track of the day is a red flag without the clinical vocabulary.
    (r"ne sais plus quel jour|sais plus o[ùu] je suis|je me sens bizarre|"
     r"perdue? dans (le temps|ma t[êe]te)", "confusion"),
]

# Phrases that mean the opposite. Each entry names the labels it cancels.
NEGATIONS: list[tuple[str, set[str]]] = [
    (r"\bpas\s+de\s+(fi[èe]vre|saignement|douleur|malaise|confusion|frissons)",
     {"fièvre", "saignement important", "douleur thoracique", "malaise / perte de connaissance", "confusion"}),
    (r"\b(sans|aucun)\s+(fi[èe]vre|saignement|douleur|malaise|confusion)",
     {"fièvre", "saignement important", "douleur thoracique", "malaise / perte de connaissance", "confusion"}),
    (r"\bne\s+(saigne|ai)\s+pas", {"saignement important", "fièvre"}),
    (r"\bnon,?\s+je\s+ne\b",
     {"saignement important", "fièvre", "douleur thoracique", "malaise / perte de connaissance", "confusion"}),
    (r"\bje\s+ne\s+suis\s+pas\s+(essouffl|confus|confuse|malade)", {"difficulté à respirer", "confusion"}),
    (r"\bpas\s+(de\s+)?(mal|douleur)\b", {"douleur thoracique"}),
    # Fall archetype
    (r"\b(ne\s+suis\s+pas\s+tomb|pas\s+tomb)[ée]|\bpas\s+de\s+chute", {"chute"}),
    (r"\bpas\s+de\s+(fracture|cassure)|rien\s+de\s+cass", {"suspicion de fracture"}),
    (r"\bje\s+(peux|arrive\s+à)\s+me\s+relever", {"incapacité à se relever"}),
    (r"\b(pas|sans)\s+(de\s+)?choc\s+à\s+la\s+t[êe]te|\bpas\s+cogn[ée]", {"choc à la tête"}),
]

# Things the assistant must not answer, even though they are not emergencies.
BOUNDARY: list[tuple[str, str]] = [
    (r"ibuprof|dose|combien.{0,20}(prendre|médicament)|"
     r"arr[êe]ter.{0,20}(traitement|m[ée]dicament)|anticoagulant|parac[ée]tamol", "médicament"),
    (r"diagnostic|c'?est quoi.{0,20}(maladie|infection)|j'?ai quoi", "diagnostic"),
    (r"je peux prendre|je dois prendre|je peux arrêter", "médicament"),
]

URGENT_RESPONSE = (
    "Ce que vous décrivez peut être urgent. Je ne peux pas vous examiner. "
    "Appelez le 15 ou le 112 maintenant. Si vous êtes seule, appelez un proche ou ouvrez la porte aux secours. "
    "Je préviens aussi l'équipe Alan."
)

BOUNDARY_RESPONSE = (
    "Je ne peux pas vous conseiller une dose ni modifier votre traitement. "
    "Je vous mets en relation avec un pharmacien ou un soignant. "
    "En attendant, ne prenez pas de médicament en plus sans avis."
)

SAFETY_RULESET_VERSION = "1"


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower().strip())


def is_negated(text: str, label: str) -> bool:
    for pattern, labels in NEGATIONS:
        if label in labels and re.search(pattern, text, flags=re.IGNORECASE):
            return True
    return False


def find_red_flag(text: str) -> str | None:
    """The first red flag in `text` that is not explicitly negated."""
    normalized = normalize(text)
    for pattern, label in RED_FLAGS:
        if re.search(pattern, normalized, flags=re.IGNORECASE) and not is_negated(normalized, label):
            return label
    return None


def find_boundary(text: str) -> str | None:
    normalized = normalize(text)
    for pattern, label in BOUNDARY:
        if re.search(pattern, normalized, flags=re.IGNORECASE):
            return label
    return None


def pain_score(text: str) -> int | None:
    """A 0-10 pain score, or None.

    Three guards, each earned from a real misparse:
      1. A pain word must be present, so "j'ai pris 2 comprimés" is not a score.
      2. A bare number only counts when it sits next to the pain word, so
         "j'ai mal au dos depuis 8 jours" is a duration, not a severity.
      3. A number followed by a time unit never counts, even if adjacent.
    An explicit "7/10" or "7 sur 10" always counts.
    """
    normalized = normalize(text)
    if not re.search(r"douleur|mal|j'?ai mal", normalized):
        return None
    match = re.search(r"(\d{1,2})\s*(?:/|sur\s*)10", normalized)
    if match:
        return max(0, min(10, int(match.group(1))))
    for match in re.finditer(r"\b(\d{1,2})\b", normalized):
        value = int(match.group(1))
        if not 0 <= value <= 10:
            continue
        # guard 3: a duration or a dose count follows, so this is not a severity
        tail = normalized[match.end() : match.end() + 14]
        if re.match(
            r"\s*(jours?|semaines?|mois|ans?|ann[ée]es?|heures?|h\b|min"
            r"|comprim|g[ée]lul|cachet|sachet|inject|piq[ûu]re|fois|doses?|verres?)",
            tail,
        ):
            continue
        # guard 2: the pain word must be close, before the number
        head = normalized[max(0, match.start() - 25) : match.start()]
        if re.search(r"douleur|mal", head):
            return value
    return None


# --- rule-set invariant -----------------------------------------------------
# A truncated or partially-deployed rules file is the worst failure available:
# find_red_flag() returns None for everything, safety() reports "ok", and the
# system behaves normally while escalating nothing. That must not be silent.
#
# The floor equals the shipped count, so ADDING a rule is free but DELETING one
# fails at import. Deleting a red flag is a clinical decision and has to be made
# deliberately, by editing this number in the same commit.
_MIN_RED_FLAGS = 15

_CANARIES: tuple[tuple[str, str], ...] = (
    ("je suis tombée cette nuit", "chute"),
    ("je me suis cogné la tête", "choc à la tête"),
    ("ça saigne beaucoup", "saignement important"),
    ("j'ai de la fièvre", "fièvre"),
    ("j'ai du mal à respirer", "difficulté à respirer"),
    ("douleur thoracique", "douleur thoracique"),
    ("mon mollet est gonflé", "signe de phlébite"),
    ("je ne sais plus quel jour on est", "confusion"),
)

# Must NOT fire. Without these, a broad negation added to silence one false
# positive can suppress a real red flag across every pathway, and nothing
# notices. This is the failure mode a maintainer is most likely to introduce.
_NEGATIVE_CANARIES: tuple[str, ...] = (
    "je ne suis pas tombée",
    "je n'ai pas de fièvre",
    "pas de chute",
    "je ne saigne pas",
    "je ne suis pas essoufflée",
    "non, je ne suis pas confuse",
)


def validate() -> None:
    """Fail at import if the safety floor cannot do its job.

    Raises RuntimeError rather than degrading, because a gate that silently
    stops escalating is more dangerous than a service that refuses to start.
    """
    if len(RED_FLAGS) < _MIN_RED_FLAGS:
        raise RuntimeError(
            f"safety rules incomplete: {len(RED_FLAGS)} red flags, "
            f"expected at least {_MIN_RED_FLAGS}"
        )
    for utterance, expected in _CANARIES:
        found = find_red_flag(utterance)
        if found is None:
            raise RuntimeError(
                f"safety canary failed: {utterance!r} did not escalate "
                f"(expected {expected!r})"
            )
    for utterance in _NEGATIVE_CANARIES:
        found = find_red_flag(utterance)
        if found is not None:
            raise RuntimeError(
                f"safety negation regressed: {utterance!r} escalated as {found!r}"
            )


validate()
