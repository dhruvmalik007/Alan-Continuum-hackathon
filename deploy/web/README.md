# continuum-patient-web — Qovery PWA

The phone-facing deployment of the React Native patient app. Expo exports the
web build, nginx serves it, and the PWA layer makes it installable from a phone
browser.

## Build and run locally

```bash
docker build -f deploy/web/Dockerfile -t alf-pwa:local .
docker run --rm -p 8081:80 alf-pwa:local
open http://localhost:8081/install
```

## Qovery target

| | |
|---|---|
| Organization | Qovery x Alan x AWS Hackathon |
| Project | team-Continuum |
| Environment | production |
| App | continuum-patient-web |
| Git branch | feat/mob-01-rn-onboarding |
| Dockerfile | `deploy/web/Dockerfile` |
| Port | 80 (HTTP, public) |
| Health check | `GET /healthz` |
| Runtime | nginx:alpine, 1 instance |
| Install format | PWA only (no APK) |

Qovery builds from git; there is no repository manifest. The app is created
through the Qovery API and auto-deploys on pushes to the branch.

## Live deployment

- **App:** https://zc071cb09-zaa9215a0-gtw.z3bfa4a28.rustrocks.me
- **Install page:** https://zc071cb09-zaa9215a0-gtw.z3bfa4a28.rustrocks.me/install
- **Health:** https://zc071cb09-zaa9215a0-gtw.z3bfa4a28.rustrocks.me/healthz
- **Qovery app:** `continuum-patient-web` (production); auto-deploys the branch head

## Routes

- `/` — patient app (Expo web, React Native screens)
- `/install` — iPhone/Android install instructions and install prompt
- `/manifest.webmanifest`, `/sw.js`, `/icon-192.png`, `/icon-512.png` — PWA
- `/healthz` — Qovery health check

## API mode

The image is built with `EXPO_PUBLIC_DEMO=1` and an empty
`EXPO_PUBLIC_API_URL`, so onboarding is fully usable on the phone without the
backend. When BE-00 lands, rebuild with:

```dockerfile
ENV EXPO_PUBLIC_DEMO=
ENV EXPO_PUBLIC_API_URL=https://<backend-url>
```

The build-time env is inlined by Expo; changing it requires a new image/build.
