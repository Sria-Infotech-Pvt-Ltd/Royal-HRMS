---
name: security-review-checklist
description: Security review checklist for AIRA HRMS - OWASP ASVS Level 2 areas, DPDP Act consent and retention checks, and the inventory of personal data fields. Read before a security review, a release, or any change touching auth, personal data, files or permissions.
---
# Security review checklist

Mark each item PASS / FAIL / N/A with evidence (file:line or a request you ran against a LOCAL or staging server).

## Authentication and session (ASVS V2, V3)
- [ ] Tokens only in httpOnly cookies (`royal_access_token`, `royal_refresh_token`); none in localStorage or response bodies.
- [ ] `secure=not settings.DEBUG` on every `set_cookie`; SameSite=Lax; access 15 min, refresh 7 days.
- [ ] Login, OTP and forgot-password are rate limited (`apps/accounts/throttles.py`).
- [ ] Route guards in `frontend/proxy.ts` read the signed JWT, not the unsigned `royal_hrms_user` cookie.
## Access control (ASVS V4) - the highest-risk area
- [ ] Every view sets `permission_classes` and checks `has_perm`; every object lookup is scoped (branch / reporting line).
- [ ] No IDOR: another employee's id in the URL returns 404/403 (profile, payslip, documents, salary).
- [ ] "View as" stays read-only and cannot reach a superuser or someone with more access (`authentication.py`, `view_as_refusal`).
- [ ] Nobody can grant themselves access (`services_access_guards.py`).
## Input, files, output (ASVS V5, V12)
- [ ] Serializer validation on every input; explicit `fields` (never `__all__`); no raw SQL concatenation.
- [ ] Uploads: type whitelist, 5 MB limit, private files only via signed URLs (`core/storage.py`).
- [ ] Excel/CSV exports neutralise formula prefixes (`= + - @`).
## Configuration and secrets (ASVS V14)
- [ ] No `CORS_ALLOW_ALL_ORIGINS`; `CORS_ALLOWED_ORIGINS` listed; no secrets in git; `.env` not committed.
- [ ] Logs never contain passwords, tokens, PAN, Aadhaar or bank numbers.

## DPDP Act 2023
- [ ] Purpose and notice shown before collecting personal data at onboarding; consent recorded with date.
- [ ] Data principal requests (access, correction, erasure) can be handled (`privacy.manage_dsr` permission exists - check the flow).
- [ ] Retention: how long each category is kept after separation, and that it is actually deleted or anonymised. TO DEFINE.
- [ ] Breach response: who is told, within what time. TO DEFINE.

## Personal data inventory (keep current)
| Data | Where | Protection |
|---|---|---|
| PAN, Aadhaar, bank account | employee profile / documents | encrypted fields (`FIELD_ENCRYPTION_KEY`), blind index for lookups, masked in UI |
| Face descriptors | attendance face registration | HTTPS-only endpoints, consent needed |
| Salary, payslips, tax declarations | `apps/payroll` | payroll permissions; employees see only their own |
| Contact, address, DOB, emergency contact | employee profile | employees.view / view_sensitive |
| Documents (ID proofs, letters) | ImageKit private storage | signed, expiring URLs |

## Target practice (team brief)
> Merged from the team brief (aira-claude-team, 29 Nov 2026). It was written for a multi-tenant product: AIRA today is one
> company per installation, so read "tenant" as that installation and, inside it, branch / reporting-line scope. Paths, tables
> and tools named below that do not exist yet (a `statutory_rates` table, `tests/security/cross_tenant/`, `docs/adr/`, SSO, MFA)
> are targets, not current code. Where this section and the code-based section above disagree, the section above describes what
> exists today; this one describes where it should go.

## 1. PII inventory (classify every field)
| Class | Examples | Controls |
|---|---|---|
| Restricted | bank account, PAN, Aadhaar reference, salary, tax data, medical leave reason | field encryption, masked by default, reveal is permissioned and logged, never in logs or URLs |
| Confidential | name, DOB, address, phone, personal email, family details | access by role and reporting line, export logged |
| Internal | employee code, department, designation | tenant scoped |

## 2. Tenant isolation
- [ ] Tenant resolved from authenticated session, never from client input alone.
- [ ] Data layer enforces tenant scope (RLS / schema / DB); app layer is the second line.
- [ ] Background jobs, caches, search indexes, file storage paths and exports carry tenant ID.
- [ ] Automated cross-tenant tests for every new endpoint.

## 3. Authentication and session
- [ ] SSO (SAML/OIDC) available; MFA mandatory for HR admin, payroll and support roles.
- [ ] Rate limits on login, OTP, password reset; account lockout with alerting.
- [ ] Session timeout, logout invalidates server-side, tokens short-lived with rotation.

## 4. Authorization
- [ ] Deny by default; server-side check on every action and every object (no IDOR).
- [ ] Manager scope limited to reporting tree; HR scope limited to assigned entities.
- [ ] No self-approval; no self role grant (see audit-controls-standard).

## 5. Input, output, files
- [ ] Parameterized queries only; ORM raw queries reviewed.
- [ ] Output encoding; CSP header; CSV/Excel exports neutralize formula prefixes (= + - @).
- [ ] Uploads: type allow-list, size limit, malware scan, stored outside web root, signed expiring URLs.

## 6. Secrets and infrastructure
- [ ] No secrets in repo (secret scanning in CI); keys in a managed vault; rotation documented.
- [ ] TLS 1.2+ everywhere; HSTS; least-privilege cloud IAM; production access via break-glass with logging.
- [ ] Dependency and container scanning in CI; critical CVEs block release.

## 7. DPDP Act 2023 and DPDP Rules 2025
Rules notified 13 Nov 2025, phased: consent manager provisions from 13 Nov 2026; main obligations (notices, security safeguards, breach reporting, rights, retention) from 13 May 2027. SPDI Rules 2011 continue until then.
- [ ] Contract and DPA define the employer as data fiduciary and SRIA as processor, with breach notification timelines.
- [ ] Features for the employer: privacy notice display, purpose tagging, data principal access and correction requests, retention schedules, erasure after retention, breach notification workflow.
- [ ] Data residency in India by default; any cross-border transfer documented and allowed by contract.

## 8. Incident response (summary)
1. Detect and contain (revoke sessions, block access path).
2. Preserve evidence (logs are append-only).
3. Assess: which tenants, which data classes, how many principals.
4. Notify affected employer clients without delay, per contract, so they can meet their DPDP and CERT-In obligations. CERT-In directions require reporting of specified incidents within 6 hours; confirm current applicability with counsel.
5. Fix, retest (pentester), auditor review, post-incident report.

## 9. External assurance (not replaceable by agents)
- Annual VAPT by a CERT-In empanelled auditor; retest after fixes.
- SOC 2 Type II or ISO 27001 when enterprise pipeline requires it.
