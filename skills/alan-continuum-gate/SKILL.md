---
name: alan-continuum-gate
description: |
  The deterministic safety gate for Alan Continuum. Use when implementing, extending,
  debugging or demoing the red-flag rules that decide urgent / boundary / normal before any
  language model speaks. Covers the rule file's append-never-reorder invariant, negation
  pairs, the rule-set floor, and the canary tests that fail at import. Trigger phrases:
  safety gate, red flag, urgence, chute, douleur thoracique, negation, canary,
  gate before the model, escalation rules.
license: MIT
---

# The deterministic gate

The gate decides urgency **before** any model is involved. Its verdict is final.
This is the product's central safety claim, so the rules are plain data and the
dispatch is ~34 lines — readable by a clinician, testable exhaustively.

**Read this before editing `rules.py`.**

## Run it

```bash
python3 seed/safety/gate.py "je suis tombée cette nuit"     # route: urgent, red_flag: chute
python3 seed/safety/gate.py "je ne suis pas tombée"          # route: fast   (negation works)
make test-safety                                            # 39 tests, no deps
```

## The four invariants that break the gate if violated

### 1. Append, never reorder

`RED_FLAGS` is an ordered list and **first match wins**. Inserting a pattern at
the top silently changes the label for every input the old first pattern also
matched. A new rule goes at the end of its own archetype block, or in a new
block.

### 2. Every pattern needs a negation pair

If a phrase can be negated in ordinary French, it needs an entry in `NEGATIONS`
that names the labels it cancels. Without one, *"je ne suis pas tombée"* fires
the fall path and the patient is told to call an ambulance for standing up
successfully. That is not a hypothetical — it is the failure the pairs exist to
prevent.

### 3. The rule-set floor

`_MIN_RED_FLAGS = 15` in `rules.py`. Adding a rule is free; **deleting one fails
at import**. Deleting a red flag is a clinical decision, so it needs a
deliberate edit to that number in the same commit.

Why it exists: a truncated rules file is the worst available failure.
`find_red_flag()` returns `None` for everything, the gate reports "ok", and the
system behaves normally while escalating nothing.

### 4. Canaries run at import

`_CANARIES` must escalate; `_NEGATIVE_CANARIES` must not. Both run on
`import rules`, not behind an opt-in call. A gate that silently stops escalating
is more dangerous than a service that refuses to start, so `validate()` raises
`RuntimeError`.

## Checking your change by hand

Three commands that catch almost every mistake:

```bash
# 1. does it still fire?
python3 seed/safety/gate.py "<the phrase you added a rule for>"

# 2. did you break negation?
python3 seed/safety/gate.py "je ne <your verb> pas"

# 3. is the floor intact?
make test-safety
```

## When a patient phrase does not escalate

This is the gate's real cost: it is lexical, so it misses paraphrase. Measured
gap from yesterday — *« je me suis retrouvée par terre »* did not match, while
*« je suis tombée »* did.

The answer is **more patterns, not a model.** The failure mode of a missing rule
is visible and fixable; the failure mode of a model that mislabels is neither.
Add the paraphrase to the archetype block, add its negation pair, add a canary.

## What the gate must never do

- **Never let the model produce the urgent reply.** `reply_for()` returns
  `URGENT_RESPONSE`, fixed copy, and *ignores* any model draft. A model that can
  soften an emergency will eventually soften one.
- **Never store a second urgency field.** `is_emergency` is derived from `route`.
  Two fields can disagree; one cannot.
- **Never treat boundary as urgent.** Medication questions route to a human, not
  the 15. Waking a daughter at 3 a.m. for "can I take ibuprofen" trains her to
  ignore the channel.

## Scoring, for the deck

The gate is not "AI safety". It is **auditable escalation**: a rule set a
pharmacist can read in ten minutes and disagree with. That is a regulatory
argument, and it is the one that matters in health.
