"""Is this utterance a request to be called back, and by whom?

Reads the whole utterance, not a keyword. The same words can be a request
("Could my daughter call me?"), a refusal ("Don't call my daughter"), a report
("My caregiver called yesterday"), a question about the feature ("What happens
if I ask you to call my daughter?") or someone else's words ("My daughter said,
'Call my caregiver.'"). Only the first kind may lead to a message.

This module only reads language. It knows no patient, no contact and no
destination: it returns the words the patient used for a recipient
("daughter", "caregiver", "both"), and the server decides whether those words
match an authorized contact. Nothing in the text can name a destination.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Words for a recipient -> the canonical term used downstream.
_CANON = {
    "family member": "family", "family": "family", "relative": "family", "relatives": "family",
    "caregiver": "caregiver", "carer": "caregiver",
    "nurse": "nurse", "aide": "aide", "helper": "aide",
    "both of them": "both", "the two of them": "both", "all of them": "both",
    "both": "both", "everyone": "both", "everybody": "both",
    "neighbor": "neighbour",
}
for _word in (
    "daughter", "son", "wife", "husband", "sister", "brother", "granddaughter", "grandson",
    "grandchild", "niece", "nephew", "mother", "father", "partner", "neighbour", "friend",
):
    _CANON[_word] = _word
_TERM = "(?:" + "|".join(sorted((re.escape(w) for w in _CANON), key=len, reverse=True)) + ")"
_TERMS = re.compile(rf"\b{_TERM}\b")

_SENTENCES = re.compile(r"(?<=[.!?])\s+")
_DELIMITER = re.compile(r"[,;]|\s+but\s+|\s+instead\b(?!\s+of)")
_CONTACT_VERB = re.compile(r"\b(?:call|ring|phone|telephone|contact|message|bother|disturb|ask|tell|notify)\b")
_CALL_CONTEXT = re.compile(r"\b(?:call|ring|phone|telephone|contact)\b")

_CALL_ME = re.compile(
    r"\b(?:call|ring|phone|telephone|contact|reach)\s+me\b|\bgive me a (?:call|ring)\b"
    r"|\bget in touch with me\b|\bcall back\b|\b(?:need|want|like|have) a call\b"
)
_CALL_ROLE = re.compile(
    rf"\b(?:call|ring|phone|telephone|contact|message|reach|notify|text)\s+"
    rf"(?:my\s+|the\s+|your\s+)?(?:\w+\s+){{0,2}}?{_TERM}\b"
)
_ASK_ROLE = re.compile(rf"\b(?:ask|tell|have|get)\s+(?:my\s+|the\s+)?(?:\w+\s+){{0,2}}?{_TERM}\b")

# "Don't ...", "no need to ...": an instruction not to. Runs to the next delimiter.
_REFUSAL = re.compile(
    r"\b(?:don't|dont|do not|no need to|needn't|shouldn't|should not|stop|cancel|never mind)\b"
    r"|(?<!why )\bnot\b"
)
# "..., not my daughter", "instead of my daughter": excludes just that person.
_EXCEPT = re.compile(
    rf"(?:(?<!why )\bnot|\binstead of|\brather than|\bexcept(?: for)?)\s+(?:my\s+|the\s+)?{_TERM}\b"
)
# Statements about what other people did, do or will do.
_DID_NOT = re.compile(
    r"\b(?:didn't|did not|hasn't|has not|haven't|have not|doesn't|does not|won't|will not|never)\b"
    r"[^,;]{0,30}\b(?:call|calls|called|ring|rings|rang|phone|phones|phoned|contact|contacts|answer|answers)\b"
)
_PAST = re.compile(r"\b(?:called|rang|phoned|telephoned|contacted|messaged)\b")
_HABIT = re.compile(
    rf"\b(?:{_TERM}|she|he|they)\s+(?:will|is going to|are going to|usually|always|often|sometimes|normally)\b"
    r"|\b(?:she|he|they)'ll\b|\b(?:calls|rings|phones)\b"
)
_FUTURE_QUESTION = re.compile(
    rf"^\W*(?:will|is|are|does|do)\s+(?:my\s+|the\s+)?(?:\w+\s+){{0,2}}?{_TERM}\b[^?]*"
    r"\b(?:call|ring|phone)(?:ing)?\s+me\b"
)
_REPORTING = re.compile(
    r"\b(?:said|says|say|told (?:me|him|her|them|us)|tells me|asked (?:me|him|her|them)|keeps? saying"
    r"|was saying|mentioned|suggested|suggests|thinks?)\b"
)
_QUOTED = re.compile(r"\"[^\"]+\"|“[^”]+”|«[^»]+»")
_HYPOTHETICAL = re.compile(
    r"\bwhat (?:happens|would happen|will happen)\b|\bwhat if\b|\bhow does (?:it|that|this) work\b"
    r"|\bif i (?:ask|asked|say|said|tell|told)\b|\bare you able to\b|\bis it possible\b"
    r"|\bwould you be able to\b|\bcan you explain\b|\bsuppose\b|\bhypothetically\b"
)


@dataclass(frozen=True)
class CallbackParse:
    kind: str                 # request, unspecified_request, ambiguous_request, negation,
                              # hypothetical, quoted, report, none
    requested: tuple = ()     # recipient words the patient asked for
    excluded: tuple = ()      # recipient words the patient ruled out
    quoted: tuple = ()        # recipient words that appear only in someone else's words
    mentioned: tuple = ()     # every recipient word in the patient's own words, in order
    supporting: str = ""      # the sentence(s) the reading rests on, as spoken


def _terms(text: str) -> list[str]:
    out = []
    for match in _TERMS.finditer(text):
        term = _CANON[match.group(0)]
        if term not in out:
            out.append(term)
    return out


def _blank(text: str, spans) -> str:
    chars = list(text)
    for start, end in spans:
        for i in range(start, min(end, len(chars))):
            chars[i] = " "
    return "".join(chars)


def _until_delimiter(text: str, start: int) -> int:
    match = _DELIMITER.search(text, start)
    return match.start() if match else len(text)


def _plain(sentence: str, call_context: bool) -> dict:
    """Read one stretch of the patient's own words (lower case)."""
    out = {"request": False, "requested": [], "excluded": [], "negation": False,
           "report": False, "ambiguous": False}
    if _FUTURE_QUESTION.search(sentence):
        out["ambiguous"] = True
        return out

    spans = []
    for match in _EXCEPT.finditer(sentence):
        spans.append((match.start(), match.end()))
        out["excluded"] += _terms(match.group(0))
    work = _blank(sentence, spans)
    refused = []
    for match in _REFUSAL.finditer(work):
        end = _until_delimiter(work, match.end())
        stretch = work[match.start():end]
        if _CONTACT_VERB.search(stretch) or _TERMS.search(stretch):
            refused.append((match.start(), end))
            out["negation"] = True
            out["excluded"] += _terms(stretch)
    work = _blank(work, refused)

    statements = []
    for pattern in (_DID_NOT, _HABIT):
        for match in pattern.finditer(work):
            statements.append((match.start(), _until_delimiter(work, match.end())))
    if statements or _PAST.search(work):
        out["report"] = True
    work = _blank(work, statements)

    asked = bool(_ASK_ROLE.search(work)) and (call_context or "instead" in sentence)
    if _CALL_ME.search(work) or _CALL_ROLE.search(work) or asked:
        out["request"] = True
        out["requested"] = _terms(work)
    return out


