# Payroll test report

Generated 2026-12-01 17:04 from `frontend/e2e/.results/results.json`. Fictional data only.

## Totals

| Suite | Run | Passed | Failed | Skipped |
|---|---|---|---|---|
| Browser (Playwright, human-style) | 56 | 56 | 0 | 0 |
| Backend (Django, apps.payroll + permission tests) | 448 run, 448 passed, 0 failed | | | |
| Frontend unit (vitest i18n + payroll setup) | 17 run, 17 passed, 0 failed | | | |

How it runs: see `docs/payroll/E2E_README.md`. Each browser test signs in as a real role, uses the screen like a person, and then checks the database (and the server's answer for blocked actions). Expected figures come from `frontend/e2e/expected.ts` (worked out by hand, not read from the engine).

## Smoke

Steps for each case are in `frontend/e2e/smoke.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| Payroll Admin opens Payroll setup and the e2e database is loaded | PASS | as expected | 8.6s | - |

## Masters (components, structures, assignments, periods, slabs, settings, additional salary)

Steps for each case are in `frontend/e2e/masters.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| empty required fields show the exact messages | PASS | as expected | 8.6s | - |
| invalid abbreviation and unreadable formula are refused with their messages | PASS | as expected | 9.4s | - |
| a duplicate abbreviation is refused | PASS | as expected | 2.1s | - |
| special characters and unicode in the name are stored as text, never run | PASS | as expected | 9.4s | - |
| a fixed component takes boundary amounts: decimals, zero, huge and negative are checked | PASS | as expected | 8.2s | - |
| editing keeps the abbreviation locked and saves the new name | PASS | as expected | 8.3s | - |
| a viewer (payroll.view only) can open a component but has no Save or New button | PASS | as expected | 5.7s | - |
| create, add rows, reorder, save, submit; then it is locked and copied as a new version | PASS | as expected | 22.4s | - |
| a duplicate code is refused and a structure with no rows cannot be submitted | PASS | as expected | 9.9s | - |
| cancel structure retires it | PASS | as expected | 8.3s | - |
| empty form: the server's messages appear next to the fields | PASS | as expected | 2.3s | - |
| boundary base amounts: negative, zero and text are refused; a normal one saves as a draft, then submits | PASS | as expected | 21.8s | - |
| cancelling a submitted assignment | PASS | as expected | 8.7s | - |
| a period needs a name and dates; end before start is refused; a valid one is stored | PASS | as expected | 13.4s | - |
| an income tax slab opens, takes edits and saves | PASS | as expected | 1.0s | - |
| the payment days divisor can be changed, saved and is read back; the other settings keep their values | PASS | as expected | 14.9s | - |
| a viewer sees the settings but cannot change them | PASS | as expected | 1.3s | - |
| add a bonus as a draft, submit it, then cancel it | PASS | as expected | 19.8s | - |

## Payroll entry (bulk run)

Steps for each case are in `frontend/e2e/entry.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| pre-run report lists codes and counts only, before any slip exists | PASS | as expected | 17.9s | - |
| dates are validated on the screen and by the server | PASS | as expected | 7.0s | - |
| create entry, run it, one employee fails, the rest get the right slips | PASS | as expected | 54.1s | - |
| a second entry for the same period is refused; the preparer cannot submit | PASS | as expected | 12.7s | - |
| the approver must tick the confirmation for the failed employee before submit | PASS | as expected | 22.1s | - |
| cancelling a submitted entry: payroll.edit alone is refused; a different approver can, with a reason | PASS | as expected | 33.1s | - |

## Salary slips and payslip PDF

Steps for each case are in `frontend/e2e/slips.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| calculate a slip for one employee on the screen and open it | PASS | as expected | 8.9s | - |
| the payslip PDF carries the same figures | PASS | as expected | 7.3s | - |
| a submitted slip cannot be recalculated; it can be cancelled | PASS | as expected | 22.3s | - |
| additional salary adds to a slip, and a 'replace' amount overwrites the calculated one | PASS | as expected | 17.6s | - |
| Shadow comparison and CTC conversion open; their action buttons wait for a choice | PASS | as expected | 1.9s | - |

## Income tax (Phase 4)

Steps for each case are in `frontend/e2e/tax.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| the slab editor shows the rebate and surcharge and saves a change | PASS | as expected | 9.0s | - |
| invalid surcharge and rebate values are refused with a message | PASS | as expected | 2.7s | - |
| previous employer income: validation, save and the stored values | PASS | as expected | 17.0s | - |
| declaration window: a closing date before the opening date is refused; the regime lock date saves | PASS | as expected | 9.2s | - |
| an employee cannot change their regime after the lock date | PASS | as expected | 5.0s | - |
| the year of slips: each month's tax, and the total is exactly the annual tax | PASS | as expected | 64.1s | - |
| the slip shows the tax computation sheet | PASS | as expected | 1.4s | - |
| a mid-year joiner's previous employer income and tax are in the projection | PASS | as expected | 5.7s | - |
| exemption proofs: HR must give a reason to reject, cannot approve more than declared, and can approve less | PASS | as expected | 68.1s | - |
| after the proof cut-off only the approved amount counts: tax rises in the remaining months and the year adds up | PASS | as expected | 78.4s | - |
| who can see or change tax data is enforced by the server | PASS | as expected | 18.2s | - |

## Roles and server-side permissions

Steps for each case are in `frontend/e2e/roles.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| every role gets exactly the answer it should from the server | PASS | as expected | 51.3s | - |
| a writer who is allowed gets a normal answer, not a refusal | PASS | as expected | 0.8s | - |
| the screen follows the permission: viewer, approver and admin see different buttons on Payroll entry | PASS | as expected | 5.0s | - |
| an employee or a person without payroll access does not get the setup data | PASS | as expected | 9.5s | - |

## Looks: light/dark, desktop/phone, translations

Steps for each case are in `frontend/e2e/visual.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| every tab looks right in light mode at desktop width | PASS | as expected | 27.5s | - |
| every tab looks right in light mode at phone width | PASS | as expected | 23.1s | - |
| every tab looks right in dark mode at desktop width | PASS | as expected | 24.3s | - |
| every tab looks right in dark mode at phone width | PASS | as expected | 23.9s | - |
| in Hindi no tab shows untranslated interface text | PASS | as expected | 33.0s | - |

## Exploratory pass

Steps for each case are in `frontend/e2e/exploratory.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| double-clicking Create entry makes one entry, not two | PASS | as expected | 10.5s | - |
| double-clicking Create slips creates each slip once | PASS | as expected | 17.9s | - |
| refreshing the page keeps the entry; the browser Back button leaves the screen without errors | PASS | as expected | 5.5s | - |
| two tabs: cancelling in one, then pressing Create slips in the other, is refused politely | PASS | as expected | 15.8s | - |
| two tabs editing the same component: the later save wins without a warning (observation) | PASS | as expected | 18.7s | - |
| pressing Save twice quickly on a component does not duplicate or break it | PASS | as expected | 7.8s | - |

## Exploratory observations

- **two tabs editing the same component: the later save wins without a warning (observation)**: Two people editing one salary component: the second save silently replaced the first (no 'changed by someone else' warning).

## Key screens

48 screenshots (every tab, light/dark, desktop/phone) are saved in `frontend/e2e/.results/shots/` (not committed).

## Bugs found

| # | Severity | Description | Steps to reproduce | Fixed |
|---|---|---|---|---|
| 1 | medium | A Payroll Admin (payroll.view + payroll.edit) saw an EMPTY employee picker on Assignments, Salary slips and Additional salary, with only "No matches". The picker used the HR employee directory, which needs a different permission, so the screens silently stopped working for a payroll-only user. | Sign in as a user with only payroll.view and payroll.edit, open Payroll setup > Additional salary, click Select an employee and type a code. | Yes. New endpoint /api/payroll/setup/employee-options/ (payroll.view; code and name only) used by all three pickers; backend test added. |
| 2 | medium | The new tab names 'Payroll entry' and 'Tax inputs', and the Tax inputs sections 'Exemption proofs' and 'Declaration windows', had no translation, so they showed in English for every language. The automatic text check missed them because the labels are read from a list in the code. | Switch the language to Hindi and open Payroll setup. | Yes. Translated in all 12 languages (machine-drafted, listed for review); the Hindi browser test now guards every tab. |
| 3 | low | Test tooling, not product: saved logins went stale during long runs (access tokens last 15 minutes and direct API calls do not renew them), and two overlapping test runs on one database corrupted each other. Fixed in the test helpers (sign in again every 8 minutes) and by running one suite at a time. | Run the browser suite for more than 15 minutes. | Yes (test helpers). |

## Final state

56 of 56 browser tests passed, 0 failed, 0 skipped.
