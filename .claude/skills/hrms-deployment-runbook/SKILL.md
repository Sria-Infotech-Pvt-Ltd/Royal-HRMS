---
name: hrms-deployment-runbook
description: How AIRA HRMS is deployed - environments, the push-to-deploy pipeline, migrations, setting up a new client installation, rollback, and the go-live checklist. Read before deploying, changing deploy.yml or deploy.sh, or preparing a go-live.
---
# AIRA HRMS deployment runbook

Paths are relative to the repo root.

## Environments
| Environment | How it is reached | Deploys from |
|---|---|---|
| Local | `.claude/skills/run-aira-hrms/setup.sh` (Docker Postgres, demo data) | your working tree |
| Production (aira.nxsys.in) | push to branch `New-AI` | `.github/workflows/deploy.yml` -> SSH -> `deploy/deploy.sh` |
| Staging | not set up in this repo yet (the pentester agent expects staging.aira.nxsys.in) | - |

One installation = one company (`Company.objects.first()`); there is no tenant model. A new client is a new installation.

## What a deploy does (`deploy/deploy.sh`)
1. Takes a lock (one deploy at a time), `git fetch` + `git merge --ff-only origin/New-AI` (refuses a diverged checkout).
2. Re-execs itself if `deploy.sh` changed.
3. Installs backend requirements only if `requirements.txt` changed.
4. `manage.py migrate --noinput`.
5. Recalculates recent attendance days saved under an older rule (never fails the deploy).
6. If the frontend changed: `npm ci` (retry once on ENOTEMPTY) and `npm run build`.
7. `collectstatic`, then restarts `aira-web`, `aira-celery`, `aira-celery-beat`, `aira-frontend`, then a health check (HTTP 200 required).
Deploys run on every push to `New-AI` and do **not** wait for the Backend Tests workflow.

## Migrations
- Never edit a pushed migration; `makemigrations --check` runs in CI.
- Data migrations use `get_or_create`. New permission-granting migrations are blocked by `backend/scripts/check_no_permission_migrations.py`.
- **Gap: there is no database backup before `migrate` and no automatic rollback.** Take a `pg_dump` manually before any risky migration.

## Rollback (manual, today)
1. `git revert` the bad commit(s) and push to `New-AI` (the pipeline redeploys).
2. A migration that already ran is NOT undone by a revert: write a forward migration, or restore the pre-deploy `pg_dump`.

## New client installation (checklist)
VPS + PostgreSQL + Redis; systemd units for web, celery, celery-beat, frontend; nginx TLS; `backend/.env` from `.env.example`
(secrets never committed); `migrate`; create the first admin; Settings > Company Info (name, logo, portal URL - invitation links fail
without a valid https portal URL); SMTP in Settings; branches, org units and positions; then data via `employee-data-migration`.

## Go-live checklist
CI green (Backend Tests and frontend tests) · statutory values signed off (`india-payroll-statutory`) · security checklist done
(`security-review-checklist`) · audit controls reviewed (`audit-controls-standard`) · backup and restore tested once ·
SMTP test mail sent · portal URL is https · one payroll cycle run in parallel with the old system and reconciled.
