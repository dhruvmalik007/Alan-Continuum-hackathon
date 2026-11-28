# continuum-auth-service

The single authentication and application-state service for the Expo app.
It sits between **Amplify Auth (Cognito)** and **PostgreSQL**:

```text
Expo app ──Amplify Auth──> Cognito (password, MFA, token refresh)
    │
    └──Bearer Cognito ID token──> FastAPI (this service)
                                      │
                                      ├── PostgreSQL (SQLAlchemy + Alembic)
                                      └── one versioned application state per user
```

The service never stores passwords, Cognito refresh tokens or raw ID tokens.
It verifies the ID token against the Cognito JWKS, maps `sub` to a local user,
and owns the versioned app state.

## Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | build, DB and auth mode |
| POST | `/v1/session` | Cognito ID token | upsert the user, reactivate the session, return the single state |
| GET | `/v1/session` | Cognito ID token | read user + session + state |
| DELETE | `/v1/session` | Cognito ID token | revoke the session |
| GET | `/v1/me` | Cognito ID token | user + current state version |
| GET | `/v1/state` | Cognito ID token | read `{data, version, updated_at}` |
| PUT | `/v1/state` | Cognito ID token | optimistic write; `409` with `current_version` on a stale write |

`POST /v1/session` accepts an optional `member_ref` (`mem_xxxxxxxx`) and
`display_name`. The `member_ref` is unique: another Cognito subject cannot
claim the same patient reference (`409 member_ref_conflict`). This is the bridge
between the existing onboarding reference and the Amplify identity.

## Local run

```bash
cd continuum-auth-service

# one-shot test suite
uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q
uv run --python 3.12 --with-requirements requirements-dev.txt ruff check .
uv run --python 3.12 --with-requirements requirements-dev.txt ruff format --check .

# dev auth, SQLite, schema created from the ORM for a quick loop
AUTH_MODE=dev DEV_AUTH_TOKEN=dev-only-token AUTO_CREATE_SCHEMA=1 \
DATABASE_URL=sqlite+pysqlite:///./auth.db \
uv run --python 3.12 --with-requirements requirements-dev.txt \
  uvicorn app.asgi:app --port 8080
```

```bash
curl -s http://127.0.0.1:8080/health
curl -s -X POST http://127.0.0.1:8080/v1/session \
  -H 'Authorization: Bearer dev-only-token' \
  -H 'Content-Type: application/json' \
  -d '{"member_ref":"mem_7e039585","display_name":"Jeanne"}'
curl -s -X PUT http://127.0.0.1:8080/v1/state \
  -H 'Authorization: Bearer dev-only-token' \
  -H 'Content-Type: application/json' \
  -d '{"data":{"step":"profile"},"version":1}'
```

Production never uses `AUTH_MODE=dev`; the service requires Cognito configuration
at startup.

## Amplify / Cognito

The Amplify Gen 2 definitions live in [`amplify/`](./amplify/README.md).

```bash
cd continuum-auth-service
NODE_ENV=development npm install
npm run typecheck
aws sts get-caller-identity
npx ampx sandbox
```

Copy the generated Cognito values into the service:

| Variable | Value |
| --- | --- |
| `AUTH_MODE` | `cognito` |
| `COGNITO_REGION` | from `amplify_outputs.json` |
| `COGNITO_USER_POOL_ID` | from `amplify_outputs.json` |
| `COGNITO_CLIENT_ID` | from `amplify_outputs.json` |

**Current blocker:** no AWS credentials are available in Qovery project,
environment or application variables, and the host `~/.aws` credentials are
expired. Cognito cannot be provisioned until valid AWS credentials (or an
existing user pool) are provided. The service and Amplify stack are fully built
and tested locally; only provisioning is blocked.

## Database and migrations

- SQLAlchemy 2 models in `app/models/`.
- Alembic migration `alembic/versions/0001_auth_state.py`.
- Tables: `auth_users`, `auth_sessions`, `auth_app_states`.
- `auth_app_states.version` is the optimistic concurrency token.
- Production start runs `alembic upgrade head` before uvicorn.
- Add a migration with:
  `uv run --python 3.12 --with-requirements requirements-dev.txt alembic revision --autogenerate -m "..."`.

## Deployment (Qovery)

- Dockerfile: `continuum-auth-service/Dockerfile` (build context repo root).
- Port: `8080`; health: `/health`.
- Env: `DATABASE_URL` from the Qovery PostgreSQL add-on, plus the Cognito
  variables above; `CORS_ORIGINS` should be the app origin (or `*` for the demo).
- Do not create a cluster or run Terraform; Qovery owns the shared EKS cluster.

## Tests

`tests/` covers health/availability, token rejection, user/session sync,
member-ref uniqueness, two-user isolation, state reads, version increments,
stale-write conflicts, revocation/reactivation, claims validation, real Cognito
RS256/JWKS signature/issuer/audience/expiry checks, the Alembic migration, and a
disposable PostgreSQL API run (JSONB + version column).

```bash
# 28 passed, 1 skipped (Postgres test skipped without a URL)
uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q

# 29 passed against a disposable Postgres
AUTH_TEST_POSTGRES_URL=postgresql+psycopg://postgres:test@127.0.0.1:5432/auth_test \
  uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q
```

CI starts `postgres:16-alpine` for the auth-service job, so the PostgreSQL path
runs on every pull request.
