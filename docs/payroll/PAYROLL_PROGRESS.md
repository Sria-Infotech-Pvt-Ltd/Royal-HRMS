# Payroll engine (new) - progress and handoff

Last updated: 2026-12-17 (Phase 5 close-out: all tests green, see section 12). Branch: `feature/payroll-engine` (never merged INTO `New-AI`; `New-AI` WAS merged into it on 2026-12-02). Phases 1 to 4 are done and were pushed to GitHub on 2026-12-02 at the owner's request; Phase 5 (accounting, bank files, opening balances, reports) was built and, on 2026-12-17, fully tested (section 12); it waits for the owner's review. Phases 6 and 7 have not started. The 2026-12-01 rule below ("no push until full testing is complete") was overridden by the owner's explicit instruction to push.
**WORKING RULES (owner, 2026-12-01): No push until full testing is complete. The user pushes manually. Claude does all testing
(including human-style UI testing) and commits locally only, as checkpoints after each completed fix set and phase. No merges without asking.**
Rule from the owner: **do not merge any other branch into `feature/payroll-engine` without asking first**, and stop after each phase with a 4-part summary (built / tests / assumptions and questions / deviations).

## 1. What this is

A new salary engine whose design follows the CONCEPTS of Frappe HRMS payroll (components, structures, assignments, payroll entry,
slips, additional salary, tax slabs, accounting postings). Frappe is GPL-3.0: nothing was copied, fetched or paraphrased; this is a
clean-room implementation on Aira's own conventions.

Aira already had a working payroll (the **live engine**, `engine/legacy.py`) plus an unused "v2" set of tables. Decision: **extend the
unused v2 tables** instead of adding a third parallel system. The live engine is untouched and keeps paying people. The new engine runs
in **shadow mode**: its slips are marked `is_shadow` and are never paid, so results can be compared against live payroll first.
Cut-over (switching live payroll to the new engine) needs the owner's explicit approval, planned for Phase 6.

## 2. Architecture

- Pure calculation code with no Django imports (easy to test): `formula_engine.py`, `structure_rules.py`, `slip_engine.py`,
  `period_dates.py`, `amount_words.py`.
- Django services gather inputs and store results: `services_salary_masters.py`, `services_salary_slip.py`, `services_slip_days.py`,
  `services_shadow_compare.py`, `services_ctc_conversion.py`, `services_salary_slip_pdf.py`.
- API under `/api/payroll/setup/` (views in `views/setup/`, serializers `serializers_masters.py`, `serializers_tax_slab.py`,
  `serializers_slips.py`). Response envelope `{status, message, data}`; lists paginated (page size 20, max 100).
- Screen: `/dashboard/payroll/setup` (button "Payroll setup" on the Payroll page), 10 tabs, components in
  `frontend/components/payrollSetup/`, data hooks in `frontend/hooks/usePayrollSetup.ts`.
- Money is `Decimal` only. Tax rates are stored as fractions (0.125) and shown as percents (12.5); amounts show as plain numbers
  (`plain_number`: never `1E+1` or `0.0000`).

Calculation order for one slip (see `slip_engine.py` docstring): per segment (one per assignment inside the period) build the formula
context, evaluate structure rows earnings-first then deductions, merge additional salary, apply the tax component (Phase 4), add plug-in
deductions, then totals, net rounding and net pay in words.

## 3. File and module map (backend/apps/payroll)

