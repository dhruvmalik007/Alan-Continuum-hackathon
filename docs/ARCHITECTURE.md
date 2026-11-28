# Architecture: event-driven notification at scale

The user-facing claim is "scales to hundreds of thousands of users while keeping
personal context in a local vector DB." This document is the engineering behind
that sentence, with the numbers and the event schema.

Deployment target is fixed by the organisers: **all teams share one Amazon EKS
cluster**, each team gets its own Qovery project, and **Qvory builds from your
git repo**. So this is not a cluster design — it is a service and event design
that runs inside a shared one.

---

## Where the agents actually are

"Multi-agent" is a word that means nothing until you name them. There are four
processes, and they are deliberately not a swarm:

| agent | trigger | state it owns | runs |
|---|---|---|---|
| **Turn agent** | patient speaks | none (stateless) | Modal, per request |
| **Reconcile agent** | cron, 5 min | due-date table | Qovery, one replica |
| **Notify agent** | event on the queue | delivery attempt log | Qovery, N replicas |
| **Escalation agent** | missed check-in event | escalation ladder | Qovery, one replica |

**Why not one agent doing all four:** the turn agent must be stateless and fast
(it is on the latency path of a spoken conversation); the reconcile agent must be
a singleton (two of them would double-notify). Different guarantees, so different
processes. That is the whole argument for "multi-agent" here — not autonomy, but
**failure isolation**.

**What is deliberately not an agent:** the safety gate. It is a pure function
called by the turn agent. Making it "an agent" would let it be non-deterministic,
which is the one thing it must never be.

---

## The event model

Six event types. Everything else is a log line.

```python
# The envelope every event carries.
{
  "id": "evt_01J...",           # ULID: sortable, no coordination needed
  "type": "checkin.missed",
  "at": "2026-11-28T09:31:12Z",
  "member_ref": "mem_7e039584", # the ONLY identifier that crosses
  "schema": 1,
  "payload": { ... }
}
```

| type | produced by | payload |
|---|---|---|
| `checkin.due` | Reconcile | `{due_at, day_index, total_days}` |
| `checkin.completed` | Turn agent | `{gate, duration_ms}` — **no transcript** |
| `checkin.missed` | Reconcile | `{due_at, minutes_late}` |
| `alert.urgent` | Turn agent | `{gate: "URGENT"}` — **no symptom** |
| `notify.sent` | Notify | `{channel, cadence_at_send}` |
| `notify.failed` | Notify | `{channel, reason}` |

**The rule that makes this safe:** a payload carries **references and booleans,
never clinical content**. `alert.urgent` says *that* something happened, not
*what*. The relative's message is composed by the Notify agent from a template
plus a pointer back into the app — which is why a Telegram message never contains
a symptom.

That is not a stylistic choice. A Telegram chat is a third party on a
non-certified processor; health data does not go there. Same rule as the on-device
egress gate, enforced at a different layer.

---

## The three loops

### Loop 1 — the check-in (per patient, twice daily)

```
09:30  Reconcile emits  checkin.due  ──► queue
       │
       ├─ phone is reachable: WorkManager fires the notification, patient calls
       │     └─ Turn agent emits checkin.completed
       │
       └─ no completion within grace (90 min):
             └─ Reconcile emits checkin.missed ──► notify queue
                   └─ Notify sends the relative a summary (cadence-gated)
```

**Grace is 90 minutes, not 0.** A phone in a pocket at 09:31 has not failed at
anything; reporting it would train relatives to ignore the channel.

### Loop 2 — the urgent alert (per turn)

```
patient speaks ──► Turn agent
                     │ gate says URGENT
                     ├─ reply is FIXED COPY, spoken immediately
                     └─ emits alert.urgent ──► notify queue (priority lane)
                                                 └─ Notify: every paired
                                                    relative, all at once,
                                                    ignoring their cadence
```

**Urgent bypasses the cadence, always.** A relative who chose "weekly" is
reducing noise, not safety. This is enforced by two separate consumer paths, not
a flag — a flag can be passed wrongly at a call site.

### Loop 3 — the escalation ladder (per missed alert)

```
notify.sent        → wait 10 min
no acknowledgement → resend once
still nothing      → emit escalation.unanchored → operator dashboard only
```

It stops there. **The system never calls emergency services on its own.** That is
a deliberate limit: a false positive that dispatches the 15 is a harm the product
would not survive. The patient is told to call; the relative is told to try; a
human decides.

---

## Scaling: the numbers, with their inputs

### Why state placement is the whole answer

```
phone                          cloud
─────                          ─────
symptoms, threads             mem_ref, due_at, checked_in
medications, history          delivery ledger
vectors (embeddings)          audit log
```

**There is no shared vector database.** That single decision removes the two
hardest problems at scale: no index to shard on a hot patient, and no
cross-tenant retrieval surface to leak. The vectors are on the handset because
they were never needed in the cloud.

### The write path

Per active patient per day: 2 `checkin.due`, ≤2 `checkin.completed`, ≤1
`checkin.missed`, ≤1 `notify.*`. **≈ 6 events/day.**

