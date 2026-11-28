# Android template parity (MOB-01)

The React Native onboarding is a port of
`qvoery_alan_hackathon/moshi-lite/android/app/src/main/java/fr/alan/patient`.
This file records what maps to what, so the port can be reviewed without
diffing two languages by eye.

## Screen and state map

| Android source | React Native replacement | What matches |
|---|---|---|
| `ui/Login.kt:52-190` — `LoginScreen` | `src/app/(onboarding)/account.tsx` | Name + four-digit birth year, no password, same subtitle (“Deux informations suffisent. Aucun mot de passe.”), same `15` legal line, validates the reference through the documents route before advancing (`Login.kt:139-143` ↔ `account.tsx:35-39`). |
| `ui/Login.kt:190` — `memberRef` | `src/services/member.ts` | Same Java 31-based string hash and `mem_` prefix; same accent normalisation. Fixture: `Jeanne/1942 → mem_7e039585` (`member.test.ts`). |
| `ui/Profile.kt:51-178` — `ProfileScreen` | `src/app/(onboarding)/profile.tsx` + `src/features/onboarding/ProfileFields.tsx` | Every field is optional and skippable. Same surgery/date, mobility (`seul`/`aide`/`fauteuil`), living arrangement (`seul`/`famille`/`ehpad`), conditions, medications and GP fields. Same privacy line and “Passer cette étape”. |
| `ui/Home.kt:45-164` — `HomeScreen` | `src/app/(app)/home.tsx` | Same greeting, Léa identity card, “Votre infirmière de suivi”, profile summary, “Appeler Léa” and the doctor/15 disclaimer. |
| `ui/Relatives.kt:52-188` — `RelativesScreen` | `src/app/(onboarding)/relative.tsx` | Pairing code shown as `/start CODE`, “Ouvrir Telegram”, paired/waiting status, and the rule that nothing is sent before the relative accepts. |
| `MainActivity.kt:108-224` — first-run state | `src/stores/onboarding.ts` + `src/services/session.ts` + the two route-group layouts | Member ref, display name and profile completion are persisted; a restart goes to home, a fresh install goes to onboarding. SecureStore replaces SharedPreferences on native. |
| `ui/Tokens.kt:16-72` | `src/theme/tokens.ts` | Exact cream ground, indigo primary, ink ramp, badge colours, 4 dp spacing scale, 24/16 dp radii, 48 dp touch target. |

## Deliberate differences

| Difference | Why |
|---|---|
| Welcome screen before account | The ticket asks for an install → account hand-off; the Android app opens directly on login. |
| Permissions step | The whiteboard and MOB-01 require an explicit microphone (blocking) and notification (optional) step. Android asks for the microphone when the call screen opens. |
| Separate account and profile screens | Ticket wording: “set up account → add person”. Android splits the same data across `LoginScreen` and `ProfileScreen`; the RN app keeps the name/year in account and the health fields in profile. |
| Weight field | Required by the MOB-01 ticket; Android’s profile does not collect it. |
| Relative invite is part of onboarding | The whiteboard places “Dr. Relative” setup in the first-run flow; Android exposes `RelativesScreen` from a tab. Pairing semantics are unchanged. |
| Relative summary on home | Android shows a documents summary there; documents are MOB-02, so home shows the relative state instead. |

## Not ported in MOB-01 (explicitly next tickets)

| Android source | Status |
|---|---|
| `ui/Documents.kt` — PDF upload and document list | **MOB-02** |
| `ui/Call.kt` + `subsystem/voice/VoiceLoop.kt` — ASR/TTS call | **MOB-03**: `(app)/call` exists for the web build (speech recognition and voice are the server's); the native recorder is not done |
| `ui/Relatives.kt:238-252` — share toggles and cadence | **BE-06** |
| `ui/Memory.kt`, `ui/Summary.kt`, `ui/ThreadDetail.kt` | Outside onboarding |

## Verification

Run from `frontend/`:

```bash
npm run verify
```

It executes, in order:

1. `npm run typecheck` — `tsc --noEmit`
2. `npm test` — 24 tests, including `android-parity.test.ts` and the Kotlin member fixture
3. `npm run doctor` — Expo Doctor
4. `npm run export:android`
5. `npm run export:web`
6. `npm run verify:parity` — reads the live Android tree (when present) and asserts the tokens, copy, member-hash shape, document probe and route files match. If the sibling Android repo is absent, it prints `SKIP` and exits 0.

The parity script is the direct answer to “does it match the Android template?”. It checks both sources line-for-line on the anchors above; the Vitest suite keeps the same anchors from drifting in CI.
