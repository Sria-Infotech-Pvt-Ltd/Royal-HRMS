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

## Target practice (team brief)
> Merged from the team brief (aira-claude-team, 29 Nov 2026). It was written for a multi-tenant product: AIRA today is one
> company per installation, so read "tenant" as that installation and, inside it, branch / reporting-line scope. Paths, tables
> and tools named below that do not exist yet (a `statutory_rates` table, `tests/security/cross_tenant/`, `docs/adr/`, SSO, MFA)
> are targets, not current code. Where this section and the code-based section above disagree, the section above describes what
> exists today; this one describes where it should go.

## Environments
| Env | Purpose | Data | Who deploys |
|---|---|---|---|
| local | development | synthetic | developer |
| staging | QA, UAT, pentest | synthetic, production-like volume | CI on merge to main |
| production | tenants | real | CI on tagged release, manual approval |

## Release gate (all must pass)
1. Unit and integration tests green; payroll golden tests (fixed inputs, fixed expected payslips) unchanged unless the change intends it.
2. `tests/security/cross_tenant/` suite: zero failures.
3. security-architect review on any auth, tenancy, PII or payroll change.
4. auditor findings: no open High or Critical.
5. DB migration is backward compatible (expand, migrate, contract). No destructive migration in the same release as the code that stops using the column.
6. Release notes list any statutory rule change with its effective date.
7. Payroll freeze: no production release in the payroll processing window (default: 25th to 5th) unless it is a hotfix approved by the payroll lead.

## Release steps
1. Tag release; CI builds immutable artifact; record version and migration list.
2. Snapshot production DB (verify snapshot completes).
3. Run migrations (expand step).
4. Deploy with rolling or blue-green; health checks on login, payslip view, leave apply, payroll compute (dry run on a test tenant).
5. Smoke test on the internal SRIA tenant.
6. Monitor error rate and latency for 30 minutes; then mark released.

## Rollback
- Trigger: error rate doubles, any cross-tenant data exposure, payroll calculation diff on golden tests, login failure.
- Code: redeploy previous artifact.
- Data: because migrations are expand-first, old code runs on the new schema. Restore from snapshot only for data corruption, after the incident lead decides.
- Any suspected data exposure: follow the incident response section of `security-review-checklist` immediately.

## New tenant provisioning
1. Signed contract and DPA (data processing agreement) on file.
2. Create tenant, region India, encryption keys generated.
3. Configure entities, states, statutory registration numbers (PF, ESI, PT, TAN), pay groups, leave policies, calendars (functional-architect checklist).
4. SSO setup if required; MFA enforced for HR admin and payroll roles.
5. Data migration per `employee-data-migration`.
6. Parallel payroll: run AIRA alongside the client's current payroll for at least one month (two preferred). Go live only when net pay, PF, ESI, PT and TDS match for every employee or every difference is explained and signed off.
7. Go-live sign-off: client HR head, client finance, SRIA delivery lead.

## Backups and DR
- Point-in-time recovery enabled; daily snapshot retained per policy.
- Monthly restore test into an isolated environment; record time to restore. Target RPO and RTO stated in the client contract.
