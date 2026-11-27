---
name: alan-continuum-privacy
description: |
  On-device privacy for Alan Continuum: the Kotlin redactor, the egress gate with destination
  trust levels, and the shared parity fixture that keeps the port faithful to the Rust
  original. Use when adding an outbound call, handling patient identifiers, or verifying that
  no PII reaches the server. Covers the laundering bug, the mem_ reference rule, and what
  belongs on the device versus the cloud. Trigger phrases: redaction, redactor, egress gate,
  PII, pseudonymous, mem_ reference, privacy, what leaves the phone, parity fixture.
license: MIT
---

# Local privacy: redact before it leaves

The rule, in one line: **clinical state stays on the phone; the cloud gets a
`mem_` reference and structured facts, never symptoms.**

## The two classes, and why the distinction matters

| class | example | to our own zone | to a third party | to a relative |
|---|---|---|---|---|
| identifier | name, phone, email, date, postcode | **removed** | removed → refused | removed |
| clinical | « j'ai mal à la hanche » | **allowed** | refused | refused |
| `mem_` ref | `mem_7e039584` | **kept** | kept | replaced |

The `OwnedZone` tier is a deliberate departure from the Rust original, which
refused *all* clinical text to compute. That is right for Modal (not
HDS-certified) and wrong for our own GCP deployment in France: refusing every
symptom would leave the agent unable to hear what is wrong with the patient.

**`mem_<hex>` is preserved everywhere.** It is the pseudonymity anchor — the
reference is what lets the cloud correlate sessions without knowing the person.
Redacting it would break the product and buy nothing.

## The bug that made this necessary

The first version of the gate classified the **already-redacted** text:

```
input      "appelez Jeanne au 0610678758"
redacted   "appelez [nom] au [téléphone]"
classify   no identifier, no clinical term  →  Synthetic  →  ALLOWED to compute
```

Redaction *laundered* the payload into a permitted class. Identifiers were gone,
but a heuristic that needed correcting is not one to trust with the next
sentence.

**Fix:** classify the **original** text, and treat any redaction finding as
independent evidence — if the redactor found something, refuse. Test:
`redactionDoesNotLaunderAPayloadIntoAPermittedClass`.

If you touch `review()`, that test must stay green.

## The parity fixture — read this before changing the redactor

`seed/privacy/redaction_cases.json` is read by **both** the Kotlin test and the
Rust test. A divergence fails whichever side is wrong. That shared file is what
makes "the Kotlin port is faithful" a measured claim instead of a comment.

It has already earned its keep: it caught `+33 6 10 67 87 58` →
**`+[téléphone]`**. The leading `+` is part of the number, and the original Rust
unit test only asserted the digits were gone — so it passed while emitting a
partial identifier.

**When you add a redaction kind, add a fixture case in the same commit.** A kind
with no fixture is a kind the Kotlin port is not held to.

## Redactor rules

| kind | shape | placeholder |
|---|---|---|
| phone | ≥ 10 digits, separators allowed, leading `+` included | `[téléphone]` |
| email | `local@domain.tld` | `[courriel]` |
| date | `dd/mm/yyyy`, `dd.mm.yyyy`, `dd-mm-yyyy` | `[date]` |
| postal | bare 5 digits | `[code postal]` |
| name | from the profile, longest-first, whole-word, case-insensitive | `[nom]` |

A separator only counts if a digit follows it. That single condition is what
lets `06 10 67 87 58` read as one run while `12 mars` and `en 2026 nous` do not.

Names cannot be found by a scanner — so the redactor is **told** them. Set
`lastKnownName` at sign-in from the profile, or the patient's own name sails
through.

## The hidden `redact-into-feminine` trap

French inflection defeats naive keyword lists. All of these were real misses:

| key | misses |
|---|---|
| `tombé` | `tombée`, `tombés`, `tombées` |
| `fatigué` | `fatiguée` |
| `seul` | `seule`, `seuls` |
| `oublié` | `oubliée` |

The patients this is built for are **overwhelmingly women**, so matching the
masculine singular alone silently drops the common case. Use stems (`tomb`,
`fatigu`, `oubli`), and test every form.

## Verifying it on the wire

Inspection is not verification. Capture the actual outbound body:

```bash
adb logcat -s AgentRepository | grep -E '\[nom\]|\[téléphone\]|\[date\]'
```

If a live turn's payload contains the patient's name or a 10-digit run, the
redaction is not wired into the path — regardless of what the unit tests say.

## What is deliberately not local

**On-device PDF extraction.** `PdfRenderer` exposes no text layer below API 35;
`pdfbox-android` is ~16 MB against a 60–70 MB total budget. Document upload keeps
server-side extraction.

Justification: the **high-frequency** path — every utterance — is redacted
locally, and that is where the volume and the risk are. A discharge summary
uploaded once is a different risk profile from a conversation.

## For the deck

"What leaves the phone" is a slide, not a footnote. Yesterday's live dashboard
rendered it as a real payload from the running system:

```
member_ref · due_at · checked_in · day_index · total_days
```

Five fields. No symptom, no mood, no name. That screenshot is stronger than any
promise about encryption.