| users | events/day | events/sec (avg) | peak (09:30 burst, ×10) |
|---|---|---|---|
| 10 k | 60 k | 0.7 | 7 |
| 100 k | 600 k | 7 | 70 |
| 500 k | 3 M | 35 | 350 |

70 events/sec at 100 k is nothing for one consumer replica. The 09:30 burst is
real — every patient's morning slot is the same minute — which is exactly why
Reconcile **jitters each member's slot by up to 20 minutes**, deterministically
from `hash(mem_ref)`. That spreads 100 k simultaneous events into ~83/sec.

### The cost path

| item | per user/day | at 100 k users |
|---|---|---|
| Bedrock turn (Claude Haiku, ~1 k tokens) | 1 call | ~$60–120/day |
| STT (Kyutai, 1 min audio, Modal GPU) | 1 min | ~$40/day at batch pricing |
| TTS (Phonon 40M) | **0** — on the phone | $0 |
| Postgres rows | ~6 | ~600 k rows/day |

**≈ a few thousand dollars a day at 100 k, and TTS is free because it is on the
handset.** Batching non-urgent check-ins overnight drops it roughly an order of
magnitude. State these inputs when you quote the number — a bare "cheap at scale"
is the claim a judge correctly disbelieves.

### What actually breaks first

Honest answer, because this is the useful part — and the arithmetic is checked,
not asserted:

| users | events/day | avg/s | 09:30 peak (×10, no jitter) |
|---|---|---|---|
| 10 k | 60 k | 0.7 | 7/s |
| 100 k | 600 k | 6.9 | 69/s |
| 500 k | 3 M | 34.7 | 347/s |

**1. The 09:30 thundering herd — and jitter is the fix, not sharding.**

At 100 k users, 5% needing a relative notified is 5,000 messages arriving in the
same slot. Telegram allows roughly 30 messages/sec per bot, so how long that slot
is spread over decides everything:

| slot spread | rate | bots needed |
|---|---|---|
| all in one second | 5,000/s | **167** — unbuildable |
| all in one minute | 83/s | 2.8 — tight |
| **across 20 minutes** | **4.2/s** | **0.14** — one bot, comfortable |

Spread the slots deterministically from `hash(mem_ref)` and the same load is
comfortable on a single bot:

```
100 k users, 5% notifying, 20-min jitter  →  4.2 msg/sec   (one bot, fine)
500 k users, same                         → 20.8 msg/sec   (one bot, tight)
1 M users,  same                          → 41.7 msg/sec   (two bots)
```

So **bot sharding only becomes necessary around a million users**, and by then it
is 1.4 bots — a config change, not an architecture. The jitter is the load-bearing
design decision, which is the opposite of what "it breaks at Telegram" would have
you build.

**Be careful how you quote this.** "5,000 messages per second" and "5,000 messages
in the burst" differ by a factor of 60 and lead to opposite architectures. The
rate depends entirely on the window, so state the window.

**2. Postgres write amplification** on the delivery ledger — append-only and
partitioned by day. At 600 k rows/day that is one table, not a problem, until it
is; the partition is a one-line `PARTITION BY RANGE`.

**3. Reconcile becoming a bottleneck** — it is a singleton by design (two would
double-notify). Shard it by `hash(mem_ref) % N` only when one pass exceeds the
5-minute interval, which at 6 events/user/day is somewhere north of 500 k users.

Nothing here needs a new database, a queue cluster, or a second region. That is
the point of putting state on the phone.

---

## Running inside the shared EKS cluster

Constraints from `final-day-instructions.md`, and what to do about each:

| constraint | move |
|---|---|
| One cluster, all teams | stay inside your Qovery **project**; never touch cluster-scoped resources |
| Qovery deploys from git | **push to deploy**. Commit the Dockerfile and manifest; a local change is a non-change |
| $150 Bedrock budget, shared per team | Haiku for the routine turn; reserve Sonnet for complex state cards. Log token counts from hour one so you can see the burn |
| Cluster already provisioned | **do not run Terraform.** Yesterday's 403s were Qovery building a duplicate managed cluster — the permissions were the symptom, not the problem |

`deploy/` in your app should contain exactly two things: a `Dockerfile` and one
manifest. If you find yourself writing cluster configuration, you have confused
your project with the platform.

---

## What to draw on the slide

Three boxes and two arrows. Resist the urge to draw four agents and a queue —
the audience needs the *placement* argument, not the topology.

```
   phone                    Qovery project (fr)              Bedrock
 ┌─────────┐    mem_ref    ┌──────────────────┐   prompt   ┌─────────┐
 │ state   │ ────────────► │ turn  reconcile  │ ─────────► │ Claude  │
 │ vectors │               │ notify escalate  │            └─────────┘
 └─────────┘               └────────┬─────────┘
      ▲                             │
      │ Phonon TTS (local)          │ alert / summary
      │                             ▼
   the patient                 Telegram → the relative
```

