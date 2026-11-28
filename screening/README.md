# Screening module — data, intake rule and handoff

From an intake record to a screening decision, a participant PDF and a
machine-readable handoff for the voice / Telegram / scheduler side.

Standard library only: no virtualenv, no install. Python 3.10 or newer.

```bash
python3 -m screening run        # audit, screen, write every file to screening/out/
python3 -m screening dryrun     # the handoff contract's 23 executable examples
python3 -m unittest discover -s screening/tests -t .
```

Everything is a dry run. No Telegram message is sent and no model is called
unless you configure one.

---

## The rule

A person is enrolled (**PASS**) exactly when all three hold at submission:

1. the recorded age is **70 to 100 inclusive** (an age band counts only if the
   whole band lies inside that range),
2. participation **consent is current**,
3. the account creator **declared the patient independent**.

Anything else is **CANCEL**, at once, with a reason and its source references.

At account creation the patient or a caregiver is asked: *"Can the patient
complete their own daily check-in, using their usual accessibility aids?"*
with two choices, **Independent** and **Not independent**, and nothing
preselected. *Independent* means the patient can look after their own care
independently. A caregiver may answer for the patient.

Typed shorthand works too: `cancer independent` and `independent cancer` carry
the tag. Negation wins (`cancer not independent`, `non-independent`), and a
contradictory, uncertain or blank entry carries no tag. Try it:

```bash
python3 -m screening intake "cancer independent" --age 78 --role caregiver   # PASS
python3 -m screening intake "cancer not independent" --age 78                # CANCEL
python3 -m screening intake "independent cancer" --age 69                    # CANCEL
```

Illness and medication are descriptive only. Active cancer, diabetes,
Alzheimer's disease and everything else use the same rule; the function that
decides does not receive them. Only the account creator can set the
declaration: a diagnosis, a note, a relative's description, a conversation or
a model output cannot.

CANCEL removes the person from further analysis, the voice handoff and
scheduled messages. The intake is kept so the declaration can be corrected,
every edit is re-evaluated, and a cancellation invalidates anything pending.

## What a run produces

In `screening/out/` (git-ignored):

| file | what it is |
|---|---|
| `archive_summary.json` | what the Thryve archive can and cannot answer; counts only, no participant rows. `status: "unrun"` when the ZIP is not available |
| `screening_register.csv` / `.json` | one row per demo participant: origin, age, intake case, declaration, who declared, decision, reason, evidence, policy version, contact readiness |
| `screening_demo.pdf` | totals first (source and demo kept separate), then one page per participant. Local copy: fictional phone numbers in full |
| `screening_demo_shareable.pdf` | the same, with routing fields masked |
| `analysis_manifest.demo.json` | PASS-only |
| `analysis_manifest.archive.json` | PASS-only, and empty: an empty manifest is a successful result |
| `voice_handoff.json` | minimal handoff per PASS: pseudonym, language, time zone, check-in preferences, opaque references |
| `evening_schedule.demo.json` | the day's planned check-ins and evening messages |
| `dryrun_complete_day.json` | what a complete day would send, recorded and not sent |
| `restricted/` | the full fictional records, contact plans and medication plans the opaque references resolve to |
| `run_report.json` | counts, provider mode, files, and what did not run |

Neither PDF contains a chat ID, an invitation or a token.

Expected numbers for the supplied inputs: the archive contributes **0**
eligible participants; the ten demo profiles give **7 PASS and 3 CANCEL**; all
seven are voice-ready in simulation; a complete day schedules **7 check-ins
and 14 evening Telegram messages**.

## The two data sources, never mixed

**The Thryve archive** (`hackathon_thryve_wearable_data_1k.zip`). Pass
`--zip PATH`, or leave it in the working directory or `~/Downloads`. It is
opened read-only with `zipfile`; nothing is extracted. It holds 1,000 synthetic
people aged 20 to 69 in ten-year bands, so nobody meets the age rule. It also
has no exact age, birth date, diagnosis, prescription, check-in ability,
consent, phone number, Telegram account or temperature. A different file is
reported as a version mismatch.

A metric is read by its table and type together: type `2000` is minutes asleep
in a daily file and a sleep-state interval in an epoch file. Timestamps have no
time zone and stay that way. Behaviour-cluster names are descriptive. Nothing
in the wearable data is used to infer a diagnosis, a fever or a need for
supervision.

**The independent demo** (`DEMO-001` to `DEMO-010`). Ten fictional older
adults, generated in `screening/demo.py`, each with a full patient record, one
family member and one caregiver on Telegram, a reconciled home medicine list
and fourteen days of invented wearable readings laid out like the archive's
daily files. Phone numbers come from the French range reserved for fiction
(+33 6 39 98 xx xx) and chat references are inert. If someone supplies a
`thryve_senior_demo.json` (schema 3.0), `--demo PATH` loads it instead.

### Terms for the Thryve data

The archive may be used **within the hackathon only**. Do not pass it on,
publish it or use it for anything else, including training models outside the
hackathon. Keep the ZIP and its participant rows out of this public repository
and out of any request to an external model.

The organiser's instruction, from the archive's README and `LICENSE.txt`:

> Delete it after the hackathon.

That means the ZIP, any extracted copy, and `screening/out/archive_summary.json`.
`.gitignore` already excludes the ZIP, an extracted folder and `screening/out/`.

## Medicines

Counts are computed by code from structured orders, for one date:

- distinct active home medicines, scheduled administrations, distinct intake
  times, quantities by unit;
- two medicines at 08:00 are two administrations in one time slot; two tablets
  of one medicine at 08:00 are one administration;
- as-needed items stay out of scheduled totals; clinic-administered therapy is
  recorded separately; an explicitly empty list is zero and an unreconciled
  list is unknown;
