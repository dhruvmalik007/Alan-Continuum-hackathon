# Alan Continuum API

FastAPI service, deployed by Qovery from this folder's `Dockerfile` (port 8080).

## Layout (MVC)

```
app/
  main.py          application factory (create_app), middleware, router wiring
  dependencies.py  settings, database and session injected into controllers
  controllers/     C: HTTP routes, kept thin
  views/           V: Pydantic request and response schemas (the JSON "view")
  models/          M: SQLAlchemy models
  services/        business logic, no routing
  core/            settings, database, logging, errors, middleware
migrations/        reviewed SQL, applied by hand
scripts/           developer tools (OpenAPI export)
openapi.json       committed snapshot of the contract
tests/
```

A request goes: controller → service → model, and comes back as a view.

To add a feature: schema in `views/`, logic in `services/`, route in `controllers/`,
then register the router in `controllers/__init__.py`. Add models in `models/`.

## Run locally (from `backend/`)

Variables are listed in the root `.env.example`, plus two optional ones: `LOG_LEVEL`
(default `INFO`) and `ENABLE_DOCS` (default `true`; `false` hides `/docs` and
`/openapi.json`). The app does not load `.env` by itself.

```bash
uv run --env-file ../.env --python 3.12 --with-requirements requirements.txt \
  uvicorn app.main:app --reload --port 8080
```

## Test and lint

```bash
uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q
```

```bash
uv run --python 3.12 --with-requirements requirements-dev.txt ruff check .
```

## Rules

- Controllers hold no business logic; services do not build HTTP responses.
- Settings come from `Settings` (injected), not from `os.environ`.
- Never log request bodies, query strings or exception messages.
  Validation errors do not echo submitted values.
- Routes that read or write member data take `ref: MemberRef`, declared before the session,
  so that authentication runs first. A route that spends money needs access control too.
- Use plain `def` for routes that call the database: the driver is blocking.

## Contract

