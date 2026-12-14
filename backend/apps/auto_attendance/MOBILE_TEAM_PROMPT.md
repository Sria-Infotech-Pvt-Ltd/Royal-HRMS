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
- Every response is `{ "success": bool, "message": str, "data": ... }`. Errors have `data.code` (stable, machine-readable) and `data.retryable`. Branch on `code`, never on `message`.
- Employee endpoints use the normal AIRA login: `Authorization: Bearer <access token>` (the same token the rest of the Flutter app uses).
- Upload endpoint uses a separate device credential: `Authorization: AiraDevice <token>` (section 5). The upload worker must never hold the employee's login token.
- Dates and times: the server decides the working date and the verification time. Never send them. Event times are device UTC milliseconds.
- Pagination (list endpoints): `?page=&page_size=`; data has `count, page, page_size, total_pages, results`.

### 3. Screens and states
1. `GET config/` returns `feature`: `ENABLED` (carries `office{officeId, officeConfigVersion, latitude, longitude, radiusMeters, name, timezone}`, `employeeUid`, `projectId`, `environment`, `reminders` policy, `mode`), `NOT_ENABLED`, `BRANCH_GEOFENCE_NOT_CONFIGURED`, or any other value meaning "not available". For anything except `ENABLED`, show a short message and stop background work.
2. `GET today/` returns `attendance` as one of: `DEVICE_ENROLLMENT_REQUIRED`, `DEVICE_UNAUTHORIZED`, `WAITING_FOR_ARRIVAL`, `VERIFICATION_PENDING`, `VERIFIED_INSIDE`, `VERIFIED_OUTSIDE`, `NEEDS_REVIEW`, `INCOMPLETE_ATTENDANCE`, `COMPLETED`, `NOT_APPLICABLE`, `GEOFENCE_NOT_CONFIGURED`. Also `dailyAuthorization`, `summary` (seconds worked, first/last times), `device`, `serverTime`. Drive the home card from this; poll or refresh on open.
3. `GET timeline/?date=YYYY-MM-DD` (own evidence) and `GET summaries/` (own daily summaries, paged): history screens.
4. Recovery (forgot/failed detection): `GET recovery/`, `POST recovery/` (`workingDate`, `kind` = ADD_EVENT | CORRECT_TIME | EXCLUDE_EVENT, `payload`, `reason`), approvals `GET recovery/approvals/`, `POST recovery/<id>/decision/` (`approve`, `remarks`, `basisRevision`), `POST recovery/<id>/cancel/`. The `payload` shapes per kind are not documented here: get them from the backend team before building this screen. Do this screen last.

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
- Upload credential: `POST device/token/challenge/` `{fingerprint}` (no login needed) then sign the same challenge text and `POST device/token/` `{challengeId, fingerprint, signature}`. You get `{token, tokenType:"AiraDevice", expiresInSeconds (about 900), expiresAtMs, ...}`. The token only works for uploads, cannot be refreshed (run the challenge again), must be kept in memory only, and must never be logged. If the server answers `DEVICE_TOKEN_DISABLED`, uploads are switched off on the server: park the queue and retry later.
- Upload: `POST events/ingest/` with header `Authorization: AiraDevice <token>`, body `{"schemaVersion":1,"events":[...],"deviceProof":{"v":2,"fingerprint":"<fp>","signature":"<sig>"}}`.
  - Limits: at most 50 events and 128 KiB per request; rate limits (about 30 requests and 1000 events per 5 minutes, 5000 events a day). On `RATE_LIMITED` / HTTP 429 wait for `Retry-After`.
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
- The recovery `payload` shapes.
- Confirmation of the enrollment-code process with HR.

### 10. Reference material (read-only, in the repo)
`backend/geo_reference/aira_django_geo_reference/`: `device_security/` (Kotlin key, signing and batch proof code), `android_contracts/` (Kotlin and Dart models, queue and sync engine), `geofencing/`, `test_vectors/` (the published crypto vector), `documentation/`. It was written for a Firebase backend; the Firebase sign-in parts are replaced by the `AiraDevice` token and the endpoints above. Where the two differ, this prompt and the backend code win.

## END OF PROMPT