- a missing or conflicting order is flagged for verification and left out
  until checked;
- a planned dose is never reported as taken. Only a patient report can say
  that, and an unanswered check-in establishes nothing.

Acceptance example: `DEMO-001` has metformin 500 mg at 08:00 and 18:00 and
atorvastatin 10 mg at 20:00: two medicines, three administrations, three
tablets, and at 19:00 the 20:00 dose is still upcoming.

The app displays the schedule. It sends no daytime messages.

## Retrieval and models

Structured fields and every count are code. Retrieval is used only to tie
*descriptive* facts in invented intake notes to the exact span that supports
them:

- the index holds the versioned pilot policy and the invented notes, and is
  scoped to one participant before anything is scored;
- every fact carries its document, passage, date and quoted span, and the span
  is checked character for character against the source;
- the fact schema has no field for independence, consent, age or the decision.

Provider modes (`--provider`):

| mode | behaviour |
|---|---|
| `auto` (default) | a hosted model if `HAIKU_MODEL_ID` is set and the `anthropic` package is installed; otherwise the offline fixture |
| `fixture` | canned extractions for the invented demo notes only, labelled as such in the output |
| `hosted` | Claude Haiku |
| `none` | no model: note-derived facts stay unknown |

| variable | meaning |
|---|---|
| `SCREENING_MODEL_PROVIDER` | `anthropic` (default) or `bedrock` |
| `HAIKU_MODEL_ID` | first-pass model. Default in hosted mode: `claude-haiku-5-5`, or `anthropic.claude-haiku-5-5` on Bedrock |
| `REVIEW_MODEL_ID` | optional second pass for ambiguous extractions. The team calls this credit "Monet": put its real provider model ID here. If it is a Claude model, use that Claude ID |
| `REVIEW_MODEL_PROVIDER` | provider for the second pass, if different |
| `AWS_REGION` | required for Bedrock |

With no second-pass model, ambiguous extractions stay unknown. With no model
at all, screening is unaffected: it never reads extracted facts.

Only invented, minimum necessary text is sent to a hosted model, under local
aliases. Contact destinations, credentials, transcripts, the fixture's
`case_title` labels, the test oracle and anything from the archive are never
sent, and a guard refuses a payload that contains them.

### Set up a hosted model

The `anthropic` package is the only thing to install, and only for this:

```bash
python3 -m pip install anthropic
```

Put the settings in a `.env` file at the repository root (it is git-ignored
and read automatically), or export them in your shell. With an Anthropic API
key:

```
ANTHROPIC_API_KEY=...            # your key; never commit it
HAIKU_MODEL_ID=claude-haiku-5-5
```

With the hackathon's Claude on Bedrock credit instead:

```
SCREENING_MODEL_PROVIDER=bedrock
AWS_REGION=...                   # the region from the team space
HAIKU_MODEL_ID=anthropic.claude-haiku-5-5
# plus the AWS credentials from the team space, as the AWS SDK expects them
```

Optionally, for the second pass, `REVIEW_MODEL_ID=<the real model ID>`.

Then make one real call, which sends only the four invented sentences of
DEMO-001's note:

```bash
python3 -m screening modelcheck
```

Once that prints `ok`, `python3 -m screening run` uses the hosted model by
itself. The hosted path is covered by tests with a stand-in client; it has
**not** yet been run against a live endpoint, because no key was available.

## The handoff to voice and Telegram

See [`contract/CONTRACT.md`](contract/CONTRACT.md), version
`handoff-contract/1.3.0`, with schemas and 23 executable examples.

## Telegram for real (optional)

Everything above is a dry run. To see a real message arrive on a real phone:

1. Put the bot's token in `.env` as `TELEGRAM_BOT_TOKEN=...` (from @BotFather; never commit
   it or paste it anywhere else).
2. Pair a phone with a demo contact. The command prints an invitation link; open it on that
   phone and press Start:

   ```bash
   python3 -m screening pair --participant DEMO-001 --role caregiver
   ```

3. Send. Without `--send` the same command is a dry run:

   ```bash
   python3 -m screening say "Please ask my caregiver to call me." --send
   ```

A bot can only answer a chat whose owner started it, so nobody can be messaged until they
have opened their own invitation link. Demo contacts that are not paired have inert chat
references and are refused by the sender.

**One caregiver, several patients.** Pair the same phone again for another patient
(`--participant DEMO-010 --role caregiver`). Both patients' messages then arrive in that one
chat, each starting with its patient's name. In the demo data one visiting nurse already
follows DEMO-001 and DEMO-010.

Pairing from a laptop polls Telegram. A bot that has a webhook set cannot be polled; the
command says so. Paired chat IDs are kept in `screening/out/restricted/` (git-ignored).

## Layout

```
screening/
  intake.py        declaration parsing, the rule, enrollment and edits
  demo.py          the ten fictional people and their synthetic readings
  medications.py   daily counts from structured orders
  contacts.py      Telegram onboarding, readiness, masking
  voice.py         patient speech events and what follows from them
  evening.py       the 18:30 / 19:00 routine, dedupe, retries, dry-run senders
  rag.py           local retrieval, adapters, span verification
  archive.py       read-only audit of the Thryve ZIP
  pdf.py report.py the PDF, written with the standard library
  pipeline.py      ties it together and writes the files
  contract.py      the contract's executable examples
  callbacks.py     is this sentence a request to be called, and by whom
  turn.py          one patient utterance to a reply and a callback request
  telegram.py      the real Telegram sender and pairing (off by default)
  contract/        CONTRACT.md, schemas.json, examples.json
  policy/          the versioned pilot policy
  tests/           126 tests and the test oracle
```

Not clinically reviewed. Patient-facing wording is a hackathon draft.