def parse(text: str | None) -> CallbackParse:
    """Read a whole utterance. Pure: no patient, no contact, no state."""
    clean = re.sub(r"\s+", " ", (text or "").replace("’", "'").replace("‘", "'")).strip()
    if not clean:
        return CallbackParse("none")
    low = clean.lower()
    if _HYPOTHETICAL.search(low):
        return CallbackParse("hypothetical", mentioned=tuple(_terms(low)), supporting=clean)

    call_context = bool(_CALL_CONTEXT.search(low))
    requested, excluded, quoted, mentioned, support = [], [], [], [], []
    flags = {"request": False, "negation": False, "report": False, "ambiguous": False, "quoted": False}

    for sentence in _SENTENCES.split(clean):
        own = sentence.lower()
        others = []                       # words that belong to someone else
        for match in _QUOTED.finditer(own):
            others.append(match.group(0))
        own = _blank(own, [m.span() for m in _QUOTED.finditer(own)])
        reporting = _REPORTING.search(own)
        if reporting:
            others.append(own[reporting.end():])
            own = own[:reporting.start()]
            flags["report"] = True

        result = _plain(own, call_context)
        mentioned += [t for t in _terms(own) if t not in mentioned]
        for key in ("request", "negation", "report", "ambiguous"):
            flags[key] = flags[key] or result[key]
        requested += [t for t in result["requested"] if t not in requested]
        excluded += [t for t in result["excluded"] if t not in excluded]
        relevant = result["request"] or result["negation"] or result["ambiguous"]

        for words in others:
            inner = _plain(words, True)
            if inner["request"] or _CALL_ROLE.search(words) or _ASK_ROLE.search(words):
                flags["quoted"] = True
                quoted += [t for t in _terms(words) if t not in quoted]
                relevant = True
        if relevant:
            support.append(sentence)

    requested = [t for t in requested if t not in excluded]
    if flags["request"]:
        kind = "request" if requested else "unspecified_request"
    elif flags["ambiguous"]:
        kind = "ambiguous_request"
    elif flags["negation"]:
        kind = "negation"
    elif flags["quoted"]:
        kind = "quoted"
    elif flags["report"]:
        kind = "report"
    else:
        kind = "none"
    return CallbackParse(
        kind, tuple(requested), tuple(excluded), tuple(quoted), tuple(mentioned), " ".join(support)
    )
