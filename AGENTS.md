# AGENTS.md

How coding agents work in this repository. Code rules are in
[`CONVENTIONS.md`](CONVENTIONS.md). A folder may have its own `AGENTS.md` (the React
Native app uses `frontend/AGENTS.md`): follow it as well as this file.

## The rule: test-driven development

**No production code without a failing test that asks for it.** This applies to features
and bug fixes alike.

1. **Red.** Write one small test for the next behaviour. Run it and read the failure. It
   must fail for the expected reason (missing behaviour, wrong value), not because of a
   typo or a broken fixture. For a module that does not exist yet, an import error is an
   acceptable first red; then add an empty stub and get a failing assertion.
2. **Green.** Write the least code that makes it pass. Run the test, then the whole suite.
3. **Refactor.** Clean up names and duplication without changing behaviour. Run the tests
   and the linter again.

Then take the next behaviour. One behaviour per cycle, small diffs.

- **Bug fix:** first write a test that reproduces the bug and fails.
- **Refactor with no behaviour change:** the existing tests must be green before and after.
  If they do not cover the code you move, first add tests that pass on the current code.
- **A test that passes the first time proves nothing yet.** Check that it fails when the
  behaviour is removed.
- **No test needed:** documentation, comments, formatting. For configuration, the
  Dockerfile or dependencies, say how you verified the change.
- **Cannot test it?** Say why and ask before writing the code. Do not skip silently.

When you report your work, name the test, how it failed, and the final test and lint
results. Never report a command you did not run.

### Never do this to get a green run

- Delete, skip, `xfail`, comment out or narrow a test, or loosen an assertion.
- Add `# noqa`, a per-file ignore or a lint config change to silence a real finding.
- Special-case test inputs in production code.
- Mock the thing under test.

If a test looks wrong, explain why and ask. A requirement change updates the test first,
and you say so.

## Commands

### API (run from `backend/`)

```bash
uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q
```

One test while in the red-green loop:

```bash
uv run --python 3.12 --with-requirements requirements-dev.txt pytest -q tests/test_health.py::test_health_shape
```

```bash
uv run --python 3.12 --with-requirements requirements-dev.txt ruff check .
```

```bash
uv run --python 3.12 --with-requirements requirements-dev.txt ruff format --check .
```

Use the `client` and `make_client` fixtures from `tests/conftest.py`. Tests need no
network, no real database and no `.env` file. Replace external services with fakes. When
you add a setting, add its variable to `SETTING_VARS` in `conftest.py`.

### Safety gate (run from the repository root)

```bash
make test
```

Rule changes follow the same loop in `seed/safety/test_rules.py`: write the phrase that
must escalate **and** its negation first. Read `skills/alan-continuum-gate/SKILL.md`
before editing `rules.py`.

### Screening and voice turn (run from the repository root)

```bash
python3 -m unittest discover -s screening/tests -t .
```

Standard library only. The API tests in `backend/` import this package, so a change in
`screening/` needs both suites green.

### Mobile app (only where `frontend/` exists; run from `frontend/`)

```bash
npm test
```

```bash
npm run typecheck
```

Read `frontend/AGENTS.md` first.

### Kotlin in `seed/`

`make test-kotlin` only runs when the Android tree (`moshi-lite/android`) is present. If it
prints "skipped", the Kotlin tests did **not** run: say so.

### CI

`.github/workflows/ci.yml` runs on every pull request and on pushes to `main`: ruff check,
ruff format check and the API tests, plus the safety gate tests and the screening and voice
turn tests. It does not run the Kotlin or mobile tests. Run the commands above before you push; a pull request is not ready while
CI is red. Never edit the workflow to get a green run.

## Before you start

1. Read the code and tests you are about to change, and the matching `skills/*/SKILL.md`.
2. Check the current branch and `git status`. Do not switch the branch of, or overwrite,
   a checkout that someone else is using; use a `git worktree`.
3. Run the tests to get a green baseline. If something already fails, report it.

## Do not touch without being asked

- `seed/safety/`: never reorder rules, remove a red flag, lower `_MIN_RED_FLAGS`, drop a
  canary or let a model replace the fixed urgent and boundary replies.
- `seed/privacy/`: never weaken the redactor or the egress gate. Both are held to
  `redaction_cases.json`.
- `.env` and any other file holding credentials.
- Branches that belong to someone else.
- Deployment settings and cloud resources (Qovery, EKS, Modal). The cluster is shared:
  no Terraform, nothing cluster-scoped.

## Commits and pull requests

- Every commit message and pull request title is `type(scope): what changed`
  (Conventional Commits), for example `feat(api): add the readiness probe`.
- Never add a mention of Claude or any AI tool to a commit or pull request, including
  `Co-Authored-By` trailers and "Generated with" lines, even if your tool adds them by
  default.
- Details are in the Git section of `CONVENTIONS.md`.

## Ask first

Get explicit approval from the person you work for before you:

- push, force-push, open or merge a pull request;
- deploy, redeploy, or change a Qovery service, variable or environment. A push can be a
  deployment if auto-deploy is on;
- add or upgrade a dependency;
- delete data or files you did not create;
- send a message or call a paid external service (the Bedrock budget is shared by the
  team). Tests never call it.

An approval covers the action it names, once.

## Secrets and personal data

- Never commit, print, log or paste a secret, and never ask for one in chat. Do not dump
  environment variables or open `.env` to show its content.
- Only `.env.example` is committed, with placeholders.
- Tests use obviously fake credentials and made-up patient sentences. No real patient data
  anywhere.
- If a secret leaks, stop and say so. It must be rotated; deleting the commit is not enough.
