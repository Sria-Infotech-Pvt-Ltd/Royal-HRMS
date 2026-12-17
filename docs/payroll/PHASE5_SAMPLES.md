# Phase 5 sample outputs (fictional data)

Produced on 2026-12-17 from the throwaway e2e database (department E2E-ACCT, April 2026, three fictional people). Nothing here is real
employee data. Bank account numbers and IFSC codes are shown masked, as they are on screen and in the audit log.

## 1. Accrual journal (posted when the payroll entry is submitted, shadow mode)

`reference,kind,posting_date,account,cost_centre,debit,credit,narration`

| Reference | Account | Debit | Credit | Narration |
|---|---|---|---|---|
| PE-20260401-ACCR-1 | 5001-SALARY | 43846.15 | 0.00 | BASIC |
| PE-20260401-ACCR-1 | 5002-HRA | 17538.46 | 0.00 | HRA |
| PE-20260401-ACCR-1 | 5003-SPECIAL | 26307.69 | 0.00 | SPECIAL |
| PE-20260401-ACCR-1 | 2100-PAYABLE | 0.00 | 82430.30 | Net pay payable |
| PE-20260401-ACCR-1 | 2201-PF-PAYABLE | 0.00 | 5262.00 | PF |
| **Total** | | **87692.30** | **87692.30** | balanced |

Posting is blocked, with a list of the missing accounts, until every component has a GL account (seen while preparing this sample:
"BASIC: no expense account", "PF: no liability account", "Payroll Payable account is ...").

## 2. Payment entry (once per entry; needs payroll.approve)

| Reference | Account | Debit | Credit | Narration |
|---|---|---|---|---|
| PE-20260401-PAYM-1 | 2100-PAYABLE | 82430.30 | 0.00 | Net pay paid |
| PE-20260401-PAYM-1 | 1010-BANK | 0.00 | 82430.30 | Net pay paid |

Exports: CSV and JSON through the adapter (`GET .../journals/<id>/export/?as=csv|json`), each export audit-logged. Aira has no general
ledger of its own; the file is what an accounting system imports.

## 3. Bank file preview (generic NEFT CSV template, account numbers masked)

| Sr | Employee | Account | IFSC | Amount |
|---|---|---|---|---|
| 1 | E2E001 | ********3333 | *******1234 | 28200.00 |
| 2 | E2E004 | ********6666 | *******1234 | 26030.30 |
| | **2 people, total** | | | **54230.30** |

Left out: 1 person with no bank details (E2E008). The generated file itself holds the full numbers (it is what goes to the bank), is made
only with payroll.approve, is versioned (a second version needs a reason) and the generation is audit-logged without the numbers.

## 4. Reconciliation register (same entry, after the accrual, the payment and the bank file)

| Check | Left | Right | Difference | Result |
|---|---|---|---|---|
| Register net pay = journal Payroll Payable | 82430.30 | 82430.30 | 0.00 | OK |
| Register net pay less withheld = bank file total | 82430.30 | 54230.30 | 28200.00 | MISMATCH |
| Payment journal = bank file total | 82430.30 | 54230.30 | 28200.00 | MISMATCH |
| Last generated bank file = bank file total now | 54230.30 | 54230.30 | 0.00 | OK |

The two mismatches are correct and are exactly the person left out of the bank file (E2E008, net 28200.00, no bank details): the journal
pays everyone, the bank file can only pay people with bank details. The screen reports "Something does not agree" until that person's
bank details are added and the file is made again. When everyone has bank details the register shows "Everything agrees."