Then one sentence: *"Her symptoms never leave that box on the left. That is why
this scales."*

---

## What is not built today

Be straight about it if asked:

- **The queue is a Postgres table with `SELECT … FOR UPDATE SKIP LOCKED`**, not
  Kafka. At demo volume that is correct and it is one dependency instead of three.
- **The escalation ladder is described, not implemented.** Two retries and a
  dashboard entry is an afternoon's work; the demo needs the first loop only.
- **The deterministic jitter is spec, not code.** `hash(mem_ref)` spreading each
  member's slot across 20 minutes is the design that keeps Telegram viable to
  ~500 k users on one bot; implementing it is a few lines in Reconcile and it
  should be written before any load test, not after.
- **Bot sharding does not exist, and does not need to yet.** Below ~1 M users one
  bot with jitter is sufficient (4.2 → 20.8 msg/sec). It becomes a config change
  when it becomes necessary.


## DB-01 enrollment and invitation storage

The backend now has additive migrations for these administrative records:

| Record | Storage | Invariant |
|---|---|---|
| Member preferences | `member_preferences` | Check-in time precedes the relative update |
| Intake | `intake_cases` | One current case per member; independence is declared or unknown |
| Consent | `consents` | One current consent per member and kind; withdrawals retained |
| Screening outcome | `screening_decisions` | One current PASS/CANCEL decision per member |
| Voice handoff | `voice_handoffs` | One current handoff; opaque plan references |
| Relative invitation | `telegram_invitations` | Hashed, expiring, single-use token; one outstanding per member/role |

`members.birth_date` is nullable. Intake has no clinical summary column. Profile
versioning and decision evaluation remain T6; strict handoff payload validation
and the internal reader remain T7. Existing onboarding writes do not yet populate
these enrollment tables.

`POST /v1/relatives/pair` authenticates the body member reference and issues a
24-hour invitation without contacting Telegram. It accepts the mobile request
shape and returns a start link when `TELEGRAM_BOT_USERNAME` is configured. Raw
codes and submitted names are not persisted. Atomic redemption is available to
the future webhook; chat bindings and Telegram dispatch remain T9/T10.


DB-01 T6: profile replacement atomically writes the member, intake history,
versioned consents, contacts, synthetic-only structured medicines, preferences and
current deterministic screening decision. CANCEL invalidates pending check-ins
and deliveries. Replayed idempotency keys return the first summary without
re-enrollment. Clinical medication rows require an explicit synthetic guard.


DB-01 T7: the internal service-token boundary reads only the current decision and
reference-only voice handoff. It refuses stale, cancelled or non-voice-ready
state. Profile writes supersede the previous handoff even when PASS is retained.

DB-01 T8: `scripts.seed_demo` reuses the deterministic fictional fixture for an
administrative-only cohort (10 members, 7 PASS, 3 CANCEL, 7 reference-only handoffs).
Every populated row has explicit synthetic provenance. The seed owns one atomic
transaction, preserves existing synthetic members and refuses non-synthetic
collisions. It creates no live Telegram bindings, clinical notes or wearable rows.


DB-01 T12: voice session → metadata-only event → per-recipient actions are durable.
`voice_events` never stores free speech. Clinical report rows are restricted to
`data_class=synthetic_demo` by a database constraint.


DB-01 T13: service-authenticated speech passes session binding, current enrollment
and deterministic voice rules. Only accepted routing metadata/actions enter the
transaction. A replay cannot bypass a cancellation, and notification ingestion
queues references without calling an external sender.


DB-01 T14: configured chat authenticates demo HMAC tokens against current DB PASS
rows, reads a fresh scoped handoff/contact/medication snapshot and binds a durable
voice session. There is no fixture fallback on a DB failure. Unconfigured offline
demos retain their existing traces. Conversation caches remain in memory and
Telegram bindings/dispatch stay with T9/T11; flags alone never create a binding.


DB-01 Phase E (T15–T17): retrieval state in `0007_rag_state.sql`. `policy_documents`
and `policy_passages` hold the versioned pilot policy; `intake_notes` and
`note_passages` hold the ten invented notes and cannot hold anything else, because
`intake_notes` has `CHECK (synthetic)`. `rag_runs`, `extracted_facts` and
`fact_evidence` record what a run found, with offsets into the stored passages.
`model_calls` records that a call happened (provider, model, status, error class)
and has no column that could hold a prompt or a reply. An extracted fact has no slot
for independence, consent, age or the decision, so retrieval cannot change them.
In production `screening.rag.StoreIndex` reads passages through
`app.services.rag.SqlPassageStore`, which scopes the query to one `member_ref`; the
in-memory `LocalIndex` stays for the offline fixture and the tests.


DB-01 T18/T19: every variable the API reads is listed in `.env.example` (a test enforces it,
and a blank variable counts as unset). A scripted privacy scan, `backend/tests/test_privacy_scan.py`,
runs in CI: no speech, prompt, credential or unreviewed chat identifier or free-text column in the
schema, no log call built from data, no secret-shaped string in the repository.
