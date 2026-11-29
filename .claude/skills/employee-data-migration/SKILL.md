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
