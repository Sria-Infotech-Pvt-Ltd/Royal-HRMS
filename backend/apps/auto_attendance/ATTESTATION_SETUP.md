# Device key attestation: the settings to load

Until the three values below are set, every enrolment is recorded as `NOT_CONFIGURED` and nothing is checked or blocked. They are administrator rules, set with `PUT /api/attendance/auto/admin/rules/` (body `{"rules": {name: value}}`). None is set in any database yet. The server never needs a secret for this.

| Rule | What to put | Who supplies it |
|---|---|---|
| `attestation_package_name` | The app's Android package name, exactly as published (for example `com.company.app`). | Mobile team |
| `attestation_signing_digests` | SHA-256 digest(s) of the app signing certificate, hex, comma separated (up to 5). | Mobile team |
| `attestation_trusted_roots` | The Google hardware-attestation root certificate(s), PEM. | Taken from Google's official Android key-attestation page, checked by a named person |

## Getting the signing digest
- If the app is distributed through Google Play with Play App Signing, the digest to use is the **app signing key** certificate shown in Play Console (App integrity), not the upload key.
- For a build signed locally, read it from the keystore with `keytool -list -v -keystore <file>` and copy the SHA-256 line (remove colons or leave them; the server accepts both).
- Test builds (debug or internal) have different digests. Add a test digest only on a test server, and remove it before production.

## Getting the roots
- Take the root certificate(s) only from Google's official Android key-attestation documentation. Do not accept them from chat, email or a third party.
- Google has rotated its attestation root before, so load every currently published root and plan to refresh the rule when Google announces a change. A missing root shows up as `CHAIN_NOT_TRUSTED` for genuine phones.
- Store them as PEM text in the rule (it rejects anything that is not a valid certificate).

## Rollout order
1. Keep `attestation_mode` at `record` (the default).
2. Set the three values above. New enrolments now get `VERIFIED` or `FAILED` with reasons.
3. Enrol a few real test phones. Check `GET admin/attestation/`: genuine phones should be `VERIFIED`. Fix any `WRONG_APP_SIGNATURE`, `WRONG_APP_PACKAGE` or `CHAIN_NOT_TRUSTED` before going further.
4. Only after real phones verify, consider `enforce`. Existing devices are not re-checked; they stay as recorded until they enrol again. Switching to `enforce` does not remove anyone already enrolled.

## Limits
- It runs at enrolment only. It does not prove the phone is still clean afterwards, and does not check certificate revocation.
- Rooted or old phones without secure hardware may be `FAILED` or `SECURITY_LEVEL_LOW` even though the employee is honest. Decide a manual route for them before enforcing.
