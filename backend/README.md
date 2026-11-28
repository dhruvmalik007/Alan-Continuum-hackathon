# Alan Continuum API

FastAPI service, deployed by Qovery from this folder's `Dockerfile` (port 8080).

## Layout (MVC)

```
app/
  main.py          application factory (create_app), middleware, router wiring
  dependencies.py  settings, database and session injected into controllers
  controllers/     C: HTTP routes, kept thin
  views/           V: Pydantic request and response schemas (the JSON "view")
  models/          M: SQLAlchemy models (tables arrive with BE-02)
  services/        business logic, no routing
  core/            settings, database, logging, errors, middleware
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
- Routes that read or write data need access control first: there is no authentication yet.
- Use plain `def` for routes that call the database: the driver is blocking.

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

## Not there yet

Database migrations (Alembic, with the BE-02 tables), user authentication, rate limiting.
