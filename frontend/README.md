# ALF — Léa, patient app (React Native)

The patient-facing client for **MOB-01**: install → account → health profile →
microphone/notification permissions → relative invite → home.

It is a deliberate port of the Android template in
`../qvoery_alan_hackathon/moshi-lite/android` (`Login.kt`, `Profile.kt`,
`Home.kt`, `Relatives.kt`, `Tokens.kt`), not a redesign. The French copy,
warm-cream ground, indigo primary and 24 dp cards come from that app.

## Stack

- **Expo SDK 58** + **React Native 0.88** + **TypeScript**
- **Expo Router** with routes under `src/app/` (route groups `(onboarding)` and `(app)`)
- **Zustand** for the onboarding session; **SecureStore** on native (localStorage
  fallback on web only, for review)
- **Expo Audio** for the microphone permission, **Expo Notifications** for reminders
- **Vitest** for the pure domain layer

## Run

```bash
cd frontend
npm install
cp .env.example .env          # optional; the URL stays commented → demo mode
npm run typecheck
npm test
npm start                     # Expo Go / dev client
```

To run against a real backend, uncomment `EXPO_PUBLIC_API_URL` in `.env` (or
export it) and start Expo:

```bash
EXPO_PUBLIC_API_URL=http://127.0.0.1:8000 npm start
```

Android emulator note: `127.0.0.1` is the emulator itself; use
`http://10.0.2.2:8000` for a laptop-hosted API.

## Flow

| Step | Route | What it does |
|---|---|---|
| 0 | `(onboarding)/welcome` | Brand + three-step explanation |
| 1 | `(onboarding)/account` | Name + birth year → `mem_` ref, validated against the API |
| 2 | `(onboarding)/profile` | Optional surgery, weight, mobility, conditions, medications, GP |
| 3 | `(onboarding)/permissions` | Microphone (blocking) and notifications (optional), settings path on denial |
| 4 | `(onboarding)/relative` | Pairing code, copy, Telegram deep link, finish |
| — | `(app)/home` | Greeting, profile/relative summaries, call placeholder (MOB-03) |
| — | `(app)/edit-profile` | Edit the profile after onboarding |

The account step mirrors the Android decision: **no password**. A stable
`mem_` reference is derived from name + birth year with Java's 31-based string
hash, so the RN client and the Kotlin client produce the same reference for the
same patient (`Jeanne / 1942 → mem_7e039585`, tested).

## Integration contract (BE-01 / BE-02)

Base URL: `EXPO_PUBLIC_API_URL`. Every member-scoped call gets a dev bearer token
from `POST /v1/auth/dev` and stores it beside the ref in SecureStore.

| Method | Path | Body | Used by |
|---|---|---|---|
| `GET` | `/v1/members/{ref}/documents` | — | account check; 404 is success |
| `PUT` | `/v1/members/{ref}/profile` | `{ data: {...} }` | profile save |
| `POST` | `/v1/auth/dev` | `{ ref }` | token |
| `POST` | `/v1/relatives/pair` | `{ member_ref, display_name }` | relative invite |

The profile payload matches the Kotlin `PatientProfile.toJson()` keys:
`display_name`, `birth_year`, `weight_kg`, `surgery`, `surgery_date`,
`mobility`, `lives_with`, `conditions[]`, `medications[]`, `gp_name`.

If `EXPO_PUBLIC_API_URL` is empty (or `EXPO_PUBLIC_DEMO=1`), the app runs
**demo mode**: the account check is a no-op and the pairing code is generated
deterministically from the `mem_` reference. The UI says so; it never pretends a
server was reached.

## Structure

```
src/
├── app/                     Expo Router routes only
│   ├── (onboarding)/        welcome, account, profile, permissions, relative
│   └── (app)/               home, profile edit
├── components/ui/           Screen, Button, Card, Field, ChoiceRow, Pill, Notice
├── features/onboarding/     validation, profile fields, progress header
├── services/                api, session, permissions, member, pairing
├── stores/                  Zustand onboarding store
├── theme/                   tokens sampled from the Android app
└── types/                   wire and session types
```

## Verification

```bash
npm run verify        # typecheck + tests + Doctor + Android/web exports + Android parity
```

The screen-by-screen mapping to the Android template is in
[`docs/ANDROID_PARITY.md`](docs/ANDROID_PARITY.md).

`npm test` covers the parts that must not drift:

- Java-compatible `mem_` derivation, including the Kotlin fixture
- account validation (name, four-digit year, realistic range)
- profile → wire payload, including empty-field elision
- deterministic demo pairing code and Telegram deep link
- Android token/copy/route parity (`android-parity.test.ts`)

## Out of scope (next tickets)

- **MOB-02** document picker/upload (PDF/photo analysis UI)
- **MOB-03** voice session, VAD, STT/TTS wiring
- Real Alan SSO instead of the dev token
- App-store / EAS builds
