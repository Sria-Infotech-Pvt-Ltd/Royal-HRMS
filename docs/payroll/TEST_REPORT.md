# Payroll test report

Generated 2026-12-17 11:36 from `frontend/e2e/.results/results.json`. Fictional data only.

## Totals

| Suite | Run | Passed | Failed | Skipped |
|---|---|---|---|---|
| Browser (Playwright, human-style) | 113 | 113 | 0 | 0 |
| Backend (Django, apps.payroll + apps.accounts) | 2090 run, 2068 passed, 0 failed, 22 skipped | | | |
| Frontend unit (vitest lib/i18n) | 11 run, 11 passed, 0 failed | | | |

**How the final browser numbers were produced (2026-12-17):** one long run of all 113 tests degraded part-way (the local Next.js test server started resetting connections), so the final result is each of the 15 spec files run on its own, with both test servers restarted and the database reset before each file. A first long run had 82 passed, 14 failed, 17 not run; every failure was traced to the test setup (an out-of-date saved sign-in in `visual.spec.ts`, two "tabs" that were really two separate browser sessions in `exploratory.spec.ts`, and the server degrading), except one real finding in the product: five report names that were not translated (fixed, see Bugs found). The per-test times and results above are read from the run logs of the final runs. Screenshots and the exploratory observations are not attached to this regenerated report.

