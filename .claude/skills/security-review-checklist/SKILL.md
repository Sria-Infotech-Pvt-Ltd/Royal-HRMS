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
