# Battle plan — Saturday 28 November 2026, 09:00 → 18:00

Two people. Hard product-complete gate at **15:30**. Everything after that is
pitch, rehearsal and slack — never new features.

> **The date.** `final-day-instructions.md` says "Saturday at 9:00" and this repo
> was asked for "tomorrow, 20th November". Tomorrow is **Saturday 28 November
> 2026**. The 20th was a week ago. Confirm the date with the organisers before
> relying on it; every clock below is relative to "09:00 on the day" either way.

---

## What we are building, in one sentence

**ALF — Assistant de Liaison Familiale**: a voice agent that calls an 80+
patient after hospital discharge, conducts the ALD/PRADO daily check-in by
speech, applies a deterministic safety gate, and notifies the family on
Telegram — with the patient's clinical state staying on the phone.

Not a chatbot. The three claims that make it a product:

1. **The gate is not the model.** A deterministic rule set decides
   urgent / boundary / normal before any language model speaks. Rules can be
   read and audited by a clinician; a model cannot.
2. **Clinical state never leaves the device.** Symptoms, medications and history
   live in a local store. What crosses the network is a `mem_` reference and a
   boolean.
3. **A missed check-in is an event.** The phone rings the patient; if it does
   not, the family hears about it. That is the difference between a reminder app
   and a safety net.

---

## What the organisers actually give you

From `final-day-instructions.md`. Each of these changes the plan:

| given | consequence for today |
|---|---|
| **Team space** at `hackathon2026.qovery.com`, invite at 9:00 | Do this tonight: accept the invite and run the setup commands *before* 09:00. |
| **$150 of Claude on Bedrock**, key in the team space, works in Claude Code | The turn is paid for. No API-key hunting, no subscription needed. |
| **Embeddings: Amazon Titan** | Available — but the design keeps vectors on the phone. See the note below. |
| **All teams share one Amazon EKS cluster**; each team gets its own project | **Do not provision a cluster.** Yesterday's Terraform 403s were Qovery building a *duplicate* managed cluster. Your project already sits on shared infrastructure. |
| **Code in GitHub / GitLab / Bitbucket; Qovery deploys from there** | **This repo is the deploy artifact**, not just docs. See "The deploy path". |
| **Thryve dataset at kickoff**, Daniel and John on site all day | Two engineers who know the wearable data are in the room. Ask them whether anyone has weight data — that is PRADO's `P` signal, and the synthetic set has none. |
| Claude Sonnet **and** Haiku, both vision-capable | Haiku for the cheap turn, Sonnet when the state card is complex. A photographed prescription becomes a legitimate stretch goal. |

### The deploy path is not what yesterday used

Yesterday built an image and applied a manifest:

```
docker buildx build --push → Artifact Registry → kubectl set image
```

The instructions say Qovery deploys **from your git repo**, which is a different
flow and the one that works today:

```
push to github.com/dhruvmalik007/alan-continuum
        ↓
Qovery builds from that repo → your project on the shared EKS cluster
        ↓
public URL
```

**Consequences, and they are easy to get wrong:**

- The Dockerfile and service manifest must be **committed**, not held locally.
- `.gitignore` must not exclude anything the build needs. `*.onnx` is excluded —
  if you ship a model, lift that exclusion or fetch weights at build time.
- **Push early and often.** A commit at 15:50 is a deploy at 15:55; an unpushed
  change is nothing at all.

**Embeddings:** Titan is free to you, but do not move patient state to it because
it is available. Use it only for cloud-side work (e.g. searching a protocol
library); the local vector store stays.

---

## The honest scope decision, made before 09:00

Yesterday's working tree has a full stack: 32 Kotlin files, 6.5k lines of Rust,
2.5k lines of Python agent, a GCP/BigQuery ETL, a live dashboard. **You cannot
rebuild that in nine hours, and you should not try.**

The plan below rebuilds the *three claims* on a small, reliable spine, and
carries a working demo path from hour one. Every cut is stated, and the
yesterday-tree is referenced as evidence that the full version exists.

