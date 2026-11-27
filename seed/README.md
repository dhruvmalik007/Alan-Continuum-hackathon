# seed/ — tested modules, copy them

These are **not a library to depend on.** They are files from a working build,
with their tests, meant to be copied into your app skeleton. Rewriting them under
time pressure is how the safety gate acquires a bug at 15:00.

```bash
cp seed/safety/*.py        your-app/safety/
cp seed/protocols/*.json   your-app/assets/
cp seed/privacy/*.kt       your-app/.../subsystem/privacy/
cp seed/thread/*.kt        your-app/.../subsystem/memory/
```

`seed/thread/Models.kt` carries the four types the Kotlin modules depend on
(`ThreadStatus`, `ThreadView`, `SignalView`, `FollowUpState`). Field lists are
verified identical to the working build; without it the seed does not compile.

## What each one is, and the one thing that must not break

### `safety/` — the deterministic gate

| file | |
|---|---|
| `rules.py` | 282 lines: red flags, negation pairs, boundaries, canaries |
| `gate.py` | 34 lines of dispatch. Self-contained: **no pydantic, no project imports** |
| `test_rules.py` | 39 tests |

```bash
python3 gate.py "je suis tombée cette nuit"    # route: urgent, red_flag: chute
python3 gate.py "je ne suis pas tombée"         # route: fast
uv run --with pytest python -m pytest test_rules.py -q
```

**Must not break:** negation. Without the pairs, *"je ne suis pas tombée"* fires
the fall path and the patient is told to call an ambulance for standing up
successfully.

### `protocols/ald_prado.v1.json` — the follow-up plan as data

J+1→J+30, twice daily at **09:30 and 18:30**, GP at J+7, nurse weekly, reference
weight 68.0 kg, and the four EPOF signals.

**Must not break:** no slot time may appear in Kotlin or Python source. If you
find yourself typing `09:30` in code, the protocol has leaked.

### `privacy/` — redaction and the egress gate

`Redactor.kt`, `EgressGate.kt`, and `redaction_cases.json` — the fixture that
**both** the Kotlin and the Rust test read, so a divergence fails whichever side
is wrong.

**Must not break:** `EgressGate` must classify the **original** text, not the
redacted text. Classifying the scrubbed string lets redaction launder a payload
into a permitted class — the bug this file documents.

**Inflection trap:** `tombé` does not match `tombée`, `seul` not `seule`,
`fatigué` not `fatiguée`. The patients are overwhelmingly women, so the masculine
singular alone silently drops the common case. Keys are stems.

### `thread/` — symptom memory and the schedule

`ThreadStore.kt` (symptom threads, local only), `FollowUpSchedule.kt` (pure
calendar arithmetic over the protocol), `Signals.kt` (EPOF evaluation).

**Must not break:** a thread closes **only** on an explicit patient action. Never
infer it from silence — a thread closed by the system drops a real problem out of
context while the patient still has it.

## Test counts, as shipped

Counted from the files (`grep -c '@Test'`, and pytest's own report), not estimated:

```
seed/safety    39 tests   test_rules.py — 12 test functions, parametrised to 39 cases
                          run: uv run --with pytest python -m pytest test_rules.py -q
seed/privacy   16 tests   RedactorParityTest 4 + EgressGateTest 12
seed/thread    47 tests   FollowUpScheduleTest 14 + SignalsTest 12 + ThreadStoreTest 21
```

The Kotlin suites need the Android tree; `make test-kotlin` runs them if
`moshi-lite/android` is present. The Python suite needs nothing at all — no venv,
no install, no network.
