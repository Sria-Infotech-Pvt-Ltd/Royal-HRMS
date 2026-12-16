# Smart Geo Attendance: prompt for the mobile (Flutter + Android) team

Audience: the mobile team. Give this to the developer or AI assistant who builds the phone app. The backend is already built and tested; the app must follow its contract exactly.

---

## PROMPT (copy from here)

You are building the phone side (Flutter UI + native Kotlin Android worker) of **Smart Geo Attendance** for AIRA HRMS. The Django backend already exists. Build only the app; do not change the backend contract. If something below is unclear or missing, ask the backend team instead of guessing.

### 1. What the feature does
- The phone registers the office geofence of the employee's branch, detects arrival and exit in the background, and uploads signed events to the backend.
- Once a day the employee verifies their face ("daily activation"). Without it, the day's presence is not confirmed.
- The backend keeps this separate from normal Punch In/Out. An employee can always punch normally. Manual punches always win.
- The backend may be in SHADOW mode (evidence only) or LIVE mode (it creates official attendance itself after the daily face check). The app does the same work in both. The mode is returned as `mode` ("shadow" or "live") by `config/` and `today/`. Show any explanatory text exactly as the server sends it (`officialAttendanceNotice`); never hard-code a claim about official attendance.

### 2. Conventions
- Base path: `{API_BASE}/api/attendance/auto/`. Use `localhost` style hosts in local dev, never `127.0.0.1`.
- Every response is `{ "status": "success" | "error", "message": str, "data": ... }` (there is NO `success` boolean; this is the project-wide envelope, checked against the running backend). Success has `"status": "success"` and an HTTP 2xx code. A failure has `"status": "error"` and an HTTP 4xx/5xx code. Errors have `data.code` (stable, machine-readable) and `data.retryable`. Branch on `code`, never on `message`.
- Employee endpoints use the normal AIRA login: `Authorization: Bearer <access token>` (the same token the rest of the Flutter app uses).
- Upload endpoint uses a separate device credential: `Authorization: AiraDevice <token>` (section 5). The upload worker must never hold the employee's login token.
- Dates and times: the server decides the working date and the verification time. Never send them. Event times are device UTC milliseconds.
- Pagination (list endpoints): `?page=&page_size=`; data has `count, page, page_size, total_pages, results`.

### 3. Screens and states
1. `GET config/` returns `feature`: `ENABLED` (carries `office{officeId, officeConfigVersion, latitude, longitude, radiusMeters, name, timezone}`, `employeeUid`, `projectId`, `environment`, `reminders` policy, `mode`), `NOT_ENABLED`, `BRANCH_GEOFENCE_NOT_CONFIGURED`, or any other value meaning "not available". For anything except `ENABLED`, show a short message and stop background work.
2. `GET today/` returns `attendance` as one of: `DEVICE_ENROLLMENT_REQUIRED`, `DEVICE_UNAUTHORIZED`, `WAITING_FOR_ARRIVAL`, `VERIFICATION_PENDING`, `VERIFIED_INSIDE`, `VERIFIED_OUTSIDE`, `NEEDS_REVIEW`, `INCOMPLETE_ATTENDANCE`, `COMPLETED`, `NOT_APPLICABLE`, `GEOFENCE_NOT_CONFIGURED`. Also `dailyAuthorization`, `summary` (seconds worked, first/last times), `device`, `serverTime`. Drive the home card from this; poll or refresh on open.
3. `GET timeline/?date=YYYY-MM-DD` (own evidence) and `GET summaries/` (own daily summaries, paged): history screens.
4. Recovery (forgot/failed detection): `GET recovery/`, `POST recovery/` (`workingDate`, `kind` = ADD_EVENT | CORRECT_TIME | EXCLUDE_EVENT, `payload`, `reason`), approvals `GET recovery/approvals/`, `POST recovery/<id>/decision/` (`approve`, `remarks`, `basisRevision`), `POST recovery/<id>/cancel/`. The exact request and payload shapes are in section 11. Do this screen last.

### 4. Device trust (one-time enrollment, then every sign-in)
Key: create an ECDSA **P-256** key in the Android Keystore (non-exportable; hardware-backed where possible). Public key = **SPKI DER**, sent base64. **Fingerprint** = SHA-256 of the SPKI DER bytes, lowercase hex (64 chars). Signatures are **ECDSA with SHA-256, DER encoded**, sent base64.

