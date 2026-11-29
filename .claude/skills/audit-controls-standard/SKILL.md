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

## Target practice (team brief)
> Merged from the team brief (aira-claude-team, 29 Nov 2026). It was written for a multi-tenant product: AIRA today is one
> company per installation, so read "tenant" as that installation and, inside it, branch / reporting-line scope. Paths, tables
> and tools named below that do not exist yet (a `statutory_rates` table, `tests/security/cross_tenant/`, `docs/adr/`, SSO, MFA)
> are targets, not current code. Where this section and the code-based section above disagree, the section above describes what
> exists today; this one describes where it should go.

## 1. Audit event (required fields)
event_id, tenant_id, actor_user_id, actor_role, on_behalf_of (if impersonating), action (create, update, delete, approve, reject, export, reveal, login), entity_type, entity_id, before (JSON, restricted fields hashed or masked), after, reason (mandatory for sensitive actions), timestamp (UTC), source_ip, user_agent, request_id.

Storage: append-only, application role has no update or delete rights, retained per policy (default 8 years for payroll and tax records; confirm with chartered-accountant), exportable per tenant.

## 2. Must-log actions
Employee create, update, terminate; salary revision; bank detail change; tax declaration change; payroll run state changes; payslip regeneration; role grant or revoke; approval matrix change; data export; reveal of a masked field; support or super-admin access to a tenant; login success and failure; settings change.

## 3. Maker-checker (two different people)
| Action | Maker | Checker |
|---|---|---|
| Salary revision | HR | HR head or finance |
| Bank detail change | employee or HR | HR, plus notification to employee's verified contact |
| Payroll run approval | payroll admin | finance approver |
| Role grant above employee | tenant admin | second tenant admin |
| Approval matrix change | HR admin | HR head |
Checker cannot be the maker, checked on the server, including via API and bulk paths.

## 4. Segregation of duties (conflicting roles)
- Change bank details and release payment.
- Create employee and approve their first payroll.
- Grant roles and hold the role being granted.
- Configure statutory rates and approve payroll.
A user holding conflicting roles is flagged on a monthly SoD report.

## 5. Period locks
- A payroll run moves draft, computed, approved, posted, paid. After posted, no edits; corrections only through a reversal run or arrears in a later run, each with a reason and approval.
- Closed attendance and leave periods are locked; reopening needs approval and is logged.

## 6. Privileged and support access
- SRIA support access to tenant data needs a ticket reference, a time limit (default 4 hours), tenant admin consent where contract requires, and is fully logged and visible to the tenant.

## 7. Evidence for audits (SOC 2 / ISO / client audits)
Monthly: SoD report, access review, privileged access log, failed login summary, backup restore test record, change log of releases with approvals, statutory register verification log.