| Keep | Cut, and say so |
|---|---|
| Deterministic gate (34 lines of rules) | The GCP/BigQuery ETL — show the dashboard from yesterday instead |
| On-device redaction + thread memory (Kotlin) | BigQuery entirely; the protocol JSON replaces it |
| PRADO follow-up schedule (pure arithmetic) | The dashboard's live tracing — static screenshot |
| Telegram relative channel | Multi-tenant anything |
| Voice call UI on the handset | Model fine-tuning — described in the deck, not trained |

---

## Two people, two tracks

You are the **builder** (code, deploy, device). Your partner is the
**analyst/product** (data story, pitch, demo choreography). The split below
exists so neither of you is ever blocked on the other.

| | You (build) | Partner (product) |
|---|---|---|
| 09:00–10:00 | Spine up, gate + tests green | Read `docs/DATA_STORY.md`, pull the France figures |
| 10:00–11:30 | Voice loop end to end on the phone | Pitch skeleton, 6-slide arc |
| 11:30–12:30 | Telegram channel + follow-ups | Demo script, second device as the relative |
| 12:30–13:00 | **Lunch — both** | |
| 13:00–14:30 | Live dashboard + hardening | Slide visuals, numbers verified |
| 14:30–15:30 | **Integration freeze + full test pass** | Rehearse the demo twice |
| **15:30** | **PRODUCT COMPLETE — no new features** | |
| 15:30–16:30 | Bug fixes only | Pitch deck finished |
| 16:30–17:00 | Deploy freeze, screenshots | Final rehearsal |
| 17:00–18:00 | Buffer | Pitch delivery |

**The 15:30 gate is real.** If a feature is not working at 15:30, it comes out
of the demo rather than into the deck as a promise.

---

## Hour by hour

### 09:00–09:30 — Environment (both)

```bash
# Verify, do not install. Everything below should already exist.
node --version            # ≥ 20
python3 --version         # ≥ 3.11
adb devices               # the handset, authorized
gh auth status            # dhruvmalik007
modal token current       # GPU + agent hosting
qovery --version          # cluster + public URL
```

If the handset is not listed, fix that **now**. A phone that authorizes at
14:00 costs an hour of integration.

Then:

```bash
cp .env.example .env      # fill TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET
make seed                 # copy the tested seed modules into place
make test                 # everything green before you write code
```

### 09:30–10:00 — The skeleton that cannot be broken

Copy `seed/safety/` and `seed/protocols/` into place. These are the
**tested** gate and protocol from yesterday — 282 lines of rules, 34 lines of
dispatch, with the PRADO schedule as data.

```bash
python3 -m pytest seed/safety -q        # the gate's own tests
```

**Why first:** the gate is the product's whole safety claim. If it is not green
at 10:00 you spend the day defending it instead of building on it.

**Exit criterion:** `gate("je suis tombée")` → `URGENT`, and there is a test
that says so.

### 10:00–11:30 — The voice loop, on the handset

The critical path. Nothing else is worth building until words come out of the
phone.

1. `POST /turn` on Modal: transcript in, gate verdict + reply out. (`seed/agent/turn.py`)
2. Android: `PlatformAsr` (fr-FR) → `/turn` → `PlatformTts`.
3. **Voice-only call screen.** No text field — you asked for this and it is
   right: a text field is a fallback that quietly becomes the main path.
4. Redaction in the request path, before the POST.

```bash
make deploy-agent        # modal deploy
./gradlew :app:assembleDebug && adb install -r app/build/outputs/apk/debug/app-debug.apk
```

**Exit criterion:** say *« je suis tombée cette nuit »* into the phone; hear an
urgent French reply. **Record this on video immediately** — it is the demo's
opening shot and the thing most likely to break later.

### 11:30–12:30 — The relative channel

1. Telegram bot: `/start CODE`, `/frequence`, `/aide`, `/stop`.
2. Pairing table on the volume; deep link from the app.
3. `URGENT` → `notify_member` → a real message on a real second phone.

**Exit criterion:** the second phone receives « Alerte du suivi Alan. Votre
proche a dit … » while the first phone is mid-call.

