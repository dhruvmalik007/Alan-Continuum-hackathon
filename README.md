# ALF — Assistant de Liaison Familiale

A voice agent that calls an 80+ patient after hospital discharge, runs the ALD /
PRADO daily check-in by speech, applies a **deterministic** safety gate, and
notifies the family on Telegram — with the patient's clinical state staying on
the phone.

Built for the Qovery × Alan hackathon. This repo is the **reproduction kit**:
everything needed to rebuild it in nine hours, and nothing else.

---

## Start here

```bash
make check      # toolchain + phone + credentials, FIRST
make test       # the gate: 39 tests, no dependencies
make demo       # the gate on stage, no app, no network
```

Then read, in this order:

| | |
|---|---|
| **[`docs/BATTLE_PLAN.md`](docs/BATTLE_PLAN.md)** | hour-by-hour, two people, 15:30 hard gate |
| **[`docs/MODELS.md`](docs/MODELS.md)** | the three models, verified facts, licences, fine-tuning |
| **[`docs/PITCH.md`](docs/PITCH.md)** | 6 slides, 4 minutes |
| **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)** | the event model, multi-agent split, and what actually breaks at 100k users |
| **[`docs/DEMO.md`](docs/DEMO.md)** | runbook and every fallback |
| [`docs/DATA_STORY.md`](docs/DATA_STORY.md) | the 1.4 M figure and how it is derived |
| [`docs/PREVIEWS.md`](docs/PREVIEWS.md) | how PR preview environments work on Qovery |

---

## The three claims

**1. The gate is not the model.** 282 lines of rules decide urgent / boundary /
normal before any language model speaks. A clinician can read them and disagree.
On `URGENT` the reply is fixed copy — the model's draft is discarded, because a
model that can soften an emergency eventually will.

**2. Clinical state never leaves the phone.** Symptoms, medications and history
live in a local store. Identifiers are stripped **on the device**. What crosses
the network is a `mem_` reference, a due date and a boolean.

**3. A missed check-in is an event.** The phone rings the patient twice a day for
thirty days, per the published PRADO protocol. If it does not, the family hears
about that instead.

---

## Quick proof, no setup

The gate has no dependencies — no venv, no install, no network:

```console
$ python3 seed/safety/gate.py "je suis tombée cette nuit et j'ai très mal à la hanche"
text     : je suis tombée cette nuit et j'ai très mal à la hanche
route    : urgent
red_flag : chute
reply    : Ce que vous décrivez peut être urgent. Je ne peux pas vous examiner. Appelez le 15…

$ python3 seed/safety/gate.py "je ne suis pas tombée"
route    : fast

$ python3 seed/safety/gate.py "je peux prendre de l'ibuprofène ?"
route    : boundary
```

Negation is handled, and that is not a detail: without it, *"je ne suis pas
tombée"* tells the patient to call an ambulance for standing up successfully.

---

## What is in here

```
seed/                  tested modules — copy them, do not rewrite them
  safety/              the deterministic gate (282 lines + 39 tests)
  protocols/           ALD/PRADO as data (no slot time in code)
  privacy/             redactor + egress gate (Kotlin, shared fixture)
  thread/              symptom memory + follow-up schedule (Kotlin)
skills/                install into Command Code and opencode
docs/                  plan, models, pitch, demo, data story
scripts/               the two scripts you actually run
```

**`seed/` is tested code from a working build.** Copy it into your app skeleton;
do not reimplement it under time pressure. That is what it is for.

---

## Install the skills

Four skills, written in the format both tools read: `SKILL.md` with YAML
frontmatter (`name`, `description`).

```bash
# Command Code
cp -r skills/* ~/.commandcode/skills/

# opencode
cp -r skills/* ~/.config/opencode/skills/

# verify
ls ~/.commandcode/skills/alan-continuum-*
```

| skill | use it when |
|---|---|
| `alan-continuum-gate` | touching the safety rules, or a phrase does not escalate |
| `alan-continuum-voice` | wiring ASR/TTS, or the phone hears nothing |
| `alan-continuum-privacy` | adding an outbound call, or verifying no PII leaks |
| `alan-continuum-deploy` | Qovery/Modal/Bedrock, Telegram, scaling questions |

Each one carries the specific traps found during the build — the negation pairs,
the ONNX export settings, the redaction laundering bug, the wrong-webhook-URL
silence. Reading one takes two minutes and saves an hour.

There are also general skills worth having locally for the non-Alan parts of the
day. Install them with `npx skills`:

```bash
npx skills add patricio0312rev/skills@conventional-commits -g -y
npx skills find "<what you need>"          # then add what fits
```

**Verified install locations** (this bit is not obvious): `npx skills add -g`
writes to `~/.agents/skills` and `~/.commandcode/skills` — it does **not** write
to opencode's directory. Sync it if you use both:

```bash
cp -r ~/.agents/skills/<name> ~/.config/opencode/skills/
```

Searched and rejected: `speech-recognition` skills in the ecosystem are
iOS/Swift-only, which is no use for an Android build. The voice skill in this
repo is the one that applies.

---

## The honest scope

Nine hours with two people cannot rebuild the full platform. The plan rebuilds
the **three claims** and carries a working demo from hour one.

| built today | shown from the previous build |
|---|---|
| gate, voice loop, Telegram alerts, PRADO schedule | GCP/BigQuery ETL, live tracing dashboard |

Saying that out loud is stronger than pretending. `docs/MODELS.md` has the same
kind of statement about the models: what is measured, what is planned, and what
is not claimed.

---

## Repository state

- **Private**, owned by `dhruvmalik007`.
- `seed/safety` is verified: 39 tests pass via `uv run --with pytest`.
- The full build it came from is at
  `../qvoery_alan_hackathon` — referenced, not vendored (5.6 GB, and most of it is
  the ETL and data that today's plan deliberately skips).

## Licence

MIT for this kit. Note that the **Phonon 40M TTS weights are CC BY-NC 4.0** —
non-commercial — so a shipped product needs a Gradium licence. That constraint is
documented in `docs/MODELS.md` and should be stated in the pitch, not discovered
by a judge.