Challenge text to sign (UTF-8, `\n` separated, no trailing newline):
```
geo-attendance-device-auth-v1
<employeeUid>
<challengeId>
<nonce>
<fingerprint>
<appId>
```
`appId` is the Android application id and must equal what the backend is configured with.

- Enroll: `POST device/challenge/` `{purpose:"enroll"}` returns `{challengeId, nonce, expiresAtMs}`. Then `POST device/enroll/` `{challengeId, publicKey, signature, metadata:{manufacturer, model, androidVersion, appVersion}, enrollmentCode}`. The enrollment code is issued by HR, shown once, shared outside the app, and may be blank only when the server does not require it. Result `state` is `authorized` or `restricted` with `reason`: `OTHER_DEVICE_REGISTERED`, `ENROLLMENT_CODE_REQUIRED`, `ENROLLMENT_CODE_INVALID`. Show a clear message for each. One employee, one device; one key, one employee.
- Re-authorize (after logout, revocation recovery or suspension): `POST device/challenge/` `{purpose:"reauthorize", fingerprint}` then `POST device/reauthorize/` `{challengeId, fingerprint, signature}`.
- `GET device/status/` shows the registration state. Logging out suspends the device on the server; sign in then re-authorize.
- Challenges are single use and short lived. Never reuse one.

### 5. Daily face activation
1. `POST device/challenge/` `{purpose:"activate", fingerprint}`.
2. Capture the face with the **same capture, liveness and embedding component the AIRA punch screen already uses**. Do not invent a new face model.
3. `POST daily/activate/` with `{challengeId, fingerprint, signature, latitude, longitude, accuracy, face_embedding (list of floats, at most 2048), liveness_passed, liveness_score, capture_session_id}`. Unknown fields are rejected. Idempotent: a second call returns `alreadyActivated: true`.
4. Handle these codes: `FACE_FAILED` (try again), `FACE_BLOCKED` (too many failures: show the wait time, `Retry-After` if present; the limit is separate from normal punches), `FACE_REQUIRED`, `NOT_AT_OFFICE` / `NOT_AT_MONITORING_BRANCH`, `NOT_ELIGIBLE_TODAY`, `NOT_APPLICABLE_TODAY`, `BRANCH_GEOFENCE_NOT_CONFIGURED`, `DEVICE_NOT_AUTHORIZED`, `AUTHORIZATION_SUSPENDED` / `AUTHORIZATION_EXPIRED` (re-authorize), `RATE_LIMITED`.
5. Never store face images or embeddings on the device or in logs after upload. Send over HTTPS only.

### 6. Background detection and upload (native worker, no user session)
- Register the Android geofence from `config/office` (re-register when `officeConfigVersion` changes). Also handle boot and app-update recovery, and an initial "am I inside already?" check at start.
- Event types: `CHECK_IN`, `CHECK_OUT`. Sources: `GEOFENCE_TRANSITION`, `INITIAL_LOCATION_CHECK`, `BOOT_RECONCILIATION`. Classifications: `BOUNDARY_TRANSITION`, `INITIAL_PRESENCE`, `RECONCILIATION`. Valid combinations: GEOFENCE_TRANSITION is BOUNDARY_TRANSITION; INITIAL_LOCATION_CHECK is INITIAL_PRESENCE and only CHECK_IN; BOOT_RECONCILIATION is RECONCILIATION.
- Event fields (exactly these, no extras): `id` (UUID v4), `employeeUid`, `projectId`, `environment`, `officeId`, `officeConfigVersion`, `registrationGeneration`, `type`, `detectedAtMs`, `source`, `classification`, `monitoringMode`, `latitude`, `longitude`, `accuracyMeters`, `attempt`.
- Keep a durable local queue (SQLite). Each event keeps its original owner and detection time even if uploaded later.
- Upload credential: `POST device/token/challenge/` `{fingerprint}` (no login needed) then sign the same challenge text and `POST device/token/` `{challengeId, fingerprint, signature}`. You get `{token, tokenType:"AiraDevice", expiresInSeconds (about 900 by default; read the value, never assume it), expiresAtMs, ...}`. The token only works for uploads, cannot be refreshed (run the challenge again), must be kept in memory only, and must never be logged. If the server answers `DEVICE_TOKEN_DISABLED`, uploads are switched off on the server: park the queue and retry later.
- Upload: `POST events/ingest/` with header `Authorization: AiraDevice <token>`, body `{"schemaVersion":1,"events":[...],"deviceProof":{"v":2,"fingerprint":"<fp>","signature":"<sig>"}}`.
  - Limits (these numbers are the defaults; an administrator can change every one of them on the server, so never hard-code them in the app: send small batches, read `expiresInSeconds`, and obey `Retry-After` and the error codes): at most 50 events and 128 KiB per request; rate limits (about 30 requests and 1000 events per 5 minutes, 5000 events a day). On `RATE_LIMITED` / HTTP 429 wait for `Retry-After`.
  - The batch proof signs the text `geo-attendance-ingest-v2\n<employeeUid>\n<fingerprint>\n<sha256 hex of the canonical event text>`. The canonical text (event order, field order, how numbers are written) is defined byte for byte in the reference package, section 8.3 of `device_binding.md`, and by the published test vector. **Do not re-derive it. Port the reference Kotlin code and make its test vector pass before connecting to the server.**
  - Response has one outcome per event: `accepted`, `alreadyAccepted`, or `rejected` with a `code`. Delete a queued event only on `accepted`, `alreadyAccepted` or a permanent `rejected`. Keep and retry on network errors, 5xx and 429.
  - If auth fails (`DEVICE_TOKEN_INVALID`, `DEVICE_NOT_AUTHORIZED`, `AUTHORIZATION_SUSPENDED`), stop uploading, keep the queue, and ask the employee to open the app and re-authorize.

