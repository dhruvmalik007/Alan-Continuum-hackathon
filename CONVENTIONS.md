# Coding conventions

For people and agents. The way of working (TDD) is in [`AGENTS.md`](AGENTS.md).

## Product invariants

These come before style. See `README.md`, `docs/ARCHITECTURE.md` and `skills/`.

1. **The safety gate is not a model.** Regex rules in `seed/safety/` decide urgent,
   boundary or fast before any model runs. On urgent and boundary the reply is fixed copy
   and the model draft is discarded. A missed phrase is fixed with a rule, not a model.
2. **Clinical state stays on the phone.** The cloud stores references and facts
   (`mem_` reference, due date, booleans), not symptoms, medications or history. Event
   payloads carry no clinical content.
3. **Redact on the device.** Identifiers are removed before anything leaves the phone.
   The egress gate classifies the *original* text. Clinical text may reach only a
   destination the gate trusts for it, never a third party or a relative (Telegram).
4. **Model prompts never allow** naming a diagnosis, changing a dose, or telling the
   patient to stop a treatment. A prompt added to the repo comes with a test asserting each
   prohibition.
5. **Protocol values are data.** Slot times and follow-up rules live in
   `seed/protocols/`, not in source code.

## Layout

```
backend/     FastAPI API (Python 3.12), deployed by Qovery from backend/Dockerfile
seed/        tested modules from a previous build, meant to be copied into the app
skills/      task guides with known traps
docs/        architecture, models, demo, pitch
frontend/    React Native app (Expo), on branches that include it
```

Inside `backend/app/` (MVC):

| path | holds | must not |
|---|---|---|
| `controllers/` | routes: take input, call a service, return a view | hold business logic |
| `views/` | Pydantic request and response schemas | touch the database |
| `services/` | business logic | build HTTP responses or import FastAPI routing |
| `models/` | SQLAlchemy models, based on `models/base.py` | be returned directly to a client |
| `core/` | settings, database, logging, errors, middleware | hold feature logic |
| `dependencies.py` | what is injected into controllers | |
| `main.py` | `create_app`, middleware, wiring | |

A request goes controller → service → model and comes back as a view. To add a feature:
test, then schema in `views/`, logic in `services/`, route in `controllers/`, and register
the router in `controllers/__init__.py`.

## Python style

- Ruff is the reference (`backend/ruff.toml`): 100 columns, rules `E F I UP B ASYNC S`,
  and `ruff format`.
- `snake_case` for modules, functions and variables; `PascalCase` for classes;
  `UPPER_CASE` for constants. Suffix schemas with `View` and errors with `Error`.
- Name modules after the feature in each layer (`controllers/health.py`,
  `views/health.py`).
- Comments and docstrings are in English and explain *why*. Product copy for patients is
  in French.
- Tests are named after the behaviour: `test_liveness_ignores_database_...`.

## Typing

- Type every parameter and return value in `app/`. Use `X | None`, built-in generics and
  `Literal` for closed sets of values.
- Inject with the `Annotated` aliases in `dependencies.py` (`SettingsDep`, `SessionDep`).
- Data crossing the API is a Pydantic view, not a bare `dict`.

## Configuration

- Every setting is a typed field of `Settings` in `core/config.py`. No `os.environ` or
  `os.getenv` elsewhere in `app/`. Controllers receive settings through `SettingsDep`.
- Secrets are `SecretStr`; call `get_secret_value()` only where the value is used.
- Validate at startup so that a bad value stops the app.
- Document a new variable in the root `.env.example` with a placeholder, and add it to
  `SETTING_VARS` in `tests/conftest.py`.
- The app does not load `.env` by itself.

## Errors

- Services raise a subclass of `AppError` (`core/errors.py`) with its `status_code`.
  `detail` reaches the client: no internals, submitted values or upstream messages.
- Do not return error payloads by hand when an `AppError` fits. A health or readiness view
  with a 503 status is a normal response.
- Keep `except` narrow. Catching `Exception` is only for a boundary that must not raise
  (see `Database.ping`), and it logs the type only.
- Validation errors must keep not echoing the submitted values.
- Calls to external services have a timeout and a defined failure response.

## Logging

- Use `logging.getLogger("continuum.<area>")`; the output is one JSON object per line.
  No `print` in `app/`.
- Never log secrets, request or response bodies, query strings, headers, prompts, model
  replies, identifiers or clinical text.
- **Never log an exception message** (`str(exc)`): it can quote user data. Log the type,
  plus `safe_stack` for frames.
- Log route templates, not raw paths. A new structured field must be added to
  `EXTRA_FIELDS` and be safe by construction.

## API design

- Lowercase, hyphenated paths, one router per feature. Declare `response_model`, status codes and
  a `tags` entry on the router.
- Put length and range limits on every input field.
- Use plain `def` for routes that call the database or any other blocking client;
  `async def` only when everything awaited is non-blocking.
- Sessions come from `SessionDep`; services commit explicitly.
- Changing or removing an existing route or field breaks the mobile app: coordinate first.
- The `/health`, `/health/live` and `/health/ready` contracts are described in
  `backend/README.md`.

## Security

- **There is no authentication yet.** A route that reads or writes data, or spends money
  (an LLM call), needs access control before it is exposed.
- For model calls, the server decides the model and the output limit. Never trust a
  client value without a server-side cap.
- No secret in git, in an image layer, in logs or in client code. Anything shipped in the
  mobile app, including `EXPO_PUBLIC_*` variables, is public.
- Use SQLAlchemy bound parameters, never SQL built from strings. Keep
  `hide_parameters=True`.
- Set explicit `CORS_ORIGINS` on a deployed service; the default `*` is for development.
- Keep the container non-root. Pin dependency versions: runtime packages in
  `requirements.txt`, test and lint tools in `requirements-dev.txt`.

## Git and pull requests

- Never commit directly to `main`. Use one branch per task, named after the work item when
  there is one (`ops01-be01-fastapi`).
- One logical change per commit; each commit passes tests and lint. Test and code for a
  behaviour go in the same commit.
- Commit messages **and pull request titles** follow
  [Conventional Commits](https://www.conventionalcommits.org/):
  `type(scope): what changed`, for example `feat(api): add the readiness probe` or
  `fix(db): reuse a single engine`.
  - Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`,
    `chore`, `revert`.
  - The scope is the area touched (`api`, `db`, `safety`, `privacy`, `mobile`, `agents`).
  - Put the work item, if any, in the body (`Refs: BE-01`). The body explains why.
  - Older commits use another format: do not copy it, and do not rewrite them.
- **No mention of Claude or any AI tool in commit messages or pull requests**: no
  `Co-Authored-By` trailer for an assistant and no "Generated with" line. This overrides
  a tool's default.
- Check `git status` and the staged diff before committing. Do not use `git add -A`
  blindly.
- CI (`.github/workflows/ci.yml`) must be green before a merge. A new test suite gets its
  CI job in the same pull request. Pin actions to a commit SHA.
- Pull requests are small and say what changed, why, and which tests and lint commands ran
  with their results. Update the docs in the same pull request.
- Do not rewrite history that was pushed.
