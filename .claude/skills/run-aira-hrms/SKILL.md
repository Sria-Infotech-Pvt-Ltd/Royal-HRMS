---
name: run-aira-hrms
description: Run, start, preview or screenshot AIRA HRMS locally - Django backend + Next.js frontend with a throwaway Postgres in Docker and 100 demo employees - then sign in and take screenshots of any page with a headless-Chrome driver. Use to preview a UI change before deploying, check a page renders, or measure the top bar.
---
# Run AIRA HRMS locally

Paths are relative to the repo root. Verified on macOS (Apple silicon) with Docker Desktop, uv and Node 24; not on Linux.

`setup.sh` builds and starts everything with its OWN database and settings (it never edits `backend/.env` or touches a real
database); `driver.mjs` signs in with headless Chrome and screenshots pages.

## Prerequisites
Docker Desktop running (`open -a Docker`), `uv` (Python 3.13 is fetched by uv), Node + npm, Google Chrome installed (the driver uses
`channel: "chrome"`).

## Run (agent path)
```bash
.claude/skills/run-aira-hrms/setup.sh                       # first run ~1.5 min (+ npm ci if frontend/node_modules is missing)
node .claude/skills/run-aira-hrms/driver.mjs /dashboard /dashboard/employees /dashboard/org-chart
```
`setup.sh` ends with `backend 200`, `frontend 200` and `==> ready`. The driver prints one line per page:
```
/dashboard  ->  $TMPDIR/aira-run/shots/dashboard.png   left rail: Home, Me, Inbox, Finance, Org, Engage, Hire, Perform, Time, Payroll, Apps
```
Screenshots: `$TMPDIR/aira-run/shots/<page>.png` (1600x900 viewport) and `<page>-topbar.png` (top 52px). Read the PNG to look at it.
Options: `--width 1440` (viewport width), `--scale 2` (sharper close-ups), `--height 2800` (taller viewport: the app
scrolls inside its own container, so Playwright's fullPage does not capture below the fold), `--dark` (dark colour scheme). Other logins: `AIRA_EMAIL=... AIRA_PASSWORD=...`.

Stop everything (servers + database container):
```bash
.claude/skills/run-aira-hrms/setup.sh stop
```
Re-running `setup.sh` reuses the venv and the database container; the demo seed continues where it stopped.

## Run (human path)
After `setup.sh`, open http://localhost:3000 and sign in as `preview-admin@example.com` / `Preview@12345` (superuser).
Logs: `$TMPDIR/aira-run/backend.log`, `frontend.log`. The frontend hot-reloads, so edits show without restarting.

## Tests
```bash
cd frontend && npx --no-install tsc --noEmit -p . && npx --no-install vitest run
```
Backend (needs its own Postgres; this is how the full suite was run green, 4190 tests, ~11 min):
```bash
docker run -d --name aira-test-pg -e POSTGRES_USER=aira -e POSTGRES_PASSWORD=aira -e POSTGRES_DB=aira_test -p 55432:5432 postgres:16
cd backend && SECRET_KEY=ci-test-secret-key-not-for-production-use DEBUG=True \
  FIELD_ENCRYPTION_KEY=PLKNukCgrZlA0FdDISEkbmOp6U912HDAXRmDacwioE8= FIELD_INDEX_HMAC_KEY=ci-test-hmac-key-not-for-production-use \
  IMAGEKIT_PUBLIC_KEY=ci-test-public-key IMAGEKIT_PRIVATE_KEY=ci-test-private-key IMAGEKIT_URL_ENDPOINT=https://ik.imagekit.io/ci-test \
  DATABASE_URL=postgres://aira:aira@localhost:55432/aira_test DB_SSL_MODE=disable \
  REDIS_URL= SARVAM_API_KEY= PROJECT_BUDGET_API_BASE_URL= PROJECT_BUDGET_API_KEY= \
  "$TMPDIR/aira-run/venv/bin/python" manage.py test --noinput --parallel 4
```

## Gotchas
- **`backend/.env` is always read** and points at `localhost:5432/hrms_dev` with a Redis URL. django-environ never overrides a
  variable that is already set, so setting it (even to empty, e.g. `REDIS_URL=`) in the environment wins. Without `REDIS_URL=`
  every cache call tries Redis and Celery expects a broker.
- **`DEBUG=False` turns on `SECURE_SSL_REDIRECT`**: every plain-http request, including the Django test client's, gets a 301.
  Local runs and tests need `DEBUG=True` (the test runner still forces `settings.DEBUG=False` internally).
- **Use `localhost`, never `127.0.0.1`** (cookies are set for one host only; sign-in silently loops otherwise).
- `seed_demo_workforce` refuses to run without `--confirm-demo-server` and an admin (`--actor-email`); it writes only
  `@example.com` people. The demo persona passwords are not printed; use the preview admin.
- The company logo is just a recorded path to the file already on ImageKit (`company/Sria_Logo_3kZ8wrk_T.png`); nothing is uploaded.
- Under the test runner ImageKit is offline (`settings.IMAGEKIT_OFFLINE`); in the preview it is real, so do not upload files you
  would not want on the company's ImageKit account.
- From 768px up the pages are in the left rail (`components/dashboard/NavRail.tsx`, grouping in `lib/navRail.ts`) and the
  driver prints its sections. Below 768px the rail is hidden and the top bar's links collapse into a "Menu" button when they
  do not fit (measured in `TopNavLinks.tsx`); use `--width 390` to check the phone layout.
- `python -I manage.py ...` fails with `No module named 'config'` (isolated mode drops the current directory from the path).
- In zsh, `$VAR` holding several test module names is NOT split into words; list them literally or use bash.

## Troubleshooting
| Symptom | Fix |
|---|---|
| `Docker is not running` / `failed to connect to the docker API` | `open -a Docker`, wait ~30 s, run `setup.sh` again |
| Backend tests: hundreds of `InterfaceError('connection already closed')` | Postgres container restarted mid-run (Docker Desktop had just started). Recreate the container and run again; `--parallel 4` was stable |
| Backend tests: `AttributeError: 'HttpResponsePermanentRedirect' object has no attribute 'data'` / `301 != 200` | `DEBUG=False`; export `DEBUG=True` |
| `setup.sh | tail` never returns | an old copy without `exec`/`< /dev/null` on the server start lines; servers kept the pipe open |
| Port 3000 still busy after stop | `next dev` runs its server as a grandchild; `setup.sh stop` frees ports 8000/3000 by listener |
