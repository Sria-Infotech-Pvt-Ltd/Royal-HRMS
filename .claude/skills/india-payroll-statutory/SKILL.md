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
Code: dated ceilings `backend/apps/payroll/services_pf_rules.py` (`PF_STATUTORY_RULES`, `ALLOWED_PF_RATES`); calculation
`services_pf_calculation.py` (split per rule segment, EPS/EPF split, rounding); company-code overrides
`services_company_code_pf.py` + `models_pf_config.py`; rates `PayrollSettings` (`eps_rate`, `edli_rate`, `epf_admin_rate`);
statutory wages `services_statutory_wages.py`. `engine/legacy.py` (`_PF_DEFAULT_RATE`, `_PF_DEFAULT_CEILING`) is used only by
the shadow engine (arrears / what-if). Seeded by `seed_statutory_schemes`. EPS wage ceiling: dated company setting
`EpsWageCeilingRevision` (`models_pf_config.py`, table `payroll_eps_wage_ceiling_revisions`, seeded by migration 0055),
read by `services_eps_ceiling.py`, edited in Payroll Configuration > Payroll Run Settings (settings admin only, audited as
`payroll_eps_wage_ceiling_changed`); built-in fallback `DEFAULT_EPS_WAGE_CEILINGS` in `services_pf_rules.py`.

| Item | Value | Legal source / effective date |
|---|---|---|
| EPF employee contribution | 12% of PF contribution base; 10% allowed only for notified establishments (`REDUCED_PF_RATE`) | TO VERIFY |
| EPF employer contribution | 12% of the base, so the employer total equals the employee PF when both rates are 12%: EPS share (below) carved out, remainder to EPF (Employer EPF = employer total - EPS) | TO VERIFY |
| PF wage ceiling | Rs 6,500 from 1 Jun 2001; Rs 15,000 from 1 Sep 2014; Rs 25,000 from 17 Sep 2026 | 25,000: S.O. 5109(E) of 17 Sep 2026, effective on publication (re-checked 14 Dec 2026: several secondary sources agree on number, date and amount; cited gazette ID CG-DL-E-17092026-276299) - TO VERIFY against the gazette text and EPFO circular; 6,500 date TO VERIFY |
| Period straddling a ceiling change | Days-weighted: each segment uses its own ceiling (Sep 2026 = 16/30 at 15,000 + 14/30 at 25,000) | TO VERIFY with CA (EPFO may apply the new ceiling from the wage month) |
| EPS wage ceiling (pension wages cap) | Rs 6,500 from 1 Jun 2001; Rs 15,000 from 1 Sep 2014. Separate from the PF wage ceiling: it did NOT follow the PF ceiling to Rs 25,000 on 17 Sep 2026 (company decision 22 Dec 2026, to match Frappe HR). A new value takes a from-date after the last released payroll; a change inside a period is days-weighted | TO VERIFY with CA whether S.O. 5109(E) also raised the EPS (pensionable salary) ceiling under para 3 of the EPS 1995 scheme |
| EPS (employer share to pension) | round(min(PF wages, EPS wage ceiling) x 8.33%), half up; 0 from age 58 or when not EPS-eligible. Example: PF wages 16,000 -> EPS 1,250, employer EPF 1,920 - 1,250 = 670. Changed 22 Dec 2026 (was capped on the PF wage ceiling, Rs 25,000 from 17 Sep 2026) | TO VERIFY |
| EDLI | 0.50% of EDLI wages up to the EDLI ceiling (same dates as above). Not calculated per employee: the company pays it with the monthly PF challan; EDLI wages are reported in the ECR | TO VERIFY |
| EPF admin charges | 0.50% of EPF wages. Not calculated per employee: paid with the monthly PF challan (establishment minimum applies there) | TO VERIFY |
| Rounding | PF, EPS, EDLI, admin, gratuity to the rupee (half up); ESI up to the next rupee; earnings to the paisa | TO VERIFY |
| Statutory wages (Labour Codes) | From 21 Nov 2025: if excluded allowances exceed 50% of total remuneration, the excess is added back to wages (PF, ESI, gratuity) | TO VERIFY calculation base with CA |

## ESI
Code: rates `backend/apps/payroll/models.py` (`esi_*` defaults, overridable per state config); wage base
`services_statutory_wages.esi_wages`; calculation `services_ctc_breakdown._esi`. The wage base used is stored with each
payslip (`calculation_details['esi']['wage']`) and shown as "Earn Basic" in the ESIC report (`views/esic.py`).

