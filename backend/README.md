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
migrations/        reviewed SQL, applied by scripts/run_migrations.py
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
| `POST /v1/relatives/pair` | bearer | single-use relative invitation; member in request body |
| `POST /telegram/webhook` | `X-Telegram-Bot-Api-Secret-Token` | Telegram updates (no `/v1`); answers `{ok: true}` |

Errors are `{detail, reason, hint?, request_id}`; `detail` and `hint` are patient-safe French.
Responses carry `X-Request-ID`.

**Dev auth is not authentication.** It gives a token to anyone who knows a member ref, and the
app derives the ref from the patient's name and birth year. While it is on, store fictional
data only.

## Database

Apply the files of `migrations/` with the ledger runner, before deploying code that needs
them. It checks checksums and makes subsequent runs a no-op:

```bash
python -m scripts.run_migrations
```

It applies every `migrations/*.sql` file in lexical order, once. Each file runs in one
transaction together with its row in `schema_migrations` (`version`, `applied_at`,
`checksum`). A second run applies nothing. If a file that was already applied has changed,
the run stops with an error: write a new migration instead of editing an old one.
`scripts/run_migration.py` still applies one file by hand.

A database whose files were applied by hand before the ledger existed (production has
`0001`) must be baselined once, or the runner replays `0001` and fails. Apply
`0000_schema_migrations.sql`, then record each file already applied, with the SHA-256 of
the file as it is in git (`shasum -a 256 migrations/0001_members_profiles_documents.sql`):

```sql
INSERT INTO schema_migrations (version, applied_at, checksum)
VALUES ('0001_members_profiles_documents.sql', now(), '<sha-256 of the file>');
```

`tests/postgres_migrations_check.py` runs the runner against a real PostgreSQL server (set
`MIGRATIONS_TEST_DATABASE_URL`); the default test suite does not need one.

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

**Docker build context.** The image includes the `screening/` package, which sits beside
`backend/`. Build from the **repository root** to get it:

```bash
docker build -f backend/Dockerfile -t continuum-api .
```

On Qovery, set the service's root application path to `/` and keep its Dockerfile path
`backend/Dockerfile`. The Cron Job that builds this Dockerfile needs the same setting. The
Dockerfile also builds with `backend/` as the context (the old root `/backend`): the build
then succeeds, prints a `WARNING: no screening/ in the build context` line, and the image
has no `screening/`, so `/v1/ai/chat` answers 503. That keeps a build from failing while the
setting is changed, in either order. The route answers
503 only if `VOICE_DEMO_SECRET` is unset or `screening/` is missing from the image
(`GET /v1/ai/health` shows `turn_engine`). The contract, the open points and what is still
unverified are in `screening/contract/CONTRACT.md`, section 9.

## Variables to declare on Qovery (DB-01 / T18)

Names only; `.env.example` lists the same set with placeholders, and a test
(`tests/test_env_example.py`) fails when a setting is missing from it, when a secret is given
a value there, or when the file as it stands is not a valid configuration. A blank variable
counts as unset.

| variable | secret | note |
|---|---|---|
| `DATABASE_URL` | yes | alias of the database's internal connection URL |
| `INTERNAL_API_TOKEN` | yes | 32 characters or more; the service-to-service token of `/v1/internal/*` and `/v1/voice/events`. Unset: those routes refuse every call |
| `TELEGRAM_BOT_TOKEN` | yes | only read when `TELEGRAM_DISPATCH=live` |
| `TELEGRAM_WEBHOOK_SECRET` | yes | unset: the webhook answers 403 to everything |
| `TELEGRAM_BOT_USERNAME` | no | public, without the `@`, ends in `bot` |
| `TELEGRAM_DISPATCH` | no | `dry_run` (default). `live` needs the bot token and is a separate decision |
| `VOICE_DEMO_SECRET`, `VOICE_MODEL_MODE` | yes, no | see the voice turn above |
| `HACKATHON_AI_BASE_URL`, `HACKATHON_AI_KEY`, `HACKATHON_AI_MODEL` | no, yes, no | already on the service: reuse them, never add a second gateway |
| `SCREENING_MODEL_PROVIDER` | no | read by `screening/`; `anthropic` (default) or `bedrock` (then `AWS_REGION`) |
| `DEV_AUTH_ENABLED`, `DEV_AUTH_SECRET` | no, yes | keep `0` on a deployed service |
| `CORS_ORIGINS`, `LOG_LEVEL`, `ENABLE_DOCS`, `BUILD` | no | explicit origins on a deployed service |

