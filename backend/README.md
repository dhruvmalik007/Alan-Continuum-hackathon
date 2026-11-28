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

## Not there yet

From the contract: `telegram` in `/health`, document upload and delete, relatives and the
Telegram webhook, `/v1/turn`, follow-ups, events, reconcile and notify workers, rate limiting,
the other tables, and automatic migrations.