| Item | Value | Legal source / effective date |
|---|---|---|
| ESI wages (contribution base) | From 21 Nov 2025: statutory wages (Basic + DA + Special Allowance etc.; HRA and other excluded allowances left out, subject to the 50% add-back), as Frappe HR calculates it. Before 21 Nov 2025: gross pay. Changed 22 Dec 2026 (was gross pay throughout) | TO VERIFY with CA (the ESI Act's own wage definition includes HRA; whether the Social Security Code definition applies to ESI contributions must be confirmed) |
| Employee | 0.75% of ESI wages | TO VERIFY |
| Employer | 3.25% of ESI wages | TO VERIFY |
| Applies to | Each state's `StatutoryConfig.esi_applicable` (Payroll Configuration > Statutory Config). Telangana switched on 22 Dec 2026 (company decision); Karnataka, Maharashtra, Tamil Nadu off | TO VERIFY which establishments are ESI-registered |
| Coverage: monthly gross up to | Rs 21,000 (tested on full-month gross, not on ESI wages) | TO VERIFY (which wage figure the ceiling applies to) |
| Continuation within a contribution period | Covered in a period (1 Apr-30 Sep, 1 Oct-31 Mar) = stays covered to its end even if gross rises above the ceiling (`engine/legacy._esi_contribution_period`, `esi_covered_earlier`) | TO VERIFY |
| Rounding | Employee and employer shares each rounded UP to the next rupee; the employer share is never deducted from pay | TO VERIFY |
| Daily-wage exemption (no employee share) | ESI wages / days paid at or below `esi_daily_wage_exemption_threshold` | TO VERIFY |

## Professional tax, LWF (state-specific)
Code: per-state `StatutoryConfig` rows: `pt_applicable`, `pt_slabs` (JSON), `lwf_applicable`, `lwf_employee_amount`, `lwf_employer_amount`.
There are no defaults in code: each state's slabs and amounts are configuration. Record each configured state here with its source.

| State | PT slabs | LWF employee / employer, frequency | Legal source / effective date |
|---|---|---|---|
| (fill per configured state) | | | |

## Gratuity and bonus
| Item | Value / where | Legal source / effective date |
|---|---|---|
| Gratuity provision (monthly accrual) | 4.81% of statutory wages (`PayrollSettings.gratuity_rate`; `services_ctc_breakdown.py`); a company cost on top of CTC (since 22 Dec 2026 every employer contribution is on top of CTC, as in Frappe HR: gross = monthly fixed CTC) | TO VERIFY (accounting provision, not the payout formula; base changed from Basic+DA to statutory wages - CA to confirm) |
| Gratuity payout (15/26 x last wages x years, 5-year rule, tax-exempt cap) | not found in code - check F&F | TO VERIFY |
| Statutory bonus (Payment of Bonus Act: eligibility wage, 8.33%-20%) | not found as a statutory rule; `bonus` exists on payslips as an amount | TO VERIFY |

## Due dates (filing and payment)
Not held in code today. Fill with source: TDS deposit, 24Q quarterly returns, Form 16 issue, PF ECR, ESI return, PT and LWF per state.

## Legal register (team brief)
> Merged from the team brief (aira-claude-team, 29 Nov 2026). It was written for a multi-tenant product: AIRA today is one
> company per installation, so read "tenant" as that installation and, inside it, branch / reporting-line scope. Paths, tables
> and tools named below that do not exist yet (a `statutory_rates` table, `tests/security/cross_tenant/`, `docs/adr/`, SSO, MFA)
> are targets, not current code. Where this section and the code-based section above disagree, the section above describes what
> exists today; this one describes where it should go.
> Status labels are the brief's own (VERIFIED on 29 Nov 2026 against the source named, often a secondary site; CONFIRM =
> needs a primary source and a practising CA). Values that also appear in the code-based tables above match them unless
> noted; the code does not yet apply the Income-tax Act 2025 renumbering, Form 130, or the Labour Codes 50% wage rule.

## Rules for using this register
1. Code never hardcodes these values. Load them into the `statutory_rates` table with effective_from, effective_to, state, source_url, verified_on, verified_by.
2. Status meanings: VERIFIED = checked against a source on the date shown. CONFIRM = believed correct but must be confirmed by chartered-accountant against a primary source and by a practising CA before go-live.
3. A payroll run must fail validation if it uses an entry not verified for the current financial year.
4. When law changes, add a new row with a new effective date. Never overwrite history; past runs must reproduce exactly.