### 7. Reminders
Local notifications only (no push service exists). Use the `reminders` policy from `config/` (lead minutes, repeat interval, maximum repeats, daily limit, snooze, sound and vibration flags). Remind about daily face verification when `today/` says `VERIFICATION_PENDING`. Never remind on `NOT_APPLICABLE` or `GEOFENCE_NOT_CONFIGURED` days.

### 8. Rules you must follow
- The server is the source of truth for time, date, eligibility and results. The phone only shows what `today/` and `summaries/` say.
- Never show the automatic result as the official attendance unless the server text says so. Do not hard-code that wording.
- No tokens, face data, keys, signatures or precise locations in logs, crash reports or analytics.
- Test only against a local or test backend with synthetic users. There is no staging server yet, and production must never be used for testing.

### 9. What you must get from the backend/owner before you can finish
- `projectId`, `environment` (production or emulator) and `appId` values for each build.
- Written approval that `device/token/` may return its token in the response body (until then the server answers `DEVICE_TOKEN_DISABLED`).
- Confirmation of the enrollment-code process with HR.

### 10. Reference material (read-only, in the repo)
`backend/geo_reference/aira_django_geo_reference/`: `device_security/` (Kotlin key, signing and batch proof code), `android_contracts/` (Kotlin and Dart models, queue and sync engine), `geofencing/`, `test_vectors/` (the published crypto vector), `documentation/`. It was written for a Firebase backend; the Firebase sign-in parts are replaced by the `AiraDevice` token and the endpoints above. Where the two differ, this prompt and the backend code win.

### 11. Recovery requests: exact contract
Use this when the employee's phone missed an arrival or exit, recorded a wrong time, or recorded an event that should not count. The request goes through the employee's normal approval chain (the same first and second approvers as other attendance corrections). Approval only fixes the Smart Geo summary of that day. It does not rewrite raw evidence, and official attendance is handled by HR as usual.

**Create:** `POST recovery/` with exactly these fields (unknown fields are rejected with HTTP 400):
```
{ "workingDate": "YYYY-MM-DD", "kind": "ADD_EVENT" | "CORRECT_TIME" | "EXCLUDE_EVENT",
  "payload": { ... see below ... }, "reason": "3 to 300 characters" }
```
Payload per kind (times are UTC milliseconds; extra keys inside `payload` are dropped, not stored):
- `ADD_EVENT`, for a missed arrival or exit: `{ "type": "CHECK_IN" | "CHECK_OUT", "detectedAtMs": <positive integer> }`
- `CORRECT_TIME`, for a wrong time on a real event: `{ "eventId": "<event id>", "detectedAtMs": <positive integer> }`
- `EXCLUDE_EVENT`, for an event that should not count: `{ "eventId": "<event id>" }`

`eventId` is the `id` of an event returned by `GET timeline/?date=YYYY-MM-DD`. Let the employee pick the event from that list. Do not let them type an id.

