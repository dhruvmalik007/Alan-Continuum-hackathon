# ALF — Alan Continuum

**Finalist — Alan Hackathon 2**  
**Qovery × Alan × AWS · November 2026**

A voice-first companion for independent older adults after hospital discharge. ALF
calls, listens, checks in, and keeps the family close — while the patient's clinical
state stays on the device and a deterministic safety gate, not a language model,
decides what happens in an emergency.

---

## Live production

| Surface | URL |
|---|---|
| **Patient web app** | https://zc071cb09-zaa9215a0-gtw.z3bfa4a28.rustrocks.me |
| **API** | https://zc071cb09-zd7ca0649-gtw.z3bfa4a28.rustrocks.me |
| **Moshi GPU (STT/TTS)** | https://zc071cb09-za31ddc8f-gtw.z3bfa4a28.rustrocks.me |
| **Auth service** | paused for the demo (auth bypassed; dev profile flow only) |

The patient web app is the latest build from `feat/moshi-gpu-queue`; it carries the
real onboarding, profile, Documents and the two-way Moshi call screen. The API and
GPU run on the shared Qovery cluster; Postgres is the Terraform-managed
`continuum-db-service`.

**Latest version:** https://zc071cb09-zaa9215a0-gtw.z3bfa4a28.rustrocks.me

---

## The 60-second demo

1. Open the patient web app and complete onboarding with a name and birth year
   (for example `Renu / 1950` or `Louis B / 1970`).
2. Fill the profile (surgery, year, weight, independence) and continue.
3. Open **Appeler Léa**. Press the microphone, speak a sentence, release. The app
   records WAV locally, sends it to the **Moshi** GPU for transcription, sends the
   text to `/v1/ai/chat`, and plays the **Moshi** voice reply through the speaker.
   The conversation is genuinely two-way: human speech in, spoken reply out.
4. The family path is the same state machine: contact book → Telegram invitation →
   `/start` binding → delivery ledger with idempotent dedupe keys and retries.

Everything on stage is real: Postgres state, Qovery routes, GPU warm-up, API and
voice turn. There is no recorded fallback.

---

## What is built

### Patient app (`frontend/`)
- Expo / React Native patient web and mobile shell.
- Account → profile → permissions → relative (pairing) onboarding.
- Documents list; metadata only in transit.
- Call screen: Moshi STT → patient turn → Moshi TTS, with browser-speech fallback.
- Evening check-in surfaces and a calm status home.

### API (`backend/`)
- FastAPI on Qovery, Postgres via SQLAlchemy, idempotent SQL migrations and a
  `schema_migrations` ledger.
- Members, profiles, documents, intake, consent, screening decisions, contacts,
  medications/orders, voice sessions and events, Telegram updates, notification
  deliveries, RAG runs and evidence spans.
- `/v1/ai/chat` voice turn, dev auth for the demo, strict internal handoff
  endpoints, `/health` and `/health/ready`.
- The image includes `screening/`; CI runs the migrations against a real Postgres.

### Screening and RAG (`screening/`)
- Deterministic screening: age band, consent, independence and missing data.
- Policy + synthetic intake notes → participant-scoped retrieval → verified facts
  with exact evidence spans. The screening decision never reads the retrieved
  diagnosis.
- Dry-run and hosted Claude/Bedrock adapter, governed by
  `screening/contract/CONTRACT.md` (`handoff-contract/1.2.0`).

### Voice (`deploy/moshi/`, `skills/`)
- Kyutai **Moshi** STT and TTS on GPU (Qovery), with warm `/health`,
  `/transcribe` and `/synthesize`.
- The call screen uses the GPU first and falls back to browser speech only when the
  GPU is unavailable.
- The full speech-to-speech model, licence, limits and deployment path are
  documented in `skills/alan-continuum-models/SKILL.md`.

### Telegram and family (`screening/`, `backend/`)
- Single-use invitations, private-chat bindings, `/start`, `/frequence`, `/aide`,
  `/stop`.
- Idempotent notification ledger with dedupe keys, retries, `delivery_unknown`,
  and late-reply edits.
- Messages carry a name and a status; never a diagnosis, a medicine prescribed by
  the agent, or a transcript.

### Safety gate (`seed/`)
- 282 lines of deterministic rules decide `urgent`, `boundary`, `normal` before a
  model speaks. On `URGENT` the reply is fixed copy; the model draft is discarded.