## Legal framework changes to build for
| Item | Rule | Effective | Status | Source |
|---|---|---|---|---|
| Income-tax Act, 2025 | Replaces the 1961 Act; "tax year" concept | 1 Apr 2026 | VERIFIED 29 Nov 2026 | incometaxindia.gov.in salient features |
| Salary TDS section | Old Sec 192 becomes Sec 392(1); rate = average rate on estimated taxable income | Tax year 2026-27 | VERIFIED 29 Nov 2026 (secondary) | taxguru.in TDS mapping; confirm on incometaxindia.gov.in |
| Salary TDS certificate | Form 16 becomes Form No. 130 | Tax year 2026-27 | VERIFIED 29 Nov 2026 (secondary) | taxguru.in; confirm form number and due date |
| FY 2025-26 records | Remain under the 1961 Act (Sec 192, Form 16, 24Q) | Up to 31 Mar 2026 | VERIFIED 29 Nov 2026 | cleartax.in |
| Labour Codes | Four codes in force | 21 Nov 2025 | VERIFIED 29 Nov 2026 | KPMG India, labour.gov.in FAQs |
| Wage definition | If excluded allowances exceed 50% of total remuneration, excess is added to wages for PF, ESI, gratuity, bonus | 21 Nov 2025 | VERIFIED 29 Nov 2026 | labour.gov.in FAQs on Labour Codes |
| State and central rules under Labour Codes | Still being notified; minimum wage, bonus threshold, gratuity limits may change | Pending | WATCH monthly | KPMG India |
| DPDP Rules 2025 | Phased; main obligations from 13 May 2027 | 13 Nov 2025 onward | VERIFIED 29 Nov 2026 | Bar & Bench, Legal500 |

## Income tax: new regime slabs, tax year 2026-27
Slabs are unchanged from FY 2025-26 (VERIFIED 29 Nov 2026, Business Today / ClearTax; confirm upper slabs on incometaxindia.gov.in).
| Taxable income (INR) | Rate | Status |
|---|---|---|
| 0 to 4,00,000 | Nil | VERIFIED |
| 4,00,001 to 8,00,000 | 5% | VERIFIED |
| 8,00,001 to 12,00,000 | 10% | VERIFIED |
| 12,00,001 to 16,00,000 | 15% | VERIFIED |
| 16,00,001 to 20,00,000 | 20% | CONFIRM |
| 20,00,001 to 24,00,000 | 25% | CONFIRM |
| Above 24,00,000 | 30% | CONFIRM |
| Rebate | Income up to 12,00,000 effectively tax-free (rebate up to 60,000; marginal relief applies) | VERIFIED (Sec 87A in old Act; confirm new section number) |
| Standard deduction (salaried, new regime) | 75,000 | CONFIRM |
| Health and education cess | 4% | CONFIRM |
| Surcharge bands | per Finance Act | CONFIRM |
| Old regime slabs and deductions | per Act and Rules 2026 | CONFIRM |

## Provident Fund (EPF)
| Item | Value | Status |
|---|---|---|
| Employee contribution | 12% of PF wages | CONFIRM |
| Employer contribution | 12% of PF wages, of which 8.33% to EPS capped on the EPS wage ceiling (15,000; code keeps it separate from the 25,000 PF ceiling) | CONFIRM, incl. whether the EPS ceiling rose with the PF ceiling |
| Statutory wage ceiling | 15,000 per month to 16 Sep 2026; 25,000 from 17 Sep 2026 (voluntary higher contribution allowed) | CONFIRM against the gazette |
| EDLI | 0.5% of wages up to ceiling | CONFIRM |
| Admin charges | 0.5% (subject to minimum) | CONFIRM |
| PF wage base | Apply Labour Codes 50% rule | VERIFIED rule; CONFIRM calculation with CA |
| ECR due date | 15th of following month | CONFIRM |

## ESI
| Item | Value | Status |
|---|---|---|
| Employee contribution | 0.75% of ESI wages (code: statutory wages from 21 Nov 2025, gross before) | CONFIRM |
| Employer contribution | 3.25% of ESI wages (as above) | CONFIRM |
| Coverage ceiling | 21,000 per month (25,000 for persons with disability) | CONFIRM |
| Contribution periods | Apr to Sep, Oct to Mar (coverage continues within period) | CONFIRM |
| Due date | 15th of following month | CONFIRM |

## Professional tax (state)
| State | Slab (monthly gross) | Amount | Effective | Status |
|---|---|---|---|---|
| Karnataka | 0 to 24,999 | Nil | 1 Apr 2025 | VERIFIED 29 Nov 2026 (Karnataka Act 33 of 2025) |
| Karnataka | 25,000 and above | 200 per month, 300 in February (annual 2,500) | 1 Apr 2025 | VERIFIED 29 Nov 2026 |
| Telangana | up to 15,000 / 15,001 to 20,000 / above 20,000 | Nil / 150 / 200 | per state schedule | CONFIRM |
| Maharashtra | slabs differ for men and women; February higher | per state schedule | per state schedule | CONFIRM |

## Other
| Item | Value | Status |
|---|---|---|
| Labour Welfare Fund | state specific amounts and frequency | CONFIRM per launch state |
| Gratuity | 15/26 x last drawn wages x completed years; eligibility and ceiling per Social Security Code; fixed-term rule differs | CONFIRM |
| Statutory bonus | eligibility threshold, calculation ceiling, 8.33% to 20% | CONFIRM, may change under Code rules |
| Leave encashment exemption on retirement | per Act | CONFIRM |

## Monthly maintenance
chartered-accountant checks all CONFIRM and WATCH rows on the 1st working day of each month, and immediately after any Union or state budget, and updates verified_on.