| File | Purpose |
|---|---|
| `formula_engine.py` | Safe formula language (ast whitelist, Decimal), `function_table(rounding)`, `round_component`, `FormulaError` |
| `structure_rules.py` | Structure checks: forward/self references, unknown names, duplicates; `BASE_CONTEXT_NAMES` |
| `slip_engine.py` | Pure slip calculator: `SlipInput`, `Segment`, `ComponentSpec`, `calculate()` |
| `amount_words.py` | Net pay in words (lakh / crore) |
| `period_dates.py` | Pay sub-periods by frequency, remaining periods |
| `services_salary_masters.py` | Check / submit / cancel / copy structures, assignment submit / cancel, `active_assignment`, code-usage lock, `audit()` |
| `services_slip_days.py` | Working days, payment days, leave without pay, absence (`DayBook`) |
| `services_salary_slip.py` | `create_slip`, `recalculate_slip`, `submit_slip`, `cancel_slip`, `structure_specs`, `employee_fields` |
| `services_shadow_compare.py` | `shadow_run_cycle`, `compare_cycle`, `compare_amounts`, `component_map`, CSV |
| `services_ctc_conversion.py` | Draft assignments from existing CTC configs + review report |
| `services_salary_slip_pdf.py` | Slip PDF (logo, Powered by AIRA, SHADOW watermark) |
| `models_payroll_period.py`, `models_salary_slip.py` | New tables (see section 4) |
| `views/setup/*.py` | Components, structures, assignments, periods / slabs / formula-check, slips, additional / shadow / CTC |
| `management/commands/seed_payroll_setup_demo.py`, `payroll_shadow_demo.py` | Fictional demo data and a sample comparison report |

Frontend (`frontend/`): `app/dashboard/payroll/setup/page.tsx`, `components/payrollSetup/*` (Components, Structures, Assignments, Periods,
TaxSlabs, Slips, Additional, Shadow, CtcConversion, Settings tabs; `StructureEditor`, `StructureRowsEditor`, `FormulaField`,
`SlipView`), `hooks/usePayrollSetup.ts`, `lib/payrollSetup.ts`, `types/payrollSetup.ts`, endpoints under `API.payroll.setup` in
`lib/api/endpoints.ts`, review list `lib/i18n/needsReview.ts`.

## 4. Data model (spec name -> table)

| Spec concept | Table / model | Notes |
|---|---|---|
| Salary Component | `payroll_pay_components` (`PayComponent`) | `code` = abbreviation (unique, immutable once used); added: `formula`, `condition`, `is_statistical`, `variable_based_on_taxable_salary`, `depends_on_payment_days`, `description` |
| Salary Structure | `payroll_pay_structures_v2` (`PayStructure`) + rows `payroll_pay_structure_components_v2` | status draft / published(=Submitted) / retired(=Cancelled); `payroll_frequency`, `copied_from`, version; row-level `formula` / `condition` / `value` overrides |
| Structure Assignment | `payroll_employee_compensation_v2` (`EmployeeCompensation`) | added `status`, `base`, `variable`, `income_tax_slab`, `payroll_payable_account`; DB unique (employee, from date) when submitted via setup |
| Payroll Period | `payroll_payroll_periods` (`PayrollPeriod`, new) | sub-periods derived, never stored |
| Income Tax Slab | `payroll_tax_year_configs_v2` (`TaxYearConfig`) | slab rows `{start,end,rate,condition}`; `other_charges` (e.g. cess); `standard_deduction` = standard exemption |
| Payroll Settings | `payroll_settings` (`PayrollSettings`) | new-engine fields in section 5 |
| Salary Slip / lines | `payroll_salary_slips`, `payroll_salary_slip_lines` (new) | `is_shadow`; unique live slip per (employee, period); `segments` JSON per assignment |
| Additional Salary | `payroll_additional_salaries` (new) | draft / submitted / cancelled; `overwrite_existing`, `deduct_full_tax_on_selected_payroll_date` (used in Phase 4) |
| Payroll Entry, Withholding, Loan hook | not built yet (Phase 3) | v2 `PayrollRun`, `EmployeeLoan`, `PayrollHold` already exist unused |
| Ledger mapping / journal | `GLMapping`, `JournalEntry` (existing v2, unused) | Phase 5 |

Migrations: `0042_salary_masters_phase1`, `0043_phase1_fixes`, `0044_salary_slips_phase2`, `0045_shadow_component_map`, `0046_payment_days_divisor`, `0047_payroll_entries`, `0048_phase4_income_tax`.
The local `hrms_dev` database has all four applied; switching this folder back to `New-AI` needs `manage.py migrate payroll 0041` first.

## 5. Decisions and settings agreed

