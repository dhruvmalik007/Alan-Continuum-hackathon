# Preview environments (OPS-01 follow-up)

Every pull request against `main` gets its own throwaway Qovery environment and
public URL, so a reviewer can click a PR and hit the running API instead of
reading a diff and guessing.

## How it works

- A `blueprint` environment (project `team-Continuum`, mode `DEVELOPMENT`) holds
  one app — `continuum-api-service`, same image/build as production — with
  `auto_preview: true` and its git branch set to `main`.
- On every PR opened against `main`, Qovery clones `blueprint` into
  `preview-pr-<N>`, deploys the PR branch, and exposes it on its own public URL.
- The blueprint was cloned from `demo-ship`, **not** from `production`.
  `production` carries a Terraform-managed AWS RDS instance
  (`continuum-db-service`, Multi-AZ) — cloning it would provision a second RDS
  instance per preview. The blueprint has no database.
- `HACKATHON_AI_KEY` is overridden at the blueprint's environment scope with a
  placeholder value, so previews don't inherit the real project-wide AI gateway
  key. Preview URLs are public with no auth on `/v1/ai/chat` (see `STACK.md`
  security note), so a working key there would expose the hackathon budget.

## Lifecycle

Preview environments auto-stop 24h after creation. They are not auto-deleted;
run `qovery environment delete --environment "preview-pr-<N>"` once a PR is
closed if you want the resources gone instead of just stopped.

## Caveats

- Preview services have no database — anything that needs Postgres will
  report `db: false` on `/health` and should be tested against `demo-ship` or
  `production` directly instead.
- The AI key placeholder means `/v1/ai/chat` and similar routes will fail
  authentication against the real gateway in a preview; that's intentional.