> **Known trap, already solved in `seed/`:** the webhook handler must *send* its
> reply, not just return it. The original built a `reply` string and dropped it,
> so the bot looked dead. `handle_update` sends on every branch, and
> `_try_send` records `last_send_error` instead of swallowing it.

### 12:30–13:00 — Lunch, and a status check

One question: **is the voice loop still working?** If not, lunch is spent on it
and nothing else happens this afternoon.

### 13:00–14:30 — Follow-ups and the dashboard

1. `FollowUpSchedule` (already tested) → WorkManager → notification at 09:30 /
   18:30, J+1…J+30.
2. The phone reports `{member_ref, due_at, checked_in}` to the server — nothing
   clinical.
3. Dashboard: the architecture diagram + live traces. **Reuse yesterday's**
   (`docs/DEMO.md` has the URL and the screenshot).

**Exit criterion:** `dumpsys jobscheduler | grep alan` shows a `RUNNABLE` job,
and the server's `/due` returns the member.

### 14:30–15:30 — Integration freeze

No new code. Only:

- Full test pass: `make test`
- The demo, run end to end, twice, timed
- Screenshots of every screen, saved to `docs/img/`
- `git commit` and push

### 15:30 — PRODUCT COMPLETE

From here the code is frozen. Anything not working is cut from the demo.

### 15:30–17:00 — Pitch and rehearsal

Slides in `docs/PITCH.md`, rendered to PDF. Two full rehearsals. The demo is
**scripted**, with a pre-recorded video as the fallback for every step.

### 17:00–18:00 — Buffer

Deliberately empty. Something will have gone wrong somewhere; this is where it
gets fixed without touching the demo.

---

## The demo, in 4 minutes

Deliberately a story, not a feature tour.

| time | what happens | on screen |
|---|---|---|
| 0:00 | The problem, one number | 1.3 M people 80+ in France; ~1 in 3 live alone |
| 0:30 | **The call.** You say « je suis tombée cette nuit, j'ai mal à la hanche » | Phone: urgent French reply |
| 1:15 | **The alert.** The relative's phone buzzes | Second phone: Telegram message |
| 1:45 | **The gate.** Show the rules file, not a model | `safety/rules.py` on screen |
| 2:30 | **Privacy.** Show what the server received: a `mem_` ref, no symptoms | Network payload |
| 3:00 | **The follow-up.** PRADO schedule: next call 09:30 tomorrow | App: Jour 0 sur 30 |
| 3:30 | What is next: fine-tuning, and how it scales | 1 slide — state is per-phone; see `docs/ARCHITECTURE.md` |

The two moments that land are **the phone speaking** and **the second phone
buzzing**. Everything else is support. Rehearse those two until they are boring.

---

## Failure modes, and what to do

| failure | fallback |
|---|---|
| ASR hears nothing (noisy room) | Pre-recorded video of the working call; talk over it |
| `/turn` slow or down | Say so, show the gate running locally in a terminal |
| Telegram silent | Screenshot of the received alert, dated |
| Phone disconnects mid-demo | **Two phones are the demo; keep the cable in** |
| Modal cold start | Warm it at 16:45 (`curl /health`) before going on |

Every one of these has a prepared fallback. That is what 15:30–17:00 is for.

---

## Repository map

```
alan-continuum/
├── README.md              # start here
├── docs/
│   ├── BATTLE_PLAN.md     # this file
│   ├── MODELS.md          # the three models, with verified facts and licences
│   ├── DATA_STORY.md      # the France numbers for the partner's slides
│   ├── PITCH.md           # deck source
│   └── DEMO.md            # runbook + fallbacks
├── skills/                # install into Command Code and opencode
├── seed/                  # tested modules, copied not rewritten
│   ├── safety/            # the deterministic gate
│   ├── protocols/         # ALD/PRADO as data
│   ├── privacy/           # redaction + egress gate
│   └── thread/            # symptom memory
└── scripts/               # env check, seed, test
```

## The one rule for the day

**If it is not working at 15:30, it is not in the demo.** A demo that shows four
things working beats a pitch that promises eight.
