# AGENTS.md: read this before writing any code

Every AI agent and every developer reads this file before creating or changing code in this repository.
The project's engineering rules are in `CLAUDE.md`. Read them as well; both files apply.

# Security rules for all code in this repository

These rules apply to every feature, fix and refactor, whether written by a person or an AI agent.
Apply the rules relevant to the change. If a rule cannot be met, say so before writing the code.

## 1. Secrets and environment
- Never put keys, passwords or tokens in code, logs, tests or frontend bundles.
- Read secrets from environment variables or a secret manager. Keep `.env` in `.gitignore` and commit only `.env.example` with dummy values.
- If a secret reaches Git, tell the owner to rotate it. Deleting it is not enough.

## 2. Authentication and access
- Every endpoint requires authentication unless it is explicitly listed as public.
- Check role and record ownership on the server for every request. Hiding a route or button is not protection.
- In multi-client systems, take the tenant from the verified session, never from user input, and filter every query by it.
- Hash passwords with Argon2id or bcrypt. Expire sessions and reset links.

## 3. Input and API protection
- Validate all input on the server with an allowlist schema.
- Use parameterised queries or the ORM. Never build SQL from strings.
- Escape output to prevent XSS. Protect cookie based sessions against CSRF.
- Rate limit login, OTP, password reset and costly endpoints.
- Check file uploads for type and size, and store them outside the public folder.
- Return only the fields the caller needs.

## 4. Configuration
- Debug mode off in production. Users never see stack traces.
- CORS lists exact origins. Never combine a wildcard with credentials.
- Set HTTPS, HSTS, CSP, X-Content-Type-Options and frame protection.

## 5. Database and dependencies
- The application uses a least privilege database account. The database is not publicly reachable.
- Encrypt sensitive personal data such as PAN, Aadhaar and bank details.
- Use maintained packages, commit the lockfile, and remove packages that are not used.
- Ask before major upgrades, schema changes or file deletion.

## 6. Personal data and audit
- Collect only the data the feature needs. Never log personal data.
- Record who changed what and when for sensitive records.
- Use dummy data in development and tests, never production data.

## Definition of done
- [ ] Tests cover the normal case, no login, wrong role and wrong tenant
- [ ] Secret scan, dependency scan and static analysis pass
- [ ] No new critical or high finding is open
- [ ] A person other than the author reviewed changes to login, access, payments or personal data
- [ ] The summary lists security checks done, checks not done and remaining risk

Report real test results only.

## What "tenant" means in this project
AIRA runs one company per installation, so there is no tenant model. Read "tenant" as branch and reporting line:
take the scope from the signed-in user, filter every query by it, and test that a user from another branch or team is refused.
