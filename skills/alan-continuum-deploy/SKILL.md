---
name: alan-continuum-deploy
description: |
  Deploying Alan Continuum on Qovery + Amazon EKS with Modal for GPU work and Bedrock for the
  turn. Use when wiring the cluster, choosing what runs where, setting up the Telegram channel,
  or answering "how does this scale to 100k users". Covers the CPU/GPU split, the event-driven
  notification path, the cost model, and the deploy traps found yesterday. Trigger phrases:
  Qovery, EKS, deploy, Modal, Bedrock, scaling, notification architecture, event driven,
  webhook, cold start, cost.
license: MIT
---

# Deployment: what runs where, and why

## The split, and the one sentence that justifies it

```
phone          Qovery / EKS (France)            Bedrock (Claude)
─────          ────────────────────             ────────────────
Phonon TTS     turn endpoint                    the reply, bounded
local memory   mem_ refs, due dates, audit
redaction      Telegram fan-out
```

**TTS must be local because latency is audible; STT and reasoning can be remote
because the patient has paused.** Everything else follows from that.

Modal hosts the GPU (STT). Qovery hosts CPU and infrastructure. This is not a
workaround — measured yesterday: `nvidia-l4` is **not offered in `europe-west9`**
(Europe availability is west1/2/3/4/6 only), so a French-certified zone for GPU
was physically unavailable. The split is the correct read of the constraint.

## Scaling to 100k users: the honest architecture

The claim only holds because of one decision — **state is per-phone.**

```
phone (state + vectors)
   │  mem_ ref + utterance (redacted)
   ▼
Qovery / EKS ──► Bedrock (Claude Sonnet/Haiku)
   │
   ├──► Telegram   (urgent, and frequency-gated summaries)
   └──► Postgres   (mem_, due_at, checked_in, audit)
```

Consequences worth saying on a slide:

- **There is no shared vector database to scale**, because the vectors are on the
  handset. That removes the hardest scaling problem *and* the hardest
  cross-tenant leak problem in one decision.
- **The cloud holds references, not records.** What scales is rows of
  `{mem_ref, due_at, checked_in}` — trivially shardable, and legally far simpler
  than scaling a health-data store.
- **Notifications are events, not a cron scan.** A missed check-in is a row that
  crossed its grace window; one consumer drains it. No per-user polling.

### The cost number, with its inputs

Per user per day: one Bedrock turn (~1k tokens) + one STT minute + zero GPU for
TTS. At 100k users that is **a few thousand dollars a day on demand**, and it
drops roughly an order of magnitude if non-urgent check-ins batch overnight.

**State the inputs.** A bare "cheap at scale" is the kind of claim a judge
correctly disbelieves.

## The Telegram traps (all four were real)

1. **A bot cannot message a phone number or an `@handle`.** There is no
   username→chat lookup in the Bot API; `sendMessage` accepts
   `@channelusername` only for *public channels*. So "register by handle" creates
   the pairing and the binding completes **when that account sends `/start`**.
   Say so in the UI instead of promising an instant message.

2. **The webhook must *send* its reply.** The original built a `reply` string,
   returned it as JSON, and dropped it. From the phone that is a dead bot: the
   user writes `/start`, sees ✓✓, and gets silence. **Every branch must send**,
   and `_try_send` must record `last_send_error` rather than swallowing it.

3. **`getUpdates` returns 0 while a webhook is set.** That is not an empty queue
   — Telegram forbids both at once (HTTP 409). Do not debug an empty
   `getUpdates` as if it meant no messages arrived.

4. **The webhook URL is two facts from different places.** The function name
   (`api-eu`) and the routing region Modal inserts (`eu-west`).

   ```
   registered ...continuum-agent-api.us-east.modal.run   → 404
   live       ...continuum-agent-api-eu.eu-west.modal.run → 200
   ```

   A wrong URL fails **silently**: nothing is delivered and no error surfaces
   where you would look. `scripts/set_telegram_webhook.py` verifies `/health`
   before registering, so a wrong URL fails loudly.

## Modal cold starts

`scaledown_window=180` means a container survives 3 minutes idle. Consequences:

- **Warm it before you present.** `curl $URL/health` at 16:45.
- **A deploy does not replace warm containers immediately.** Yesterday two
  redeploys were served by the old image, and the traceback line numbers were
  identical, which made it look like the fix had not applied. Bump an env tag
  (e.g. `BUILD`) to force a real rebuild, and verify with a route that returns
  the tag.

## Deploy traps

| trap | fix |
|---|---|
| `no match for platform in manifest` | build with `--platform linux/amd64`; Apple Silicon produces arm64 |
| `Permission 'compute.networks.create' denied` | **stop** — Qovery is building a *duplicate* managed cluster. BYOK needs `"kubernetes": "SELF_MANAGED"` |
| Dataform has no `eu` multi-region | repository in a single region; it is only a code host |
| `gcloud storage cp <https-url>` | parses any remote URL as Azure → fails. Pipe instead: `curl … \| gcloud storage cp - gs://…` |
| a truncated pipe exits 0 | **verify size after every transfer**; 202 MB of 2.5 GB looked like success |

## What to put on the cluster vs leave off, for one day

Reuse yesterday rather than redeploying:

- **Dashboard:** `http://34.155.198.166` — already public, already tracing.
- **Agent:** Modal, already deployed.
- **Cluster:** only needed if you demo live tracing. If the day is tight, show
  the screenshot and spend the time on the voice loop.

The nine-hour plan deliberately does **not** rebuild the GCP/BigQuery ETL. Show
it from yesterday as evidence the full platform exists; rebuilding it is the
single most likely way to miss the 15:30 gate.
