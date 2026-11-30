---
name: employee-data-migration
description: How to load a client's existing employee data into AIRA HRMS - the bulk employee import template, its validation rules, and what is not importable yet (opening leave balances, year-to-date payroll). Read before preparing or checking a client's data file.
---
# Employee data migration

## Employee master: the bulk import (exists)
Download the template from the Employee directory > Bulk Import. It has three sheets: Employees (fill in), Instructions, Lists
(the valid values behind the dropdowns). Code: `backend/apps/accounts/services_employee_import.py` (`COLUMNS`), template in
`services_employee_import_template.py`, commit in `services_employee_import_commit.py`.

Required columns: First Name, Last Name, Work Email (unique in HRMS and in the file), Date of Joining (YYYY-MM-DD),
Company Code (active branch), Org Unit (exact name), Position (exact title inside that org unit).
Optional: Employment Type (Permanent, Contract, Freelancer, Consultant, Part-Time, Temporary, Intern; blank = Permanent),
Mobile Number (10 digits, optional +91), Reporting Manager Employee ID (not for manager positions), Personal Email, Gender,
Date of Birth (**DD-MM-YYYY**, unlike joining date), Blood Group, address fields, PIN Code (6 digits), emergency contact.

Rules worth knowing before the file is built:
- Org units and positions must exist first (Org chart), and each position takes one person: create enough seats.
- A seat with sensitive permissions can only be filled by an importer who holds them (assignment guard).
- The template never carries bank, PAN, Aadhaar or face data; collect those through onboarding.
- Invitation emails from a bulk import are held unless `EMPLOYEE_IMPORT_INVITES_ENABLED=true`, and need a valid https portal URL.
- Bad rows are returned in an error report; the good rows still import.

## Not importable yet (gaps - plan them as manual entry or development)
- Opening leave balances (leave balances are per employee, type and year; no bulk loader).
- Year-to-date payroll (salary paid and TDS deducted earlier in the financial year) - needed for correct TDS projection
  and Form 16 for mid-year go-lives.
- Historical attendance.

## Target practice (team brief)
> Merged from the team brief (aira-claude-team, 29 Nov 2026). It was written for a multi-tenant product: AIRA today is one
> company per installation, so read "tenant" as that installation and, inside it, branch / reporting-line scope. Paths, tables
> and tools named below that do not exist yet (a `statutory_rates` table, `tests/security/cross_tenant/`, `docs/adr/`, SSO, MFA)
> are targets, not current code. Where this section and the code-based section above disagree, the section above describes what
> exists today; this one describes where it should go.

## Load order
1. Company, legal entities, locations (with state), statutory registrations.
2. Org structure: departments, cost centres, grades, designations.
3. Employee master.
4. Bank details (separate restricted file).
5. Salary structure and current CTC per employee.
6. Leave balances as of cut-off date.
7. YTD payroll for the current financial year: gross, each statutory deduction, TDS deducted, exemptions.
8. Tax regime choice and investment declarations.
9. Reporting lines and approval matrix.

## Validation rules (reject the row, never auto-fix silently)
- Employee code unique within tenant; date of joining not in future; date of birth implies age 14 or above (flag under 18 for review).
- PAN format AAAAA9999A; UAN 12 digits; ESI IP number format; IFSC 11 characters with 5th character 0.
- Work location state is one of the tenant's configured states (drives PT and LWF).
- CTC components sum to CTC; wage base meets the Labour Codes 50% rule or is flagged.
- Leave balance not negative unless the policy allows it.
- YTD TDS matches the client's Form 24Q (old Act) or equivalent return data for prior quarters.
- Manager code exists and does not create a reporting loop.

## Reconciliation (must sign off before parallel run)
- Headcount: source vs loaded, by entity and state.
- Total CTC: source vs loaded.
- YTD gross, PF, ESI, PT, TDS totals: source vs loaded, to the rupee.
- Leave balance totals by leave type.
- Exception report: every rejected row with reason, owner and resolution.

## Data handling
- Client sends files through a secure upload (encrypted, expiring link), never email.
- Bank and ID files are processed in restricted storage and deleted after load and sign-off; deletion is logged.
- No migration file is copied to developer machines or used in staging.