Rules checked when you submit (all return HTTP 400 with `data.code`):
- `INVALID_CORRECTION`: wrong or missing payload fields, an unknown `type`, a time that is not a positive whole number, or a time more than 2 days away from the working date.
- `INVALID_DATE`: the date is in the future or further back than the allowed window (31 days by default; it is a server rule, so show the server's message instead of a fixed number).
- `INVALID_REASON`: the reason is shorter than 3 or longer than 300 characters.
- `INVALID_REQUEST`: the kind is not allowed (only the three above; `ACKNOWLEDGE` and `REVERSE` are HR-only) or Smart Geo is not enabled for the employee.

Success is HTTP 201 and `data` is a request object:
```
{ "id", "employeeId", "workingDate", "kind", "payload", "reason", "status",
  "basisRevision", "l1Status", "l2Status", "createdAt", "decidedAt" }
```
`status` is `pending` (waiting for the first approver), `l2_pending` (waiting for the second), `approved`, `rejected` or `cancelled`. The employee never sends `basisRevision`; the server records it. Do not show it.

**List own requests:** `GET recovery/` (paged, newest first). **Cancel:** `POST recovery/<id>/cancel/` with no body, allowed only while `pending` or `l2_pending`. A decided request returns HTTP 409 `ALREADY_DECIDED`; someone else's or an unknown id returns 404.

**Approver screens (only for users who are an assigned approver):**
- `GET recovery/approvals/` lists requests waiting for the signed-in approver at their stage.
- `POST recovery/<id>/decision/` with `{ "approve": true | false, "remarks": "up to 300 characters, optional", "basisRevision": "<32 hex>, optional" }`. Leave `basisRevision` out; the server uses the one recorded on the request.
- Errors: `NOT_AUTHORIZED` (403: not your stage, your own request, or the second approver is the same person as the first), `ALREADY_DECIDED` (409), `REVISION_CONFLICT` (409: the day changed after the request was made, so show "This day changed, ask the employee to submit again"), `NOT_FOUND` (404).

After approval, the day's summary is recalculated within a few minutes. Refresh `today/` or `summaries/` to show it. If the employee is on LIVE mode, official attendance may differ from the corrected summary until HR resolves it; show the server's `officialAttendanceNotice` and do not promise an official change.

Note: `config/` returns `recovery: { lookbackDays }`, the number of days back a correction may be requested (a server rule, 31 by default). Use it in the `INVALID_DATE` message and to limit the date picker.

### 12. Location consent
The server can require the employee to accept location consent before Smart Geo runs. It is a server rule (off until an administrator turns it on), so always read the state and never assume.

- `GET consent/` returns `{ required, textVersion, state, givenVersion, decidedAt }`. `state` is `NOT_REQUIRED`, `REQUIRED`, `GRANTED` or `WITHDRAWN`. `config/` and `today/` carry the same `consent` block.
- `POST consent/` with `{ "textVersion": "<version you showed>" }` records acceptance. If the wording changed since you fetched it, the server answers HTTP 409 `CONSENT_VERSION_MISMATCH` with the current `textVersion`: fetch it again, show the new wording, and ask again. The app shows the consent wording itself; the server only stores which version was accepted.
- `POST consent/withdraw/` (no body) withdraws. New location data stops being accepted straight away. Stored data follows the server's retention rules.
- While consent is missing or withdrawn: `today/` shows `attendance: "CONSENT_REQUIRED"`, and token, upload and the daily face check answer HTTP 403 `CONSENT_REQUIRED` with `retryable: true`. Keep queued events on the phone, show the consent screen, and resume after the employee accepts. Do not retry in a loop.
- A withdrawn employee is never tracked, even if the server's "consent required" rule is off. Show a clear way to accept again.

### 13. Retention (nothing for the app to do)
The server erases exact coordinates of old events after a period an administrator sets, and keeps the events themselves, daily summaries and official attendance. Do not rely on old coordinates being returned: any field can come back empty for old days.

### 14. Push backup for the face-verification reminder
Local reminders (section 7) stay the first line. The server can also send a push if the employee arrived and still has not done the daily face check. It is a rule on the server (off until an administrator turns it on and Firebase is configured), so build it, but expect it to be silent until then.

- After sign-in, and whenever Firebase gives the app a new token, call `POST push/token/` with `{ "token": "<FCM registration token>" }` using the normal signed-in session. Success is `{ "registered": true }`. It is refused with the same errors as uploading (`DEVICE_NOT_AUTHORIZED`, `EMPLOYEE_NOT_ELIGIBLE`, `CONSENT_REQUIRED`, ...), so register only when `today/` is not blocked. Registering again replaces the old address.
- On sign-out call `DELETE push/token/`. The server also forgets the address itself on sign-out, device revoke and consent withdrawal.
- The push is generic text with data `{ "type": "VERIFY_FACE" }`. It is sent with high priority to an Android notification channel with id `face_verification`: create that channel in the app with high importance. Never put names, places or attendance details in anything you show from it.
- Tapping it, or receiving it with the app open, should open the face-verification screen. If `today/` no longer says `VERIFICATION_PENDING`, show the normal home screen instead.
- When verification is done, cancel the local reminders as before. The server stops its pushes by itself.
- Pushes are a second chance, not a guarantee: phone makers can delay or block them, and the server only learns about an arrival once the phone has uploaded it.

### 15. Device key attestation (at enrolment)

The server can check, offline, that the enrolled signing key lives in the phone's secure hardware, in an app that is really ours.

What the app must do:
1. Generate the signing key in the Android Keystore with `setAttestationChallenge(nonce)`, where `nonce` is the exact `nonce` string from the enrolment challenge, as UTF-8 bytes.
2. Read the key's certificate chain (leaf first) and send it in `device/enroll/` as `attestation`: a list of at most 6 base64 DER certificates, each at most 12000 characters.

What the server checks: the chain leads to a Google root loaded by an administrator; the leaf key is the enrolled key; the challenge matches; the key was generated on the device; the secure-hardware level; verified boot with a locked bootloader; the app package name and the app signing certificate digest.

Result (`attestation.status` on the device view): `VERIFIED`, `FAILED` (with `reasons`), `MISSING`, `NOT_CONFIGURED` (package, digests or roots not set yet) or `NOT_CHECKED` (mode off). The mode is the rule `attestation_mode`: `record` (default; enrolment always works, HR sees the result), `enforce` (a FAILED or MISSING proof is refused with 403 `DEVICE_ATTESTATION_FAILED`) or `off`. `NOT_CONFIGURED` never blocks.

Limits: no revocation check, and nothing about the phone after enrolment. HR list: `GET /api/attendance/auto/admin/attestation/`.

### 16. Owner decisions the app must reflect (2026-12-15)
- **The day counts from arrival.** When the employee enters the office area, that arrival time is their official IN time, and the day counts from then to the end of the day. They still must do the daily face check that day: with no face check there is no official attendance. Never promise the employee that arriving alone marks them in.
- **One face check a day.** The daily face check covers the whole day, valid for the same working day only. Tomorrow needs a new one. Show the reminder every day until it is done.
- **One in and one out.** The official day is one IN and one OUT. Short exits during the day (lunch) do not become separate punches, and the company's normal break is deducted once. Do not show an employee a break count that implies otherwise.
- **Server switches.** Consent, push, attestation and the automatic-attendance mode are administrator rules that start OFF. Always read the state from the server (`config/`, `today/`, `consent/`) and never assume it. Expect `NOT_ENABLED` and `CONSENT_REQUIRED` states during the pilot.
- **Unmarked days.** Payroll currently treats a day with no record as present, so a phone failure does not cut pay, but do not tell employees they can skip marking. Missed days should be fixed through the recovery request (section 11).

- **Values for the event fields.** `registrationGeneration`: the number returned as `registrationGeneration` by `device/enroll/`, `device/reauthorize/` and `device/status/` (it goes up by one each time the employee enrols a new phone); use the current value and read it again after every enrolment. `monitoringMode`: always the text `EMPLOYEE`. `attempt`: a whole number that starts at 1 and goes up by one on each redelivery of the same event; it is not signed and does not change the event's identity.
- **Which upload results are final.** Each event in an upload gets an `outcome`. `accepted` and `alreadyAccepted` mean done: remove the event from the queue. `rejected` (with any `code`) is permanent: never resend that event, drop it and keep the code in a local log without coordinates. `retryable` (code `BACKEND_UNAVAILABLE`) means keep it and try again later with backoff. A whole-request error is retryable only when the error body says `retryable: true`.

## END OF PROMPT
