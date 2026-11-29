---
name: audit-controls-standard
description: The audit and approval controls AIRA HRMS must enforce - which actions must be logged, which need a second person's approval (maker-checker), segregation-of-duties rules, and what counts as evidence. Read before auditing, or when adding an action that changes people, pay or access.
---
# Audit controls standard

## The audit log
`AuditLog` (`backend/apps/accounts/models.py`): user, action, module, object_id, changes (JSON before/after), ip_address, created_at.
Every entry must say who, what, which record, the before and after values, from where and when. Never store passwords, tokens or full
PAN/Aadhaar/bank numbers in `changes`.

## Actions that must be logged
| Area | Actions |
|---|---|
| Access | login (success and failure), password reset, role/position permission change, view-as another employee, reveal of sensitive data |
| Employee master | create, edit (field-level before/after), bulk import start/commit, org/position move, manager change, deactivate, delete |
| Pay | salary structure change, bank details change, payroll run approve/lock/pay, arrears, tax declaration approval |
| Leave/attendance | approval decisions, manual punch or correction, HR override of a day |
| Separation | resignation, approval, last working day change, F&F settlement |
| Settings | company info, SMTP, statutory config, approval workflow rules |

## Maker-checker (second person required)
- Payroll: the person who prepares a cycle cannot approve or release it.
- Salary changes and bank detail changes: approved by someone other than the requester.
- Personnel actions raised by a manager (promotion, org assignment, pay change): approved on their route before they apply.
- Nobody approves their own leave, expense, correction or action request.

## Segregation of duties
- Nobody changes the permissions of a position they hold, or assigns themselves a position.
- Only someone who holds a sensitive permission can hand it on (assignment guards).
- Audit log viewing (`audit.view`) is separate from the ability to change what is logged; logs cannot be edited or deleted from the app.

## Evidence formats (for SOC 2 / ISO 27001)
- Control described with the code reference (file:line) and the test that proves it.
- Sample: export of audit log rows for the period (CSV), with the filter used.
- Approval evidence: request id, maker, checker, timestamps, decision.
- Access review: list of users per position and permissions, dated, reviewed by an owner.