The HTTP contract is [issue #20](https://github.com/dhruvmalik007/Alan-Continuum-Hackathon/issues/20).
`openapi.json` is its snapshot for what is built. After changing a route or a view:

```bash
uv run --python 3.12 --with-requirements requirements.txt python -m scripts.export_openapi
```

| Route | Auth | Purpose |
|---|---|---|
| `POST /v1/auth/dev` | none | dev bearer, 24 h; 404 unless `DEV_AUTH_ENABLED=1` |
| `GET /v1/members/{ref}/profile` | bearer | saved profile; 404 `profile_not_found` |
| `PUT /v1/members/{ref}/profile` | bearer | replace the profile; optional `Idempotency-Key` |
| `DELETE /v1/members/{ref}/profile` | bearer | delete the saved profile; idempotent |
| `GET /v1/members/{ref}/documents` | bearer | extracted documents, `[]` when there are none |

Errors are `{detail, reason, hint?, request_id}`; `detail` and `hint` are patient-safe French.
Responses carry `X-Request-ID`.

**Dev auth is not authentication.** It gives a token to anyone who knows a member ref, and the
app derives the ref from the patient's name and birth year. While it is on, store fictional
data only.

## Database

Apply each file of `migrations/` once, in order, before deploying code that needs it:

```bash
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/0001_members_profiles_documents.sql
```

## Maintenance

`idempotency_keys` rows outlive their 24 h window until a later write for that key purges
them. `scripts/purge_idempotency_keys.py` deletes every expired key on its own, independent
of traffic:

```bash
python -m scripts.purge_idempotency_keys
```

Schedule it outside the web process — a Qovery Cron Job calling that command once a day is
enough, since a stale row is harmless until the next purge, just undeleted.

`DATABASE_URL` must use the `postgresql://` form for `psql`.

## Health

| Route | Purpose |
|---|---|
| `GET /health` | always 200: `{status, build, db}` |
| `GET /health/live` | 200 while the process is up |
| `GET /health/ready` | 503 while the database does not answer |

## Voice turn (`/v1/ai`)

`POST /v1/ai/chat` takes one patient utterance and returns the approved reply and, when the
patient asked for it, the status of a callback request to a family member or caregiver. The
turn logic is the repository's `screening/` package; this API is the boundary around it.

- **Off by default.** The route answers 503 until `VOICE_DEMO_SECRET` is set. With it set,
  every call needs `Authorization: Bearer <demo session token>`; the patient comes from the
  token, never from the request body.
- **Dry run.** Fictional demo patients and a sender that records instead of sending. There is
  no real Telegram dispatch in this API yet.
- **Request:** `message` (required), plus optional `utterance_id`, `timestamp`, `language`
  (`en` or `fr`), `is_final`, `transcription_quality`, `speaker`, `source`. `max_tokens` is
  accepted for older callers and capped; the server decides the model and its limit.
- **Response:** `reply` and `model` as before, plus `route`, `reply_source`, `language`,
  `conversation` (is a clarification pending), `actions` (one status per recipient:
  `simulated`, `provider_accepted`, `queued`, `failed`, `delivery_unknown`,
  `not_authorized`) and `speech` (`text_only`, to be shown or spoken verbatim).
- `GET /v1/ai/health` reports whether the model gateway is configured, whether the turn
  engine is present, the model mode and that dispatch is a dry run.

| variable | meaning |
|---|---|
| `VOICE_DEMO_SECRET` | signs the demo session tokens; unset means the route is off |
| `VOICE_MODEL_MODE` | `offline` (default, rules only) or `hosted` |
| `HACKATHON_AI_BASE_URL`, `HACKATHON_AI_KEY`, `HACKATHON_AI_MODEL` | the model gateway, used only in `hosted` mode |

Three end-to-end traces, in process, nothing sent:

```bash
uv run --python 3.12 --with-requirements requirements-dev.txt python demo_voice_turns.py
```

**Before this can be deployed:** the Docker image copies only `backend/app`, so the
`screening/` package is not in it and the route answers 503 there. The contract, the open
points and what is still unverified are in `screening/contract/CONTRACT.md`, section 9.

## Audio turn (`/v1/voice`)

`POST /v1/voice/turn` is the voice turn with ears and a voice: the app sends one recording
and gets back what was heard, the approved reply and that reply as audio. The server makes
three calls in a row, so the app makes one:

```text
recording -> speech worker /transcribe -> voice turn (rules, her file, RAG) -> speech worker /synthesize
```

The speech worker is `deploy/moshi` (Kyutai speech-to-text and text-to-speech). It only
hears and speaks; every reply and every message is decided by the voice turn above.

- **Off by default.** 503 until both `VOICE_DEMO_SECRET` and `VOICE_SERVICE_URL` are set.
  Same bearer token as `/v1/ai/chat`, checked before any audio reaches the worker.
- **Request:** the raw recording as the body, `Content-Type: audio/wav`, 10 MB at most. Query:
  optional `utterance_id` and `language` (`en` or `fr`). Without an `utterance_id` the
  recording itself names the utterance: the same recording sent again is a retry, the same
  words in a new recording are a new utterance.
- **Response:** `heard` (her words; empty when nothing was heard, and the reply then asks
  her to say it again), `turn` (exactly what `/v1/ai/chat` returns for those words) and
  `audio` (`{media_type: "audio/wav", base64}`).
- **Failures:** if the worker cannot transcribe, 503 `speech_unavailable` and nothing is
  decided or sent. If it cannot speak, the response is still 200 with `audio: null`: the app
  speaks `turn.reply` itself. Calls to the worker time out after 30 s.
- Nothing is stored or logged: not the recording, not the words, not the audio.

| variable | meaning |
|---|---|
| `VOICE_SERVICE_URL` | base URL of the speech worker; unset means the route is off |
| `VOICE_DEMO_PATIENT` | demo only: the fictional participant (`DEMO-001`, ...) a signed-in app member speaks as; unset means only the demo session tokens open the voice routes |

**Who is speaking from the app.** The app signs in with `POST /v1/auth/dev` and its members
have no screening file, so their token opens neither voice route by itself. For the demo,
set `VOICE_DEMO_PATIENT` together with `DEV_AUTH_ENABLED`: any signed-in member's call then
uses that one fictional participant's file, on both `/v1/ai/chat` and `/v1/voice/turn`. It
must name an enrolled demo participant, or the voice routes answer 503. This is as open as
dev auth itself (anyone who can reach `/v1/auth/dev` can then spend speech and model
calls), so keep it to a demo environment. Real sign-in replaces it.

**Not verified against the real worker yet.** The tests use a stand-in worker on loopback
that follows `deploy/moshi/README.md`. The worker returns no confidence score and ignores
`language`, so an unclear recording is only caught when nothing at all was heard.

## Not there yet

From the contract: `telegram` in `/health`, document upload and delete, relatives and the
Telegram webhook, `/v1/turn`, follow-ups, events, reconcile and notify workers, rate limiting,
the other tables, and automatic migrations.