- Negation pairs are first-class (`je ne suis pas tombée` does not trigger an
  ambulance).
- Redactor and egress gate held to a shared fixture.

---

## Architecture

```text
        ┌──────────────────────────┐
        │  Patient app (Expo)      │
        │  onboarding · documents  │
        │  call · check-in         │
        └────────────┬─────────────┘
                     │ HTTPS / WAV / JSON
        ┌────────────▼─────────────┐       ┌──────────────────────────┐
        │  FastAPI (Qovery EKS)    │──────▶│  Moshi GPU (Qovery)      │
        │  /v1/ai/chat             │       │  STT + TTS · warm        │
        │  profile · documents     │       └──────────────────────────┘
        │  voice turn · Telegram   │
        │  RAG · screening         │       ┌──────────────────────────┐
        └────────────┬─────────────┘──────▶│  Telegram Bot            │
                     │                    │  family + caregiver      │
        ┌────────────▼─────────────┐       └──────────────────────────┘
        │  Postgres (Qovery)       │
        │  members · profiles      │
        │  intake · contacts       │
        │  ledger · RAG evidence   │
        └──────────────────────────┘
```

The demo authenticates the profile path with dev auth; the auth service and Cognito
path are implemented but intentionally paused for the hackathon run. The demo
database is synthetic; real clinical state does not cross the network.

---

## Repository

| Path | Purpose |
|---|---|
| `frontend/` | Expo patient app, onboarding, call screen, API client |
| `backend/` | FastAPI, Postgres models/migrations, voice turn, Telegram, RAG |
| `screening/` | deterministic screening, RAG, contract, replayable examples |
| `continuum-auth-service/` | Cognito/dev auth + versioned app state (paused) |
| `deploy/moshi/` | Kyutai Moshi STT/TTS GPU service |
| `seed/` | safety gate, protocols, privacy and thread modules (tested) |
| `docs/` | architecture, models, pitch, demo runbook, data story |
| `skills/` | Alan Continuum skills for Command Code and opencode |

---

## Tests and CI

```bash
# safety gate — no dependencies
make test

# screening + voice turn (stdlib only)
python3 -m unittest discover -s screening/tests -t .

# backend API (Postgres migration check runs in CI)
cd backend && uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q

# auth service
cd continuum-auth-service && uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q

# frontend
cd frontend && npm test && npm run typecheck
```

GitHub Actions runs backend lint/tests, the Postgres migration ledger, the
screening and voice-turn suites, the safety gate, auth-service tests, the Amplify
typecheck, and the Postgres enrollment/pairing check.

---

## Deploy

Production is a Qovery environment on the shared Hackathon EKS cluster:

- `continuum-patient-web` — Expo web build, port 80.
- `continuum-api-service` — FastAPI, migration runner, health probes.
- `continuum-moshi-gpu` — Kyutai Moshi STT/TTS, GPU node pool.
- `continuum-auth-service` — auth + app state (paused for the demo).
- `continuum-db-service` — Terraform-managed Postgres.

Secrets live in Qovery, never in the repo. The AI gateway uses the hackathon
`HACKATHON_AI_*` key; the GPU is reachable only through the API contract.

---

## Team and award

Built by **Dhruv Malik**, **Nisma** and **Troe Emmanuel** for the **Alan Hackathon
2** (Qovery × Alan × AWS). The project reached the **finalist** stage.

The final integrated app is on `main` (`8d8e9f8`); the patient web and GPU are
deployed from `feat/moshi-gpu-queue`, and the API from
`db01-t3-docker-screening`.

---

## Read next

| | |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | the event model, the multi-agent split, what breaks at scale |
| [`docs/MODELS.md`](docs/MODELS.md) | Moshi, Claude, the gateway, licences and limits |
| [`docs/DEMO.md`](docs/DEMO.md) | stage runbook and fallbacks |
| [`docs/PITCH.md`](docs/PITCH.md) | the argument in four minutes |
| [`docs/DATA_STORY.md`](docs/DATA_STORY.md) | the 1.4 M figure and its derivation |
| [`screening/contract/CONTRACT.md`](screening/contract/CONTRACT.md) | the frozen voice handoff contract |
| [`skills/alan-continuum-gate/SKILL.md`](skills/alan-continuum-gate/SKILL.md) | the safety gate, for anyone touching it |
