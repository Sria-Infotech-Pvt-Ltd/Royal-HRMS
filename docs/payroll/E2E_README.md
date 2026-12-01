# Browser (end-to-end) tests for the payroll screens

These tests open a real Chrome, sign in as each kind of person, use the Payroll setup screens like a human tester, and then check the
**database** (and the server's answer for blocked actions). They use **fictional data only** (`@e2e.example.com`, codes `E2E001`...).
They never touch `hrms_dev` or production.

## One-time setup

1. A separate Postgres database named `hrms_e2e` (the data command refuses to run on any database whose name does not contain `e2e`).
2. `DATABASE_URL` = the same URL as `backend/.env` but ending `/hrms_e2e`; then `python manage.py migrate`.
3. Chrome installed (the tests use `channel: "chrome"`); `npm install` in `frontend/` (adds `@playwright/test`).

## Start the throwaway servers

Backend (Django, no Redis so background jobs run in-process):

```
cd backend
set DATABASE_URL=<.../hrms_e2e>   set REDIS_URL=
python manage.py runserver 127.0.0.1:8012 --noreload
```

Frontend (its own build folder, so it does not clash with your own dev server):

```
cd frontend
set NEXT_DIST_DIR=.next-e2e  set NEXT_PUBLIC_API_URL=http://localhost:8012  set INTERNAL_API_URL=http://localhost:8012
npx next dev -H localhost -p 3100
```

Restart the backend after changing backend code (it runs with `--noreload`); the frontend reloads by itself. `next dev` edits
`tsconfig.json` (adds `.next-e2e` types): run `git checkout frontend/tsconfig.json` before committing.

## Data commands (backend)

```
python manage.py e2e_payroll_data load            # roles, people, components, structure, assignments, settings (safe to repeat)
python manage.py e2e_payroll_data load-tax        # Phase 4: fictional slabs, window, income tax structure, three taxpayers
python manage.py e2e_payroll_data reset           # empty the e2e database, then load
python manage.py e2e_payroll_data clear-payroll   # remove entries, slips and additional salary only
python manage.py e2e_payroll_data query <what>    # JSON the tests use to read the database back
```

Password for every account: `E2eTest#123`. Accounts: `e2e-admin`, `-admin2` (payroll.edit), `-approver`, `-approver2` (payroll.approve),
`-approveronly` (payroll.approve without view), `-hr` (payroll.view), `-employee` (an ordinary employee), `-nopayroll`, `-taxhr`
(tax proof reviewer), `-taxemp` (a taxpayer).

## Run

```
cd frontend
npx playwright test                     # everything; starts from a reset database
E2E_KEEP=1 npx playwright test tax -g "slip shows"   # re-run one test on the data the last run left
python e2e/make_report.py               # writes docs/payroll/TEST_REPORT.md
```

Expected slip figures are worked out by hand in `frontend/e2e/expected.ts` (never copied from the engine). Screenshots of every tab
(light/dark, desktop/phone) land in `frontend/e2e/.results/shots/` (not committed).

## Files

`e2e/helpers.ts` (logins, direct API calls, database reads), `globalSetup.ts`, `expected.ts`, and the specs: `entry`, `masters`, `slips`,
`tax`, `roles`, `visual`, `exploratory`, `smoke`.
