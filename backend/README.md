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

## Not there yet

Database migrations (Alembic, with the BE-02 tables), user authentication, rate limiting.
