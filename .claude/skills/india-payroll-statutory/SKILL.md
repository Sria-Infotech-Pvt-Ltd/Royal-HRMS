---
name: india-payroll-statutory
description: The single list of Indian payroll statutory rates, ceilings, slabs and due dates used by AIRA HRMS (income tax/TDS, PF, EPS, EDLI, ESI, PT, LWF, gratuity, bonus), each with where the code holds it and its source. Read before reviewing or changing any statutory payroll calculation.
---
# India payroll statutory values

**Status of this list:** every value below is copied from what AIRA's code computes today (file named per row). It is NOT yet an
independent legal confirmation. A chartered accountant must fill the "Legal source" column and sign off before go-live; the
seed commands say the same ("VERIFY EVERY SEEDED VALUE WITH A QUALIFIED PROFESSIONAL BEFORE GO-LIVE").

To change a value: update the code location AND this table in the same PR, with the legal source and effective date.

## Income tax on salary (TDS, Sec 192) - FY 2026-27
Code: `backend/apps/payroll/services_income_tax.py` (constants); seeded as data by `seed_tax_year_config`.

| Item | New regime | Old regime | Legal source / effective date |
|---|---|---|---|
| Standard deduction | Rs 75,000 | Rs 50,000 | TO VERIFY |
| Sec 87A rebate: taxable income up to | Rs 12,00,000 | Rs 5,00,000 | TO VERIFY |
| Health & education cess | 4% of tax | 4% of tax | TO VERIFY |

New regime slabs: 0-4L 0% · 4-8L 5% · 8-12L 10% · 12-16L 15% · 16-20L 20% · 20-24L 25% · above 24L 30%.
Old regime slabs: 0-2.5L 0% · 2.5-5L 5% · 5-10L 20% · above 10L 30%.
Not in code today (gap): surcharge, marginal relief beyond the 87A rebate cap. Confirm before any employee earns above Rs 50 lakh.

## PF / EPS / EDLI / admin charges
Code: `backend/apps/payroll/engine/legacy.py` (`_PF_DEFAULT_RATE`, `_PF_DEFAULT_CEILING`), `backend/apps/payroll/models.py` `PayrollSettings`; seeded by `seed_statutory_schemes`.

| Item | Value | Legal source / effective date |
|---|---|---|
| EPF employee contribution | 12% of PF wages | TO VERIFY |
| EPF employer contribution | 12% of PF wages (EPS share carved out) | TO VERIFY |
| PF wage ceiling | Rs 15,000 / month | TO VERIFY |
| EPS (employer share to pension) | 8.33% | TO VERIFY |
| EDLI | 0.50%, wage ceiling Rs 15,000 | TO VERIFY |
| EPF admin charges | 0.50% | TO VERIFY |

## ESI
Code: `backend/apps/payroll/models.py` (`esi_*` defaults, overridable per state config).

| Item | Value | Legal source / effective date |
|---|---|---|
| Employee | 0.75% of gross | TO VERIFY |
| Employer | 3.25% of gross | TO VERIFY |
| Coverage: monthly gross up to | Rs 21,000 | TO VERIFY |

## Professional tax, LWF (state-specific)
Code: per-state `StatutoryConfig` rows: `pt_applicable`, `pt_slabs` (JSON), `lwf_applicable`, `lwf_employee_amount`, `lwf_employer_amount`.
There are no defaults in code: each state's slabs and amounts are configuration. Record each configured state here with its source.

| State | PT slabs | LWF employee / employer, frequency | Legal source / effective date |
|---|---|---|---|
| (fill per configured state) | | | |

## Gratuity and bonus
| Item | Value / where | Legal source / effective date |
|---|---|---|
| Gratuity provision (monthly accrual) | 4.81% of Basic+DA (`PayrollSettings.gratuity_rate`) | TO VERIFY (accounting provision, not the payout formula) |
| Gratuity payout (15/26 x last wages x years, 5-year rule, tax-exempt cap) | not found in code - check F&F | TO VERIFY |
| Statutory bonus (Payment of Bonus Act: eligibility wage, 8.33%-20%) | not found as a statutory rule; `bonus` exists on payslips as an amount | TO VERIFY |

## Due dates (filing and payment)
Not held in code today. Fill with source: TDS deposit, 24Q quarterly returns, Form 16 issue, PF ECR, ESI return, PT and LWF per state.