Owner answers (2026-11-30): **India only, all states** (PT / LWF as per-state data, Phase 7); **maker-checker: yes** (approver must differ
from preparer, enforced on the server); **single company**; **slip PDF password optional** (off by default, pattern configurable).
Defaults taken where the owner did not answer: shadow-first cut-over, monthly payroll only, existing CTC configs converted to DRAFT
assignments for review (never auto-submitted).

Rules built:
- Rounding: `round()` and per-component rounding use **half-up** (2.5 -> 3, -2.5 -> -3, 2.45 at 1dp -> 2.5); setting `formula_rounding`
  = `half_up` | `half_even`. Net pay rounding setting `net_pay_rounding` = nearest / up / down / none.
- Formula language: numbers, strings, names, `+ - * / // %`, comparisons (chains ok), `and or not`, `x if c else y`, and only
  `min max round floor ceil abs`. Anything else is refused at parse time. Max 1000 characters / 300 nodes.
- Formulas may read ONLY: `base, variable, payment_days, total_working_days, grade, designation, branch, department,
  date_of_joining, years_of_service` and components calculated EARLIER (no bank, ID, contact or personal fields). Evaluation order:
  earnings first, then deductions, each by sequence; forward and self references block submitting.
- Divide by zero / unknown names fail that component with `CODE: Label (ABBR) formula "..." - problem` (no amounts), collected per slip.
- Structures: submitted = locked; change = "Copy as new version" (draft `CODE-V2`); cancel refused while submitted assignments use it;
  only monthly can be submitted for now. A component code used by any structure or formula cannot be renamed or deleted; one used by a
  submitted structure cannot be switched off.
- Assignments: latest submitted with from-date on or before the date applies; history kept; two submitted for one employee and date refused.
  Rows made by the older hire / salary flows count as submitted (default status).
- Slips: prorated components are SUMMED across segments (each assignment pays its own days); non-prorated components come from the LAST
  segment. Working days = period minus holidays (company + branch, non-optional) unless `include_holidays_in_total_working_days`.
  Weekly offs are paid. Payment days = employed window minus leave without pay (half-day 0.5) and, on attendance basis, absent (1),
  half day (1 - `daily_wages_fraction_for_half_day`) and unmarked past days per `unmarked_day_rule`; a day is never unpaid twice.
- Shadow: tolerance `shadow_tolerance` (default 1.00 rupee); `shadow_component_map` maps live payslip columns to new component codes
  (blank value = column not compared). Comparison rows carry the employee CODE only.
- Settings fields added to `payroll_settings`: `payroll_based_on`, `include_holidays_in_total_working_days`,
  `max_working_hours_against_timesheet`, `daily_wages_fraction_for_half_day`, `unmarked_day_rule`, `email_salary_slip_to_employee`,
  `password_protect_slip_pdf`, `slip_password_pattern`, `net_pay_rounding`, `formula_rounding`, `shadow_tolerance`, `shadow_component_map`.
- Permissions today: `payroll.view` reads, `payroll.edit` writes (the existing codes). `payroll.approve` does not exist yet (Phase 6).
- Audit: every create / submit / cancel / copy / convert writes `AuditLog` (module `payroll`) with codes and statuses only, never amounts.
- API note: the CSV export uses `?export=csv` (DRF reserves `?format`).
- Translations: all payroll labels exist in 12 languages but are **machine-drafted**; they are listed in `lib/i18n/needsReview.ts`
  (delete an entry once a native speaker has reviewed it; `needsReview.test.ts` keeps listed texts present).

## 6. Tests and commands

Always use the project's own Python, not the global one (global has Django 6).

```
cd backend
H/Scripts/python.exe manage.py test apps.payroll --noinput                       # whole payroll suite (342 tests, ~7 min)
TEST_DB_SUFFIX=x H/Scripts/python.exe manage.py test apps.payroll.tests_slip_engine apps.payroll.tests_formula_engine --noinput
H/Scripts/python.exe manage.py makemigrations --check --dry-run                  # must say: No changes detected
H/Scripts/python.exe manage.py seed_payroll_setup_demo                            # fictional demo data (codes DEMO_*)
H/Scripts/python.exe manage.py payroll_shadow_demo                                # sample comparison report, rolled back
cd ../frontend
npx tsc --noEmit -p .
npx eslint components/payrollSetup hooks/usePayrollSetup.ts types/payrollSetup.ts
npx vitest run lib/i18n components/payrollSetup lib/payrollSetup.test.ts
```