There is no `MOSHI_*` variable: the voice session reuses `VOICE_MODEL_MODE` and
`HACKATHON_AI_*`. Declaring any of these on Qovery changes a shared environment and is done
only with explicit approval, never from a branch or a test.

## Privacy scan (DB-01 / T19)

`tests/test_privacy_scan.py` replaces the manual grep and runs with the rest of the backend
suite, so CI replays it on every pull request. It fails when:

- a column is named for speech, a prompt or a credential, a token is stored other than as a
  `*_hash`, a chat identifier appears outside `telegram_chat_bindings.chat_id` and
  `telegram_invitations.used_by_chat_id`, or a free-text column appears beyond the reviewed
  ones (the two note tables, which `CHECK (synthetic)`, the policy passages, and the handoff
  payload);
- a log call in `app/` builds its message from data, passes anything but
  `type(exc).__name__` as an argument, uses `log.exception`, or puts a key outside
  `EXTRA_FIELDS` in `extra`; or `print` appears in `app/`;
- a file of the repository holds a Telegram bot token, an AWS key id, an API key, a private
  key or a database URL with a real-looking password.

Each rule was shown to fail on a deliberate violation. Changing an expected set is a review
decision: say why in the pull request. The scan does not read the PDF built by `screening/`
(which is the patient's own report, made on the device) or any live database.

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

From the contract: `telegram` in `/health`, document upload and delete,
`/v1/turn`, follow-ups, events, reconcile and notify workers, rate limiting,
the remaining workflow tables, and automatic deployment migrations.

## Enrollment schema (DB-01 / T4)

`0002_intake_consent_decisions.sql` adds nullable `members.birth_date` and the
`member_preferences`, `intake_cases`, `consents`, `screening_decisions`, and
`voice_handoffs` tables. Apply it through `python -m scripts.run_migrations`
after the ledger migration (T1); existing migrations are unchanged. This is the
storage foundation; profile writes and the internal handoff endpoint are separate tasks.

Partial unique indexes enforce one current intake, decision and handoff per member,
and one current consent per member and kind. Superseded/withdrawn history remains.
`independence_status` permits the two declared values or NULL, never an inferred value.
There is deliberately no `condition_summary`: clinical summaries stay on the device.
Handoff JSON is reserved for the strict `voice-handoff/1.0` payload; its application
validation belongs to the handoff writer (T6/T7).

SQLite unit tests also compile and compare every application migration against
PostgreSQL model DDL, including the additive birth-date column. The opt-in real
Postgres test uses a temporary schema and checks migration replay and the same
constraints; it needs an already available disposable local server:

```bash
TEST_POSTGRES_URL=postgresql+psycopg://localhost/continuum_test \
  uv run --python 3.12 --with-requirements requirements-dev.txt \
  pytest -q tests/postgres_intake_check.py
```

## Relative invitations (DB-01 / T5)

`POST /v1/relatives/pair` accepts `{member_ref, display_name?}` and returns
`{code, deep_link, paired, configured, detail}`. It uses the same dev bearer and
401/403 envelope as member routes, authenticates before accessing the DB, and
sets `Cache-Control: no-store`. The display name is validated but not stored.

Configure `TELEGRAM_BOT_USERNAME` (without `@`) to produce an HTTPS `t.me` start
link; otherwise `deep_link` is null and `configured` is false. This flag denotes
link configuration, not bot connectivity. Issuing an invitation makes no network call.
`paired` is false at issuance; binding a chat is the separate T9/T10 webhook workflow.

Apply `0003_telegram_invitations.sql` through the migration runner. Invitations
expire after 24 hours and store only a SHA-256 token hash. A domain-separated HMAC
of the random ULID, keyed by `DEV_AUTH_SECRET`, lets retries return the pending
code without persisting it. Only one outstanding invitation per member and role
is allowed; expired rows are retired (`used_at` set, `used_by_chat_id` null).
Concurrent issuers retry after a unique-key conflict and return the winning code.

The internal `pairing.consume` helper uses an atomic conditional UPDATE, records
usage, and rejects expired, unknown or already spent codes. It is ready for T10;
there is no public endpoint to submit a chat ID. Codes, names and chat IDs are
absent from logs. The optional Postgres suite above also covers invitation replay,
expiry and single use; CI's `Enrollment and pairing (Postgres)` job runs it on PRs.

## Telegram contacts and notification ledger (DB-01 / T9)

Storage only: no route, webhook or dispatcher exists yet, and `openapi.json` is unchanged.
Apply `0008_telegram_bindings_and_ledger.sql` then `0009_contacts_telegram_alignment.sql`
through the migration runner. `contacts`, `notification_deliveries` and `checkin_instances` are
created by T6's `0004_profile_enrollment_support.sql`; `0009` makes `contacts.phone_e164` and
`relationship` nullable (a relative arrives by `/start` before anyone knows their number), adds
the E.164 `CHECK` (NULL passes) and adds `checkin_instances.incident`. The profile write still
requires a phone and a relationship for the contacts it saves.

| table | holds |
|---|---|
| `contacts` | a relative or caregiver of a member (T6 table): `role` (`family_member`, `caregiver`), name, optional E.164 phone, sharing and opt-in flags. One per `(member_ref, role)`; the phone is unique. |
| `telegram_chat_bindings` | one private chat per contact. `chat_ref` is the only value other services see. |
| `telegram_updates` | one row per Telegram `update_id`; the primary key is the replay guard. Only a payload hash is kept. |
| `notification_deliveries` | the ledger. `dedupe_key` is unique; `status` is one of `pending`, `sent`, `failed`, `skipped_unauthorized`, `invalidated`, `delivery_unknown`. |
| `delivery_attempts` | one row per attempt, unique on `(delivery_id, attempt_no)`. |
| `checkin_instances` | one daily check-in per `(member_ref, local_date)`; `reply_choice` is `ok`, `contact_me` or empty. |

`chat_id` (Telegram's identifier) never leaves the dispatcher. Services read a binding with
`telegram_bindings.get_binding_for_contact`, which returns a `ChatBindingView` with `chat_ref`
and no `chat_id`. Only `telegram_bindings.chat_id_for_dispatch_only` returns it, and not for an
unknown, unverified or revoked binding. `chat_ref` is `cref_` plus random bytes, so it cannot be
computed from a `chat_id`. The model `repr`, the API views and the OpenAPI snapshot never carry
`chat_id`; tests check all three.

None of these tables stores message text, a transcript or health data: errors are short codes
(`last_error_code`, `error_code`, `outcome`) and a test lists the only allowed columns. Allowed
values are `CHECK` constraints, not PostgreSQL enums. The E.164 pattern is written
`^[+][1-9][0-9]{6,14}$` because SQLAlchemy renders a backslash in a literal as two.

`tests/postgres_telegram_check.py` replays the same constraint tests on real PostgreSQL
(`TEST_POSTGRES_URL`, as for the intake check) after applying every migration twice. CI's
`Enrollment and pairing (Postgres)` job runs it.

## Telegram webhook (DB-01 / T10)

`POST /telegram/webhook` is the path registered with Telegram's `setWebhook` (call it with
`secret_token` set to `TELEGRAM_WEBHOOK_SECRET`). It always answers `{"ok": true}` once the
secret is accepted, so that Telegram never redelivers an update in a loop.

- **Secret.** `X-Telegram-Bot-Api-Secret-Token` is compared in constant time before the body is
  read or the database opened. A wrong or missing header, or a server without
  `TELEGRAM_WEBHOOK_SECRET`, gets 403 and nothing is written or sent.
- **Replay guard.** The `update_id` row of `telegram_updates` is written in the same
  transaction as the effects. If the request fails before the commit, the row is rolled back
  and Telegram's redelivery is processed. After the commit the status is `processed`,
  `ignored` (no message to answer) or `send_failed`. Only a hash of the payload is stored.
- **Commands (private chats only).** `/start <code>` consumes the single-use invitation,
  creates the `family_member` contact (`uses_telegram`, `recipient_opt_in`: starting the bot
  from the invitation is the relative's own opt-in) and the chat binding in one transaction.
  `/stop` sets `revoked_at` and `recipient_opt_in=false`; a new invitation links the same
  contact again. `/aide`, an unknown command and free text get a fixed help text, never an
  echo. `/frequence` replies that the setting is not available yet: no table holds a
  frequency. In a group, supergroup or channel a command is refused and links nothing.
- **Replies.** Every branch sends one fixed French reply through `TelegramSender`.
  `TELEGRAM_DISPATCH=dry_run` (default) sends nothing; `live` needs `TELEGRAM_BOT_TOKEN` and the
  API refuses to start without it. A failed send is recorded and still acknowledged.
- **Privacy.** The chat id, message text, payload, invitation code, bot token and webhook secret
  are never logged, stored (apart from the binding's `chat_id`) or returned.

## Atomic enrollment profile (DB-01 / T6)

`PUT /v1/members/{ref}/profile` remains a full replacement. It accepts additive
`birth_date` (ISO date), `intake_case` (`independence_status`, `entered_by_role`,
`submitted_at` with timezone, `evidence_ref`), and `consent` (boolean
`participation` and `notification_permission`). Missing declarations/consent cancel
enrollment; omitted fields are cleared. An exact birth date takes precedence over
legacy `birth_year`; a year-only interval must fit entirely within 70–100.

Each successful write versions intake and consents, supersedes the prior decision,
and returns an additive `screening_decision` summary. Idempotency replay does not
create another version. CANCEL invalidates planned/failed check-ins and
pending/failed notifications in the same transaction, preserving final deliveries.

`contacts` accepts up to two entries, one per `family_member` / `caregiver` role,
with `full_name`, `relationship`, E.164 `phone_e164`, `uses_telegram`,
`sharing_authorized`, and optional `sharing_scope`. Recipient opt-in is never
accepted from this request. `structured_medications` accepts `generic_name`,
`strength_text`, and structured `orders` (`frequency_type`, `times_per_day`,
`quantity_value`, `quantity_unit`, `local_times`). This clinical demo path requires
`synthetic_demo: true`; the medications table additionally enforces `CHECK (synthetic)`.
Orders start as `needs_verification`. Omission sets `home_list_status=unknown`,
an empty list sets `explicitly_empty`. The existing legacy profile fields remain
compatible. T3's image fix is required to ship the shared `screening` package.

Migration `0004_profile_enrollment_support.sql` adds only the contact, medication,
check-in and notification tables needed by this write; dispatcher/webhook work
remains T9–T11. Real PostgreSQL API checks run in `tests/postgres_intake_check.py`.

Removing a contact detaches it from delivery history (`ON DELETE SET NULL`),
so cancellation can invalidate pending deliveries without a foreign-key error.
A contact phone already assigned to another member returns a fixed 409 response
and rolls back the whole replacement. Profile deletion clears the full birth date.

### DB-01 / T7 — internal voice handoff

`GET /v1/internal/members/{ref}/handoff` requires `X-Internal-Api-Token`, compared
in constant time with `INTERNAL_API_TOKEN` (secret, 32–256 characters). Missing,
unconfigured and incorrect tokens return 401 before database access. Member
bearer tokens do not authorize this endpoint.

A current PASS and current valid `voice-handoff/1.0` row are required. The
participant reference must match and voice readiness follows the shared screening
contract (currently English voice, voice method enabled, unpaused). Missing,
cancelled, superseded, unsupported or invalid handoffs return 404. Unknown fields
are rejected recursively, never reflected. Every profile edit supersedes the
old handoff; an enrollment publisher must write a fresh one before voice resumes.
Only opaque medication/contact plan references cross this boundary.

### DB-01 / T8 — fictional enrollment seed

After applying migrations, run `python -m scripts.seed_demo` from `backend/` with
`DATABASE_URL` targeting a disposable or explicitly approved demo database.
This command is not run by API startup and never sends Telegram or model calls.
It imports the repository's deterministic ten fictional participants and uses
the fixture reference date, producing 7 PASS, 3 CANCEL, 20 contacts, 20 consent
rows and 7 strict voice handoffs. It stores administrative enrollment data only;
notes, wearable readings and clinical medication contents are left for later seeds.

All rows written in `members`, `member_preferences`, `intake_cases`, `consents`,
`screening_decisions`, `voice_handoffs`, and `contacts` carry `synthetic=true`.
Migration `0005_synthetic_enrollment.sql` adds these non-null flags with a false
default for ordinary/existing rows; earlier migration files remain unchanged.
The seed commits atomically, skips already seeded members without making new
versions, and refuses an overlap with any non-synthetic member before writing.
No live Telegram binding or recipient opt-in is fabricated. The command logs
counts only. Rerunning after manual edits preserves those edits.

### DB-01 / T12 — durable voice metadata

Migration `0006_voice_state.sql` creates `voice_sessions`, `voice_events`,
`voice_event_actions`, and synthetic-only `symptom_reports`. Events contain only
routing/session metadata and opaque references: no utterance text, transcript,
audio or generated speech. The exact column allowlist is tested. PostgreSQL CHECKs
restrict session states, event speaker/source, quality and synthetic clinical
reports; actions have unique event/type/role and deduplication keys. No voice
runtime is deployed by this migration.


### DB-01 / T13 — internal patient speech events

`POST /v1/voice/events` requires the same `X-Internal-Api-Token` as handoff reads.
It accepts only declared `patient-speech-event/1.0` keys (text capped at 1000
characters, timezone-aware timestamp). Text is transient and never reflected or
persisted; additional fields such as `transcript` are rejected in 422 responses.
Semantic refusals return `accepted=false` with distinct codes: `partial_transcript`,
`speaker_not_patient`, `not_patient_microphone`, `session_not_bound_to_patient`,
`participant_not_enrolled`. Sessions must already exist, be active and belong to
the participant. The current decision is checked before accepting or replaying.

Accepted events persist route metadata and per-role notification action statuses.
Authorized actions queue a reference-only delivery; no external message is sent
by ingestion, and dispatch must recheck private binding and authorization. The
key is `member_ref|event_id|contact_id|action`. Event IDs are global and replays
are side-effect free; conflicting member/session reuse is rejected. Clinical
reports and raw speech are not inserted by this endpoint.


### DB-01 / T14 — chat state comes from the configured database

With `DATABASE_URL` configured, `/v1/ai/chat` no longer constructs the fictional
`World`. The HMAC demo-token format and `VOICE_DEMO_SECRET` remain unchanged,
but eligible token subjects come from current PASS decisions. Every utterance
loads a fresh, single-member snapshot: strict current handoff, preferences,
contacts and current synthetic medication orders/times. Missing/paused handoff
returns a defined 503; a cancellation revokes the token even for a cached reply.
An active, reference-only `voice_sessions` row binds the demo chat session.

Only verified structured orders supply a schedule. Unverified orders remain
flagged; medicines from another member or superseded orders cannot enter the
snapshot. The current-order recording date is the earliest display date; this
synthetic-only schema does not yet carry separate prescription effective dates.
Raw speech and generated replies are not written to the database. Database read
failures return `database_unavailable` (503) and roll back the request. Failed
transactions discard the reply cache before a retry; there is no fallback to a fictional record.

Without `DATABASE_URL`, the legacy offline fixture remains available for the
demo and regression tests. Turn clarification/reply caches remain process-local;
durable turn-state recovery is outside this task. The database contact adapter
never fabricates a private Telegram binding from opt-in flags: notifications
remain unauthorized until the T9/T11 binding/dispatcher integration is connected.
This branch uses the contact/order tables already supplied by T6–T8 and does not
merge or modify the separate T9 branch.


### DB-01 / Phase E — retrieval state (T15–T17)

Migration `0007_rag_state.sql` (it leaves `0006` free for the voice-state migration of
Phase D) adds `policy_documents`, `policy_passages`, `intake_notes`, `note_passages`,
`rag_runs`, `extracted_facts`, `fact_evidence` and `model_calls`. `intake_notes` has
`CHECK (synthetic)`: a real note cannot be stored. `model_calls` has no prompt or reply
column, and `rag_runs.error_type` holds an exception class, never its message.

After `scripts.seed_demo`, run `python -m scripts.seed_rag` from `backend/` with
`DATABASE_URL` targeting a disposable or explicitly approved demo database. It loads
`screening/policy/pilot_policy.v1.json` and the ten invented notes, with a SHA-256
checksum for each, and calls no service. A rerun adds nothing. A policy version or a
note reference whose source text changed is refused with `source_drift` instead of
being overwritten, because stored spans are offsets into those exact words.

`app.services.rag.run_extraction(session, member_ref, adapter)` reads the member's
passages from the database (the query is scoped to that `member_ref`), extracts facts
with the given adapter and records the run: `rag_runs.mode` is `offline_fixture`,
`hosted` or `none` as the adapter reports it. A hosted run adds one `extract` row to
`model_calls` when passages were sent. No route calls it yet.