How it runs: see `docs/payroll/E2E_README.md`. Each browser test signs in as a real role, uses the screen like a person, and then checks the database (and the server's answer for blocked actions). Expected figures come from `frontend/e2e/expected.ts` (worked out by hand, not read from the engine).

## Smoke

Steps for each case are in `frontend/e2e/smoke.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| Payroll Admin opens Payroll setup and the e2e database is loaded | PASS | as expected | 10.4s | - |

## Masters (components, structures, assignments, periods, slabs, settings, additional salary)

Steps for each case are in `frontend/e2e/masters.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| Salary components › empty required fields show the exact messages | PASS | as expected | 11.1s | - |
| Salary components › invalid abbreviation and unreadable formula are refused with their messages | PASS | as expected | 6.9s | - |
| Salary components › a duplicate abbreviation is refused | PASS | as expected | 1.2s | - |
| Salary components › special characters and unicode in the name are stored as text, never run | PASS | as expected | 6.4s | - |
| Salary components › a fixed component takes boundary amounts: decimals, zero, huge and negative are checked | PASS | as expected | 6.7s | - |
| Salary components › editing keeps the abbreviation locked and saves the new name | PASS | as expected | 6.9s | - |
| Salary components › a viewer (payroll.view only) can open a component but has no Save or New button | PASS | as expected | 5.3s | - |
| Salary structures › create, add rows, reorder, save, submit; then it is locked and copied as a new version | PASS | as expected | 20.9s | - |
| Salary structures › a duplicate code is refused and a structure with no rows cannot be submitted | PASS | as expected | 7.7s | - |
| Salary structures › cancel structure retires it | PASS | as expected | 6.9s | - |
| Assignments › empty form: the server's messages appear next to the fields | PASS | as expected | 1.8s | - |
| Assignments › boundary base amounts: negative, zero and text are refused; a normal one saves as a draft, then submits | PASS | as expected | 18.9s | - |
| Assignments › cancelling a submitted assignment | PASS | as expected | 7.0s | - |
| Payroll periods and tax slabs › a period needs a name and dates; end before start is refused; a valid one is stored | PASS | as expected | 11.4s | - |
| Payroll periods and tax slabs › an income tax slab opens, takes edits and saves | PASS | as expected | 0.7s | - |
| Settings › the payment days divisor can be changed, saved and is read back; the other settings keep their values | PASS | as expected | 11.7s | - |
| Settings › a viewer sees the settings but cannot change them | PASS | as expected | 1.1s | - |
| Additional salary › add a bonus as a draft, submit it, then cancel it | PASS | as expected | 17.4s | - |

## Payroll entry (bulk run)

Steps for each case are in `frontend/e2e/entry.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| pre-run report lists codes and counts only, before any slip exists | PASS | as expected | 16.3s | - |
| dates are validated on the screen and by the server | PASS | as expected | 7.1s | - |
| create entry, run it, one employee fails, the rest get the right slips | PASS | as expected | 52.8s | - |
| a second entry for the same period is refused; the preparer cannot submit | PASS | as expected | 11.7s | - |
| the approver must tick the confirmation for the failed employee before submit | PASS | as expected | 20.6s | - |
| cancelling a submitted entry: payroll.edit alone is refused; a different approver can, with a reason | PASS | as expected | 33.1s | - |

## Salary slips and payslip PDF

Steps for each case are in `frontend/e2e/slips.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| calculate a slip for one employee on the screen and open it | PASS | as expected | 12.2s | - |
| the payslip PDF carries the same figures | PASS | as expected | 2.2s | - |
| a submitted slip cannot be recalculated; it can be cancelled | PASS | as expected | 19.3s | - |
| additional salary adds to a slip, and a 'replace' amount overwrites the calculated one | PASS | as expected | 16.0s | - |
| Shadow comparison and CTC conversion open; their action buttons wait for a choice | PASS | as expected | 2.2s | - |

## Income tax (Phase 4)

Steps for each case are in `frontend/e2e/tax.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| the slab editor shows the rebate and surcharge and saves a change | PASS | as expected | 11.3s | - |
| invalid surcharge and rebate values are refused with a message | PASS | as expected | 2.7s | - |
| previous employer income: validation, save and the stored values | PASS | as expected | 12.2s | - |
| declaration window: a closing date before the opening date is refused; the regime lock date saves | PASS | as expected | 6.9s | - |
| an employee cannot change their regime after the lock date | PASS | as expected | 4.9s | - |
| the year of slips: each month's tax, and the total is exactly the annual tax | PASS | as expected | 58.4s | - |
| the slip shows the tax computation sheet | PASS | as expected | 1.9s | - |
| a mid-year joiner's previous employer income and tax are in the projection | PASS | as expected | 5.6s | - |
| exemption proofs: HR must give a reason to reject, cannot approve more than declared, and can approve less | PASS | as expected | 66.0s | - |
| after the proof cut-off only the approved amount counts: tax rises in the remaining months and the year adds up | PASS | as expected | 78.0s | - |
| who can see or change tax data is enforced by the server | PASS | as expected | 25.7s | - |

## Roles and server-side permissions

Steps for each case are in `frontend/e2e/roles.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| every role gets exactly the answer it should from the server | PASS | as expected | 56.7s | - |
| a writer who is allowed gets a normal answer, not a refusal | PASS | as expected | 1.4s | - |
| the screen follows the permission: viewer, approver and admin see different buttons on Payroll entry | PASS | as expected | 3.0s | - |
| an employee or a person without payroll access does not get the setup data | PASS | as expected | 9.7s | - |

## Looks: light/dark, desktop/phone, translations

Steps for each case are in `frontend/e2e/visual.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| every tab looks right in light mode at desktop width | PASS | as expected | 23.5s | - |
| every tab looks right in light mode at phone width | PASS | as expected | 18.6s | - |
| every tab looks right in dark mode at desktop width | PASS | as expected | 19.2s | - |
| every tab looks right in dark mode at phone width | PASS | as expected | 18.6s | - |
| in Hindi no tab shows untranslated interface text | PASS | as expected | 28.1s | - |

## Exploratory pass

Steps for each case are in `frontend/e2e/exploratory.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| double-clicking Create entry makes one entry, not two | PASS | as expected | 15.3s | - |
| double-clicking Create slips creates each slip once | PASS | as expected | 17.9s | - |
| refreshing the page keeps the entry; the browser Back button leaves the screen without errors | PASS | as expected | 6.2s | - |
| two tabs: cancelling in one, then pressing Create slips in the other, is refused politely | PASS | as expected | 16.3s | - |
| two tabs editing the same component: the later save wins without a warning (observation) | PASS | as expected | 15.6s | - |
| pressing Save twice quickly on a component does not duplicate or break it | PASS | as expected | 6.6s | - |

## Income tax slabs

Steps for each case are in `frontend/e2e/taxslab.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| a new slab with no slab rows filled in is refused | PASS | as expected | 12.1s | - |
| the first slab must start at 0 | PASS | as expected | 1.4s | - |
| a gap between slabs is refused | PASS | as expected | 1.3s | - |
| an overlap between slabs is refused | PASS | as expected | 1.3s | - |
| only the last slab may be open-ended, and a slab must end above its start | PASS | as expected | 1.8s | - |
| tax percent: below 0, above 100, too many decimals and text are refused; 0 and 100 are fine | PASS | as expected | 25.3s | - |
| standard exemption and financial year: negative, text and a duplicate are refused | PASS | as expected | 7.9s | - |
| a valid slab saves, is read back from the database, and can be edited | PASS | as expected | 12.2s | - |
| rows can be removed down to one; a viewer cannot edit | PASS | as expected | 7.7s | - |

## Opening balances (go-live)

Steps for each case are in `frontend/e2e/opening.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| the import needs a month; a file with problems is stored with its report and cannot be approved | PASS | as expected | 11.5s | - |
| an approver cannot approve while problems remain; cancelling needs a reason | PASS | as expected | 18.5s | - |
| a bad file type and a missing file are refused | PASS | as expected | 2.5s | - |
| a clean file: the preparer cannot approve it, a different approver can, and then it is used | PASS | as expected | 33.2s | - |
| go-live in December: April-November from the balances, and the year adds up to the exact annual tax | PASS | as expected | 21.1s | - |
| pull from live payroll: balances are added up from the live payslips and live data is not changed | PASS | as expected | 26.3s | - |
| regime lock: the employee is refused after the lock date; an approver overrides it with a reason that is audited | PASS | as expected | 26.3s | - |
| only payroll.approve may override: a viewer sees why not, and the server refuses editors and employees | PASS | as expected | 15.2s | - |

## Tax proofs

Steps for each case are in `frontend/e2e/proofs.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| the employee's own proof: bad amounts and sections are refused, a good one is stored as pending | PASS | as expected | 18.4s | - |
| HR sees the pending proof and approves it for less than declared | PASS | as expected | 11.2s | - |
| an approved proof cannot be changed by the employee; a reviewed proof cannot be reviewed again | PASS | as expected | 5.4s | - |
| a rejected proof shows the reason, and the employee can send a corrected one | PASS | as expected | 17.5s | - |
| only the HR review permission opens the queue | PASS | as expected | 25.2s | - |

## Shadow comparison and CTC conversion

Steps for each case are in `frontend/e2e/shadow.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| a payroll user not assigned to a branch is told why the list of live cycles is empty | PASS | as expected | 8.2s | - |
| nothing to compare until the new engine has run for the cycle | PASS | as expected | 21.0s | - |
| running the new engine makes shadow slips and lists pay differences apart from tax | PASS | as expected | 16.2s | - |
| income tax differences are in their own labelled section | PASS | as expected | 2.7s | - |
| 'Only differences' off shows the lines that agree; the CSV carries the section | PASS | as expected | 3.5s | - |
| the live payroll data was only read | PASS | as expected | 17.4s | - |
| a viewer has no button to run the engine, and the server refuses them | PASS | as expected | 7.7s | - |
| CTC conversion › the action waits for a structure; converting makes drafts for people with only a CTC record | PASS | as expected | 43.6s | - |
| CTC conversion › a second conversion skips people already converted | PASS | as expected | 15.9s | - |
| CTC conversion › a viewer has no conversion button; the server refuses them too | PASS | as expected | 2.3s | - |

## Accounting: GL mapping, journal, payment, reversal

Steps for each case are in `frontend/e2e/accounting.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| settings: the accounting switch and account codes save and are read back | PASS | as expected | 23.9s | - |
| submitting is refused while a component in use has no account, and the missing ones are listed | PASS | as expected | 22.6s | - |
| GL mapping: accounts are set per component, a bad code is refused, and the Missing marks go away | PASS | as expected | 15.0s | - |
| a viewer can see the mapping but not change it; the server refuses them too | PASS | as expected | 6.6s | - |
| submit posts a balanced accrual with the exact amounts | PASS | as expected | 12.8s | - |
| the Journals screen shows the lines, exports CSV and JSON, and reconciles | PASS | as expected | 19.4s | - |
| the payment entry: debit Payroll Payable, credit Bank; once only; a viewer cannot post | PASS | as expected | 47.9s | - |
| reversal needs a reason and goes payment first; originals stay, marked reversed | PASS | as expected | 44.3s | - |
| cancelling the submitted entry reverses what is still posted, with its reason | PASS | as expected | 13.6s | - |

## Bank transfer file

Steps for each case are in `frontend/e2e/bank.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| the generic NEFT template is there | PASS | as expected | 5.9s | - |
| template editor: bad headers, sources, date format and file name are refused with their messages | PASS | as expected | 7.4s | - |
| a viewer or an editor cannot change templates in a way the server accepts without permission | PASS | as expected | 10.1s | - |
| the preview masks every account number and says who is left out | PASS | as expected | 1.9s | - |
| generating needs payroll.approve; the file holds the full numbers, the screen and the log never do | PASS | as expected | 20.6s | - |
| a second version needs a reason | PASS | as expected | 13.1s | - |
| the download link works again for approvers and is refused for everyone else | PASS | as expected | 13.9s | - |
| a bank file cannot be made for an entry that is not submitted | PASS | as expected | 1.5s | - |

## Payroll reports and exports

Steps for each case are in `frontend/e2e/reports.spec.ts`.

| Test case (what should happen) | Result | Actual | Time | Screenshot |
|---|---|---|---|---|
| Payroll Register: employee by component, with totals | PASS | as expected | 5.5s | - |
| Salary Component Summary | PASS | as expected | 1.7s | - |
| Bank Remittance shows masked accounts and who is left out and why | PASS | as expected | 1.6s | - |
| Tax Deduction Summary has a column for the month | PASS | as expected | 1.1s | - |
| Attendance vs Payment Days agrees for slips made from the leave records | PASS | as expected | 1.7s | - |
| filters: branch, department and designation narrow the report; an impossible filter shows nothing | PASS | as expected | 3.0s | - |
| CSV and Excel exports download the filtered table and are audit-logged | PASS | as expected | 6.7s | - |
| only payroll.view reads the reports | PASS | as expected | 34.9s | - |

## Key screens

48 screenshots (every tab, light/dark, desktop/phone) are saved in `frontend/e2e/.results/shots/` (not committed).

## Bugs found

| # | Severity | Description | Steps to reproduce | Fixed |
|---|---|---|---|---|
| 1 | medium | A Payroll Admin (payroll.view + payroll.edit) saw an EMPTY employee picker on Assignments, Salary slips and Additional salary, with only "No matches". The picker used the HR employee directory, which needs a different permission, so the screens silently stopped working for a payroll-only user. | Sign in as a user with only payroll.view and payroll.edit, open Payroll setup > Additional salary, click Select an employee and type a code. | Yes. New endpoint /api/payroll/setup/employee-options/ (payroll.view; code and name only) used by all three pickers; backend test added. |
| 2 | medium | The new tab names 'Payroll entry' and 'Tax inputs', and the Tax inputs sections 'Exemption proofs' and 'Declaration windows', had no translation, so they showed in English for every language. The automatic text check missed them because the labels are read from a list in the code. | Switch the language to Hindi and open Payroll setup. | Yes. Translated in all 12 languages (machine-drafted, listed for review); the Hindi browser test now guards every tab. |
| 3 | low | Test tooling, not product: saved logins went stale during long runs (access tokens last 15 minutes and direct API calls do not renew them), and two overlapping test runs on one database corrupted each other. Fixed in the test helpers (sign in again every 8 minutes) and by running one suite at a time. | Run the browser suite for more than 15 minutes. | Yes (test helpers). |
| 4 | low | On the Payroll reports screen the five report names (Payroll Register, Salary Component Summary, Bank Remittance, Tax Deduction Summary, Attendance vs Payment Days) stayed in English in every other language, because they were translated through a variable the language check cannot see. | Set the language to Hindi, open Payroll setup > Reports: the five report buttons are in English. Found by the visual spec 'in Hindi no tab shows untranslated interface text'. | Yes. Each name is now passed straight to the translate function and has a wording in all 12 languages (ReportsTab.tsx). |
| 5 | low | OPEN: the column headings and totals labels inside the five reports come from the server in English, so they are not translated in other languages. | Set the language to Hindi, load slips, open any report: the table headings are English. | No. Needs a translation map for the server's column labels; decision pending. |

## Final state

113 of 113 browser tests passed, 0 failed, 0 skipped.