Test files: `tests_formula_engine.py` (parser, safety, rounding, structure order), `tests_slip_engine.py` (pure calculator),
`tests_salary_slip_service.py` (joiner, leaver, leave without pay, half days, holidays, attendance basis, revision, additional salary,
rounding, duplicates, formula failure), `tests_payroll_setup_api.py` (masters API, locks, tax round trip, permissions),
`tests_slip_api_shadow.py` (slip API, PDF, comparison, CTC conversion). Fictional data only.

Production build: do NOT run `next build` inside `frontend/` while the owner's dev server is running there; copy the folder (without
`node_modules` / `.next`) to a scratch folder, `npm ci` there, and build. Browser preview tooling is in `C:\Users\G.Durga prasad\qa-tools\`
(`qa/browser_harness_test.py` backend on port 8011, frontend copy on 3100, scripts in `pw/`); remove the temporary harness test file afterwards.

## 7. Open items and risks

1. **Loss-of-pay basis: RESOLVED (Phase 3).** Fixed 26 chosen (Payroll Settings > Payment days divisor; other options: fixed 30, calendar
   days, calendar days minus holidays). Payment days never below 0. The shadow demo now shows zero differences.
2. **Mid-period revision rule: RESOLVED (Phase 3).** Components that depend on other components (PF = BASIC x 12%) are calculated on the
   COMBINED amount across all assignments in the period; fixed non-prorated allowances come from the last assignment only.
3. **Component mapping:** live payslips use fixed columns; `shadow_component_map` may need the company's real codes.
4. **Weekly offs paid / optional holidays not removed / unmarked days count present:** defaults to confirm.
5. No LOP status exists in attendance (LOP is derived); no per-employee holiday list exists (holidays are company or branch).
6. Slip password: the setting and pattern field exist; building the password (e.g. PAN first 5 + birth year) is Phase 6.
7. Translations need native review (section 5). Machine-drafted payroll terms: "assignment", "slab", "shadow", "prorated".
8. House rule (CLAUDE.md section 13): payroll changes should go through security-architect and auditor review, and a practising CA signs
   off payroll logic and statutory rates. Not yet done for Phases 1-2.
9. The folder `Desktop\Aira Hrms - Client` must use its own database; running its migrations on `hrms_dev` breaks this folder.
10. Another session merged `origin/New-AI` into this branch once (`75b1536f`; navigation, sign-in, dashboard, `.claude` team files; no
    payroll code). Do not merge again without asking the owner.

## 8. Plan: Phase 3 onward (from the original spec)

**Phase 3 - Payroll Entry (bulk run).** Filters: company, payroll period / dates, frequency, branch, department, designation. Actions:
Get Employees (valid assignment in the period), Create Draft Slips, Submit Slips, Make Accrual Journal, Make Payment Entry. Slip
creation runs as a background job (Celery, follow the employee-import job pattern: progress, checkpoint, per-employee errors, cancel,
stalled-job sweep); one employee failing never blocks the others. Submit and cancel (cancelling an entry cancels its slips and reverses
journals; submitted records are never hard-deleted). Salary Withholding flag per employee and period. Employee Loan repayment hook (an
interface plus a simple repayment schedule; v2 `EmployeeLoan` / `LoanEmiSchedule` exist). Maker-checker: preparer cannot approve.

**Phase 4 - Income tax.** Projection per spec C.7: previous taxable (submitted slips this period) + current + future structured
(current x (remaining - 1)) + one-off additional salary - standard exemption - approved declared exemptions; slabs applied
progressively plus charges (cess); tax already deducted; this period's tax = max(0, (annual - deducted) / remaining) plus full tax on
one-off items flagged `deduct_full_tax_on_selected_payroll_date`. Replaces today's hard-coded FY2026-27 slabs; reuse approved tax
declarations; feeds `SlipInput.tax_amount`.

**Phase 5 - Accounting and reports.** Per-company account mapping per component (`GLMapping` screen); accrual journal (debit expense,
credit liabilities, credit payroll payable, optional cost-centre grouping) and payment journal; no ledger module exists, so export CSV /
JSON through an adapter interface. Configurable bank remittance file, Payroll Register, Salary Component Summary, Tax Deduction Summary,
Attendance vs Payment Days reconciliation.

**Phase 6 - Roles, audit, self-service, email, cut-over.** New `payroll.approve`; roles Payroll Admin (configure / run), Payroll
Approver (submit), HR Manager (view), Employee (own slips only, `payroll.view_own`); row-level access; never log amounts or personal
data; audit trail on structures, assignments, slips, entries; employee self-service download; email of slips (via `send_template_email`),
optional password-protected PDF; the shadow-to-live cut-over switch (owner approval required).

**Phase 7 - Statutory rule packs (India, all states).** Pluggable, configurable packs, not hard-coded: PF, ESI, professional tax and
labour welfare fund per state, with dated rates in config tables (see `.claude/skills/india-payroll-statutory`). Ask before
implementing any specific pack beyond what the owner has confirmed.

After each phase: stop and give the 4-part summary; wait for "continue".


## 7. Phase 3 (2026-12-01): follow-ups and Payroll Entry

- Payment days divisor setting (fixed 26 default, fixed 30, calendar days, calendar days minus holidays); payment days never below 0.
- Mid-period revision: dependent components use the combined amount across assignments; fixed allowances come from the last assignment.
- Payroll Entry: `models_payroll_entry.py`, `services_payroll_entry*.py`, `views/setup/entries.py`, Celery `run_payroll_entry`, tab "Payroll entry".
  One active entry per period (DB constraint + lock); resumable; failures per employee (code + reason, no amounts); maker-checker with the
  new permission `payroll.approve` (preparer and whoever ran the slips can never submit); cancel keeps everything; money summary only for `payroll.view`.
- `manage.py payroll_entry_perf --employees 5000`: 195 s, 70,405 queries on a local database (about 14 queries per employee, linear).
- Tests: `tests_payroll_entry.py` (24), `tests_payment_days_divisor.py` (13).

## 9. Original spec section B.9 (verbatim, supplied by the owner 2026-12-01)

Payroll Entry (bulk run): Filters: company, payroll period / start-end dates, frequency, branch, department, designation. Actions: Get
Employees, Create Draft Salary Slips, Submit Salary Slips, Make Accrual Journal Entry, Make Bank/Payment Entry (Phase 5). Background job
for large employee counts, progress status, per-employee error reporting.

## 10. Phase 3 fix set (2026-12-01)

1. Failed employees: the approver must tick "N employees failed and will not be paid in this run"; the screen no longer sends the
   acknowledgement by itself. The backend records `payroll_entry_failed_acknowledged` (user, time, failed count) in the audit log.
2. Cancel: a draft entry needs `payroll.edit`; a SUBMITTED entry needs `payroll.approve`, and its preparer or slip-run starter can never cancel it
   (backend, tested). The cancel reason is typed on the screen (no browser prompt).
3. Rounding for real data: `seed_payroll_setup_demo` now gives prorated components "No rounding" and sets net pay rounding to "No rounding"
   (live payroll stores net pay as gross minus deductions, paise kept, no rupee rounding). CTC conversion compares prorated rows without rounding
   and lists `rounding_warnings` for any prorated component of the chosen structure that still rounds to the rupee in real slips.
4. HRA test change 3840 -> 6640 (mid-month revision on the 15th, April 2026, 30 days). Assignment 1: base 30,000 from 1 Apr to 14 Apr (14 days);
   assignment 2: base 36,000 from 15 Apr (16 days). BASIC = base x 50%, prorated: 15,000 x 14/30 = 7,000 and 18,000 x 16/30 = 9,600, so BASIC = 16,600.
   HRA = BASIC x 40%. OLD rule (last assignment only): 9,600 x 40% = 3,840. NEW rule (combined amount): 16,600 x 40% = 6,640.
5. Fixed-26 coverage: `tests_fixed26_scenarios.py` repeats the leaver, half-day, holiday, attendance-basis and revision scenarios on fixed 26.
6. Filters: branch, department, designation (all three) tested in `tests_entry_rules.py`. Company is the single company; frequency is monthly only.
7. Test labels: permissions tests are `apps.accounts.tests_permission_registry` and `apps.accounts.tests_directory_permissions` (there is no `tests_permissions`).
8. B.9 text added above (section 9).

## 11. Phase 4 (2026-12-01): income tax in shadow mode

- Everything rate-related is data in the Income Tax Slab (slabs, standard deduction, rebate threshold and maximum, surcharge bands with marginal relief, cess). Names are
  descriptive (Rebate, Standard deduction) because section numbers changed with the Income-tax Act, 2025. Demo slabs are fictional: verify with a CA before any use.
- Regime per employee per FY: `EmployeeTaxDeclaration.tax_regime`, default new. The Tax declaration window has `regime_lock_date`; after it the employee cannot change regime (409).
- Projection: previous employer income + earned so far + this month's recurring pay x months left + one-offs. Old regime exemptions: declared (capped per section) until the proof
  cut-off, then approved proofs only. This month's tax = (annual tax - already deducted) / months left, the last month takes the exact remainder. A one-off flagged "deduct the full tax
  on the payroll date" pays its extra tax that month. The sheet is stored on the slip (`tax_sheet`); read by payroll.view and the employee themselves.
- A structure with an income tax component and no slab for the regime/year stops the slip with a clear message (never a silent zero).
- Shadow comparison: the TDS line is compared with live payroll's income_tax column like any other component (default map income_tax -> TDS). Live tax is a flat estimate
  (gross x 12, FY2026-27 constants), so expect differences; they are listed and flagged.
- Tests: tests_tax_calc (13), tests_slip_tax (16), tests_tax_inputs_api (5); browser: e2e/tax.spec.ts. Run: see docs/payroll/E2E_README.md.

## 12. Phase 5 close-out (2026-12-17)

Built (details in the earlier sections and in `docs/payroll/TEST_REPORT.md`): follow-ups to Phase 4 (opening balances import with maker-checker and
a validation report, the go-live test, the shadow TDS "Expected" section, regime-lock override with a mandatory reason and audit), then Phase 5: GL mapping
that blocks posting when accounts are missing, accrual on submit, payment entry, reversal on cancel, journal export through an adapter (CSV/JSON),
bank file templates (generic NEFT CSV, masked account numbers, payroll.approve + audit), five reports with filters and CSV/Excel export (payroll.view),
and the reconciliation register. Sample outputs: `docs/payroll/PHASE5_SAMPLES.md`.

**Tests (all on fictional data):** browser 113 of 113 passed (15 spec files, each run alone on restarted servers), backend `apps.payroll` + `apps.accounts`
2090 run, 0 failed, 22 skipped; vitest i18n 11 of 11.

**Bugs found and fixed in the close-out:** five report names were not translated in any language (they were translated through a variable the language
check cannot see) - fixed in `ReportsTab.tsx` with wording in all 12 languages. Test-setup problems fixed: `visual.spec.ts` reused an out-of-date saved
sign-in; `exploratory.spec.ts` simulated "two tabs" with two separate browser sessions (a stale rotated refresh token), now a real second tab.
Doc fix: the journal export parameter is `?as=csv|json`.

**Open item:** the column headings and totals labels inside the five reports come from the server in English (not translated).

**Observation for the owner:** the reconciliation flags a mismatch (journal pays everyone, the bank file can only pay people with bank details) until a
person without bank details gets them; that is intended and the register says so.

**How to run reliably:** do NOT run all 113 browser tests in one go on a slow machine; the Next.js test server degrades after about an hour. Run one spec file at a
time and restart both test servers between files (see `docs/payroll/E2E_README.md`). `hrms_e2e` can disappear (local database cleanups); recreate it, migrate and
run `e2e_payroll_data load`.

**Next (needs the owner's go-ahead):** Phase 6 (payroll.approve role and audit, self-service, email, cut-over from the live engine) and Phase 7 (statutory rule packs).
