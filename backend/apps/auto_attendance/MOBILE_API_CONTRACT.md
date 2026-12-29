# Smart Geo Attendance: API contract for the mobile team (2026-12-17)

Audience: the mobile team. Source: read from the running backend code (routes, serializers, services), not from memory. Every value below is a **placeholder**; no real token, key, employee or code is shown. Not every example was replayed against a live server: shapes come from the code, so tell the backend team if a real answer differs.

This file answers the contract questions. The longer build guide is `MOBILE_TEAM_PROMPT.md` (recovery request shapes are in its section 11). Where they differ, this file is newer.

## 0. Direct answers

**Does the backend enforce device authorization?** Partly.
- **Enforced, on every request:** the Smart Geo endpoints: `device/token/`, `events/ingest/`, `daily/activate/`, `push/token/`. The registration is checked live each time (state, epoch, fingerprint, employee active and eligible, consent). A revoked or suspended device is refused straight away, even with a token minted a moment earlier.
- **NOT enforced:** the rest of AIRA (login, normal Punch In/Out, leave, payslips, and so on). Login returns no device state, and no middleware or permission class on general APIs looks at the device. So a "Device Verification Required" screen that blocks the whole app is a **client-side gate** today: useful for UX, not a security control. A user with a valid login can still call the general APIs.
- **If app-wide enforcement is required, backend work is needed** (a login claim or a permission on the general APIs, plus a decision on who is exempt). Employees who are not enabled for Smart Geo have no device at all, so the gate must apply only when `config/` says `feature: "ENABLED"`. Do not block everyone else.

**Does automatic location attendance create official attendance?**
- **SHADOW mode (the default, and today's state): no.** It only records location events and a daily summary. Normal Punch In/Out stays the only official record.
- **LIVE mode: yes, but only behind several administrator switches**, all OFF by default and all OFF on the test backend. When on, after the daily face check the server writes official punches with source `geo` and runs the normal attendance calculation. Manual punches always win. The phone cannot tell which mode applies except through `mode` and `officialAttendanceNotice` from `config/` and `today/`. Show that text exactly as sent.

**Device approval and rejection.** There is no approval queue and no "pending request" object. The flow is code-based:
- HR (a manager in scope) opens enrolment for one employee. The server returns a one-time code. That is the approval.
- The employee enrols the phone with that code. A wrong, expired or used code is refused. The code locks after 5 wrong tries.
- HR revokes a device (`admin/employees/<id>/device/revoke/`). That is the rejection or removal. Revoking closes the device, kills every device token and deletes the push address.

## 1. Conventions
- Base: `{API_BASE}/api/attendance/auto/`. Envelope on every response: `{ "status": "success" | "error", "message": str, "data": ... }`. There is no `success` boolean.
- Errors: HTTP 4xx/5xx, `status: "error"`, and `data: { "code": "<STABLE_CODE>", "retryable": bool, ... }`. Branch on `code`, never on `message`.
- Employee endpoints: the normal AIRA login (`Authorization: Bearer <access token>`). Upload endpoint: `Authorization: AiraDevice <token>`.
- Smart Geo JSON uses camelCase. The face fields of `daily/activate/` are snake_case. Unknown request fields are refused with HTTP 400.
- Dates and the verification time are decided by the server. Event times are device UTC milliseconds.

## 2. Device: challenge, enrol, re-authorize, status
Key: ECDSA P-256 in the Android Keystore. `publicKey` = SPKI DER, base64. `fingerprint` = SHA-256 of the SPKI DER, 64 lowercase hex. Signature = ECDSA SHA-256, DER, base64. Text to sign (UTF-8, `\n` separated, no trailing newline): `geo-attendance-device-auth-v1`, `<employeeUid>`, `<challengeId>`, `<nonce>`, `<fingerprint>`, `<appId>`.

**Challenge** (login required; 10 per 5 minutes)
```
POST device/challenge/   { "purpose": "enroll" | "reauthorize" | "activate", "fingerprint": "<64 hex, not needed for enroll>" }
200  data: { "challengeId": "<32 hex>", "nonce": "<text>", "expiresAtMs": 1790000000000 }
```
Single use and short lived.

**Enrol** (login + key proof + HR code)
```
POST device/enroll/
{ "challengeId": "<32 hex>", "publicKey": "<base64>", "signature": "<base64>",
  "metadata": { "manufacturer": "...", "model": "...", "androidVersion": "...", "appVersion": "..." },
  "enrollmentCode": "XXXX-XXXX", "attestation": ["<base64 DER cert>", ...up to 6] }
200  data (success):    { "state": "authorized", "registryState": "active", "device": {...}, "authVersion": 3, "epoch": 4,
                          "expiresAt": null, "enforced": true, "registrationGeneration": 3 }
200  data (restricted): { "state": "restricted", "reason": "OTHER_DEVICE_REGISTERED" | "ENROLLMENT_CODE_REQUIRED" | "ENROLLMENT_CODE_INVALID" }
```
A retry with the same key after a lost response returns the same authorized result. One employee, one device; one key, one employee. Errors: `SIGNATURE_INVALID` 401, `CHALLENGE_INVALID` 400, `EMPLOYEE_NOT_ELIGIBLE` 403, `DEVICE_ATTESTATION_FAILED` 403 (only when the server enforces attestation), plus the feature codes in section 8.

**Re-authorize** (login + key proof, no code; for a suspended device)
```
POST device/reauthorize/   { "challengeId": "<32 hex>", "fingerprint": "<64 hex>", "signature": "<base64>" }
200  data: same shape as a successful enrol
403  DEVICE_NOT_AUTHORIZED   (no active device, a different key, or the device is revoked)
```

**Status after login** (login required; call this right after sign-in)
```
GET device/status/
200  data: { "state": "none" | "active" | "suspended" | "revoked",
             "device": { "fingerprint": "<hex>", "registeredAt": "<iso>", "manufacturer": "...", "model": "...", "appVersion": "...",
                         "attestation": { "status": "VERIFIED"|"FAILED"|"MISSING"|"NOT_CONFIGURED"|"NOT_CHECKED", "reasons": [], "attestedAt": null } } | null,
             "authVersion": 3, "epoch": 4, "expiresAt": null, "enforced": true, "registrationGeneration": 3 }
```
Reading the status creates an empty registration row if none exists (state `none`); that is harmless.

**What the app should do after login (suggested):**
1. `GET config/`. If `feature` is not `ENABLED`, there is no device gate: do nothing Smart Geo.
2. `GET device/status/` (or read `today/.attendance`):
   - `none` → `DEVICE_ENROLLMENT_REQUIRED`: show the enrol screen (needs the HR code).
   - `suspended` → show "Authorize this phone" and run re-authorize. No code needed.
   - `revoked` → show "Contact HR". It needs a new code from HR.
   - `active` → proceed.
3. Compare the phone's own fingerprint with `device.fingerprint`. A mismatch means this phone is not the registered one.

**Ask HR for a new phone code** (login required; for a lost or replaced phone)
```
POST device/request-code/        body: {"reason": "<3 to 300 characters>"}   (reason is REQUIRED; any other field is refused with 400)
200  data: { "status": "requested" | "already_requested", "requestedAt": "<iso>" }
400  INVALID_REQUEST  (reason missing, blank, under 3 characters, over 300 characters, or an unexpected field)
403  EMPLOYEE_NOT_ELIGIBLE  (Smart Geo is not switched on for this employee: "contact HR")
```
This issues and sends NO code. It only flags the employee on HR's Smart Geo screen, together with the reason, which HR reads before giving a code (the reason is kept in the audit log). Asking again while HR has not yet given a code returns `already_requested` and keeps the FIRST reason. HR removes the old phone if needed, gives a code, and the code is emailed to the employee; then the normal enrol flow applies. Suggested screen: on the enrol screen add "Lost your phone? Ask HR for a new code" with a required "Why do you need a new code?" field (3 to 300 characters, counter), then show "Request sent. HR will email you a code."

**BREAKING CHANGE for the mobile app:** the old empty body `{}` now returns 400. Mobile team, three steps:
1. Add a required "Reason" text field (3 to 300 characters after trimming) to the "Ask HR for a new code" screen; keep the button disabled until it is valid.
2. Send it as `POST device/request-code/` with body `{"reason": "<text>"}` and nothing else.
3. On 400 show the returned `message`; treat 200 `requested` and `already_requested` as before.

## 3. Employee-device binding
- One active device per employee (`registrationGeneration` goes up by one on each new enrolment) and one key per employee.
- Binding is by the Keystore public key. The server stores the public key and the fingerprint, never a private key.
- Re-authorizing proves possession of the same key. A reinstall or "clear data" loses the key; the server then still holds the old device until HR revokes it, and HR must issue a new code.

## 4. Sign-out and key retention
- **App side:** on sign-out keep the Keystore key (it is non-exportable and is needed to re-authorize). Delete the in-memory device token, the queue ownership marker if you use one, and call `DELETE push/token/`.
- **Server side, on logout, password change or reset, deactivation, or "sign out everywhere":** the active registration becomes `suspended`, its `epoch` goes up (every outstanding device token dies), and the push address is deleted. Nothing else is deleted; the device record and public key stay.
- **Next sign-in:** `device/status/` says `suspended` → `device/challenge/` (reauthorize) → `device/reauthorize/` → register the push address again.
- **Revoked** (by HR) is final until a new code: the device row is closed and the key can enrol again only with a fresh code.

## 5. Location configuration, consent and permissions
```
GET config/
200  data (enabled): { "feature": "ENABLED", "mode": "shadow" | "live", "employeeUid": "<uuid>", "projectId": "<id>", "environment": "<env>",
                       "office": { "officeId": "<branch id>", "officeConfigVersion": 4, "name": "<branch name>", "latitude": 0.0,
                                   "longitude": 0.0, "radiusMeters": 50, "timezone": "Asia/Kolkata" },
                       "reminders": { ...policy... }, "recovery": { "lookbackDays": 31 },
                       "officialAttendanceNotice": "<server text>", "consent": { ...see below... } }
200  data (otherwise): { "feature": "FEATURE_DISABLED" | "NOT_ENABLED" | "BRANCH_GEOFENCE_NOT_CONFIGURED" | "NOT_CONFIGURED" }
```
Re-register the geofence when `officeConfigVersion` changes. The radius is a server value; never hard-code it.

Consent (the server stores the accepted version only; the app shows the wording):
```
GET  consent/            data: { "required": true, "textVersion": "v1", "state": "NOT_REQUIRED"|"REQUIRED"|"GRANTED"|"WITHDRAWN", "givenVersion": null, "decidedAt": null }
POST consent/            { "textVersion": "v1" }  -> 409 CONSENT_VERSION_MISMATCH if the wording changed (fetch again)
POST consent/withdraw/   (no body)
```
While consent is missing or withdrawn: `today/.attendance = "CONSENT_REQUIRED"`, and token, upload and the daily check answer 403 `CONSENT_REQUIRED` (retryable). Keep queued events and show the consent screen.

Android location permissions (foreground, background, notifications) are the app's job. The server cannot see them. Do not start background work until consent and both location permissions are in place.

## 6. Daily face verification
```
POST device/challenge/  { "purpose": "activate", "fingerprint": "<hex>" }
POST daily/activate/
{ "challengeId": "<32 hex>", "fingerprint": "<64 hex>", "signature": "<base64>",
  "latitude": 0.0, "longitude": 0.0, "accuracy": 12.0,
  "face_embedding": [ ...at most 2048 finite numbers... ], "liveness_passed": true, "liveness_score": 0.0,
  "capture_session_id": "<8-64 chars A-Za-z0-9->" }
200  data: { "workingDate": "2026-12-17", "verifiedAt": "<iso>", "branchId": 1, "identityAssurance": "FACE_VERIFIED", "alreadyActivated": false }
```
Use the same capture, liveness and descriptor component as the normal punch screen. The descriptor is checked for length, finite values and an all-zero vector. Codes: `FACE_FAILED` 401, `FACE_BLOCKED` 429 (own limit, carries `retry_after_seconds`), `FACE_REQUIRED` 400, `NOT_AT_OFFICE` / `NOT_AT_MONITORING_BRANCH` 403, `NOT_ELIGIBLE_TODAY` 403, `NOT_APPLICABLE_TODAY` 409, `BRANCH_GEOFENCE_NOT_CONFIGURED` 409, `DEVICE_NOT_AUTHORIZED`, `AUTHORIZATION_SUSPENDED`, `AUTHORIZATION_EXPIRED`, `RATE_LIMITED`. Idempotent.

`today/` also carries `officialFaceVerifiedToday` (bool, new): true when the employee already made a face-verified punch of their own today. It only stops reminders. `attendance` stays `VERIFICATION_PENDING` until this daily check is done. Treat the field as optional.

`today/` also carries `officialFaceVerifiedAt` (ISO time, or null; new): the time of that employee's FIRST face-verified punch of their own today (web, mobile or voice; Smart Geo's own punches are excluded). When `officialFaceVerifiedToday` is true, do NOT ask for the daily face check and do not show "face verification pending". Show instead, in the office timezone, "You already punched in today at HH:MM. Nothing more to do." The server still keeps `attendance` at `VERIFICATION_PENDING` and the Smart Geo day at review, because a web punch does not prove the registered phone or the place; your official attendance is that punch. If the field is missing (older server), fall back to the current screen. Treat both fields as optional.

## 7. Geofence events: token and upload
```
POST device/token/challenge/  { "fingerprint": "<hex>" }                         (no login)   -> challenge as above
POST device/token/            { "challengeId", "fingerprint", "signature" }       (no login)
200  data: { "token": "<opaque, never log>", "tokenType": "AiraDevice", "scope": "ingest", "expiresAtMs": 1790000900000,
             "expiresInSeconds": 900, "authVersion": 3, "epoch": 4, "employeeUid": "<uuid>" }
503  DEVICE_TOKEN_DISABLED (uploads switched off on the server: park the queue)

POST events/ingest/   Authorization: AiraDevice <token>
{ "schemaVersion": 1, "events": [ { "id": "<uuid v4>", "employeeUid": "<uuid>", "projectId": "<id>", "environment": "<env>",
    "officeId": "<id>", "officeConfigVersion": 4, "registrationGeneration": 3, "type": "CHECK_IN"|"CHECK_OUT",
    "detectedAtMs": 1790000000000, "source": "GEOFENCE_TRANSITION"|"INITIAL_LOCATION_CHECK"|"BOOT_RECONCILIATION",
    "classification": "BOUNDARY_TRANSITION"|"INITIAL_PRESENCE"|"RECONCILIATION", "monitoringMode": "EMPLOYEE",
    "latitude": 0.0, "longitude": 0.0, "accuracyMeters": 14.0, "attempt": 1 } ],
  "deviceProof": { "v": 2, "fingerprint": "<hex>", "signature": "<base64>" } }
200  data: { ...batch summary..., results: [ { "index": 0, "eventId": "<uuid>", "outcome": "accepted"|"alreadyAccepted"|"rejected"|"retryable", "code": "<CODE>" } ] }
```
Valid pairs: GEOFENCE_TRANSITION with BOUNDARY_TRANSITION; INITIAL_LOCATION_CHECK with INITIAL_PRESENCE (CHECK_IN only); BOOT_RECONCILIATION with RECONCILIATION (weaker evidence than a real boundary event). Delete a queued event on `accepted`, `alreadyAccepted` or a permanent `rejected`; keep it on `retryable` (`BACKEND_UNAVAILABLE`), 5xx and 429. Limits are server rules: read them, never hard-code them. The batch-proof text is defined in the reference package (`device_binding.md` section 8.3); port it and pass its test vector.

## 8. Push address (face-check reminder)
```
POST   push/token/   { "token": "<FCM registration token>" }     -> data: { "registered": true }   (replaces the old address)
DELETE push/token/                                                 (on sign-out)
```
Needs an active device, eligibility and consent; otherwise the same codes as upload. The server sends: notification title and body (generic), `data: {"type":"VERIFY_FACE"}`, Android channel `face_verification`, high priority. While the app is open Android shows no banner; refresh the card instead.

## 8b. The employee's day (new): times in and out
```
GET day/?date=YYYY-MM-DD      (same sign-in as today/ and timeline/)
```
Answers 200 for any valid date. It is the employee's OWN day only, with no coordinates. `date` missing or not `YYYY-MM-DD` gives 400 `INVALID_DATE`.
```
data: {
  "workingDate": "2026-12-22", "hasData": true,
  "status": "NO_RECORDED_EVENTS|REVIEW_REQUIRED|INCOMPLETE|PROVISIONAL|COMPLETED_OBSERVED", "reviewRequired": false,
  "currentState": "INSIDE|OUTSIDE|UNKNOWN",
  "firstInAt": "<ISO time>|null", "lastOutAt": "<ISO time>|null",
  "timesIn": 3, "timesOut": 3,
  "periods": [ { "kind": "INSIDE|OUTSIDE", "startAt": "<ISO>", "endAt": "<ISO>|null", "seconds": 6600,
                 "confidence": "CONFIRMED|OBSERVED|UNVERIFIED|ADMIN|VERIFIED|null", "isOpen": false } ],
  "totals": { "confirmedSeconds": 27900, "observedSeconds": 0, "unverifiedSeconds": 0, "outsideSeconds": 4500 },
  "officialAttendanceNotice": "<show exactly as sent>"
}
```
- `periods` are in time order. `INSIDE` is a stay at the office, `OUTSIDE` is time away between two stays. `isOpen: true` means it has started and not ended (`endAt` is null); `seconds` then counts up to now.
- `timesIn` = number of stays; `timesOut` = number of stays that ended (the open one is not counted). A trailing "outside" after the last departure of a finished day is not listed.
- `hasData: false` means nothing was recorded for that day. It is NOT an absence.
- Times are UTC; show them in the office timezone (`config/.office.timezone`). Show `officialAttendanceNotice` exactly: in shadow mode this is evidence only, not the official attendance.

## 8c. Attendance history (new): arrival, departure, breaks, net working time
Smart Geo only. It never reads or writes official Punch In/Out. Same sign-in as `day/`. Built on the same calculation as `day/` and the daily summary (no second calculation), and it carries no coordinates.
```
GET history/day/?date=YYYY-MM-DD            own day: summary + breaks + events
GET history/month/?year=YYYY&month=M        own month: one row per day that has data + month totals
GET history/events/?date=YYYY-MM-DD         own day: only the sanitized events, oldest first
HR (auto_attendance.manage, same scope rules as admin/.../day/ and summaries/; 404 outside scope; no evidence permission needed):
GET admin/employees/<uuid>/history/day/?date=      GET admin/employees/<uuid>/history/month/?year=&month=
```
Errors: 400 `INVALID_DATE` for a missing/malformed date, a date in the future, a month that is not 1-12, a future month, or anything older than 24 months. 401 without sign-in. Month rows of the admin route only include days recorded at branches inside the admin's scope.

**`history/day/` response (`data`)**
```
{ "date": "2026-12-22", "timezone": "Asia/Kolkata",
  "branch": { "id": "<branch id>", "name": "<branch name>" } | null,
  "hasData": true, "isProvisional": false,
  "summary": {
    "firstCheckIn": "2026-12-22T09:00:00+05:30" | null,  "lastCheckOut": "2026-12-22T18:00:00+05:30" | null,
    "totalDurationMinutes": 540, "totalDurationSeconds": 32400,
    "totalBreakMinutes": 60,     "totalBreakSeconds": 3600,
    "netWorkingMinutes": 540,    "netWorkingSeconds": 32400,   // breaks are INCLUDED (see below)
    "presenceMinutes": 480,      "presenceSeconds": 28800,     // time actually inside the office
    "breaksIncludedInNet": true,
    "breakCount": 2, "arrivalCount": 3, "departureCount": 3,
    "status": "IN_PROGRESS|ON_BREAK|COMPLETED|INCOMPLETE|PENDING_VERIFICATION|REJECTED|NO_RECORDED_EVENTS",
    "engineStatus": "<raw engine status: NO_RECORDED_EVENTS|REVIEW_REQUIRED|INCOMPLETE|PROVISIONAL|COMPLETED_OBSERVED>",
    "verificationStatus": "VERIFIED|UNVERIFIED", "reviewRequired": false,
    "reviewReasons": ["FLAGGED_EVENTS|ELIGIBILITY_UNVERIFIED|KNOWN_INELIGIBLE_EVENTS|AMBIGUOUS_TIMESTAMPS|REPEATED_TRANSITIONS|CONFLICTING_EVENT_CONTENT|FUTURE_EVENTS|ELIGIBILITY_GAP|UNVERIFIED_PRESENCE|INELIGIBLE_PRESENCE_TIME|UNCONFIRMED_OUTSIDE_TIME"], "dailyVerificationMissing": false,
    "currentState": "INSIDE|OUTSIDE|UNKNOWN",
    "carriedOverFromPreviousDay": false, "continuesToNextDay": false,
    "issues": ["MISSING_CHECK_IN|MISSING_CHECK_OUT|ARRIVAL_WITHOUT_DEPARTURE|CONTINUES_PAST_MIDNIGHT|DUPLICATE_OR_REPEATED_EVENTS|AMBIGUOUS_TIMESTAMPS"],
    "rejectedEventCount": 0 },
  "breaks": [ { "breakNumber": 1, "breakStart": "<ISO>", "breakEnd": "<ISO>" | null, "durationMinutes": 45, "durationSeconds": 2700,
                "status": "COMPLETED|ONGOING" } ],
  "events": [ <event, see below> ],
  "officialAttendanceNotice": "<show exactly as sent>" }
```
**Event** (same object in `day.events` and in `history/events/` -> `data: { date, timezone, events }`):
`{ "id", "eventType": "CHECK_IN|CHECK_OUT", "eventTimestamp": "<ISO>", "eventSource": "GEOFENCE_TRANSITION|INITIAL_LOCATION_CHECK|BOOT_RECONCILIATION", "eventStatus": "ACCEPTED|FLAGGED|REJECTED", "verificationStatus": "VERIFIED|UNVERIFIED", "branch": { "id", "name" }, "receivedAt": "<ISO server receipt time>", "countsInCalculation": true }`.
Never present: latitude, longitude, accuracy, geofence internals, device ids, fingerprints, tokens, keys, signatures, attestation, hashes, validation-flag text. Refused events (stored separately, without type or branch) are only COUNTED in `summary.rejectedEventCount`, never listed.

**`history/month/` response (`data`)**
```
{ "year": 2026, "month": 12, "timezone": "Asia/Kolkata",
  "days": [ { "date", "firstCheckIn", "lastCheckOut", "totalDurationMinutes", "totalBreakMinutes", "totalBreakSeconds", "netWorkingMinutes",
              "netWorkingSeconds", "breakCount", "arrivalCount", "departureCount", "status", "verificationStatus", "isProvisional", "issues": [], "reviewReasons": [], "dailyVerificationMissing": false } ],      // only days with data, by date
  "totals": { "daysWithData", "totalNetWorkingMinutes", "totalBreakMinutes", "totalNetWorkingSeconds", "totalBreakSeconds" } }
```
A day row has the same numbers as `history/day/` for the same day. Cost: one query on the stored daily summaries and one on the month's event times; only a day that is still open (today) or has repeated/unmatched/ambiguous events is recalculated with the day service so it still matches. Month totals add exact seconds, then round down once.

**Calculation rules**
- Arrival = the first accepted/flagged CHECK_IN of the date; departure = the last CHECK_OUT, but only when it is the date's last event. A date that ends with a CHECK_IN (still inside) has `lastCheckOut: null`: an unmatched check-in never creates a departure.
- A break = an OUT followed by the next IN on the same date, between two stays. Breaks are measured one by one and summed. Total duration = presence + breaks. **Net working time = total duration: breaks are INCLUDED in the working day and are NOT deducted (owner decision, 29 Dec 2026)**; the 8-hour day therefore includes its breaks. `presenceMinutes`/`presenceSeconds` give the time actually inside the office (net minus breaks), and `breaksIncludedInNet` is always `true` so the app can word the screen. Earlier builds returned net = presence; do not subtract `totalBreakMinutes` from `netWorkingMinutes` any more. While the person is on an open (unmatched) CHECK_OUT, that break is listed with `status: ONGOING`, `breakEnd: null`, `durationMinutes` up to now; it is NOT added to `totalBreakMinutes` or `breakCount`, and net time does not grow while the person is outside until they return and `lastCheckOut` is that provisional departure.
- Minutes are whole minutes, rounded down, per field; the `*Seconds` fields are exact. Never negative.
- `reviewReasons` = the engine's own list of why the day needs review (sorted, de-duplicated; empty when `reviewRequired` is false). It is exposed as-is: it is not recalculated and it never marks a day verified. Unknown codes may appear later: show a generic line for any code you do not know. `NO_DAILY_VERIFICATION` is no longer in this list: it is reported on its own as `dailyVerificationMissing` (below).
- `issues` codes: `MISSING_CHECK_OUT` = the day's LAST arrival has no departure (the only case where you may say "no departure was recorded"). `ARRIVAL_WITHOUT_DEPARTURE` = an earlier arrival was followed by another arrival with no departure between, and the day itself does end with a departure; the earlier arrival is not counted. Word it as "an arrival has no matching departure", never as "no departure recorded for this day". `MISSING_CHECK_IN` = a departure with no arrival before it.
- `dailyVerificationMissing` = `true` when the day has Smart Geo events but the Smart Geo daily face check was not done. It is information only: it does NOT make the day `PENDING_VERIFICATION`, does not set `reviewRequired`, and does not affect official attendance (a website punch never counts as this check). Show it as a separate, calm note (for example "Smart Geo daily face check not done"), never as an error. The day's `status` is worked out from the events alone (`IN_PROGRESS`, `ON_BREAK`, `INCOMPLETE`, `COMPLETED`); `PENDING_VERIFICATION` now means a real data problem (flagged, repeated, conflicting or ineligible events).
- `arrivalCount` / `departureCount` = how many arrivals / departures are STORED for the date (the same events `events` lists, in the branch of the day), including a repeated one (it has `countsInCalculation: false` and the issue `DUPLICATE_OR_REPEATED_EVENTS`). Refused events are not included. They are counts for display; the totals do not use them.
- Rejected events never count. Same-instant duplicates count once (`countsInCalculation: false` on the extra) and add `DUPLICATE_OR_REPEATED_EVENTS`. Same-instant IN and OUT cannot be ordered: neither counts (`AMBIGUOUS_TIMESTAMPS`). Events arriving late are sorted by the time the phone detected them, not by receipt, so the day is the same whatever the arrival order.
- `isProvisional: true` = the date is not over yet: totals run up to now and will still change. A finished date is never provisional; if it is incomplete the status says so.
- Accepted never means verified: `verificationStatus` is `VERIFIED` only when the daily face verification exists for the date. An event is `VERIFIED` only if accepted and detected at/after that verification.

**Status table (first match wins)**
| status | when |
|---|---|
| NO_RECORDED_EVENTS | nothing recorded and nothing refused (`hasData: false`; not an absence) |
| REJECTED | only refused events exist for that date |
| PENDING_VERIFICATION | the engine needs review (flagged events, no daily face verification, repeated or ambiguous events and so on) |
| INCOMPLETE | events but no arrival; or the date ended with the person inside / an unmatched departure |
| IN_PROGRESS | today, inside now |
| ON_BREAK | today, outside now, after at least one arrival |
| COMPLETED | the date is over, nothing missing, no review needed |
Check `currentState` and `verificationStatus` when `PENDING_VERIFICATION` hides the live state.

**Dates, timezone and overnight**
- Every instant is ISO-8601 with its offset (`+05:30`) in `timezone` (the engine's office zone, Asia/Kolkata today). The date a stored event belongs to is its LOCAL date in that zone (a 00:30 IST arrival belongs to that local day, not to the UTC day before). There is no per-branch timezone in this system today: the zone comes from the calculation (the geofence version's zone, default Asia/Kolkata).
- A stay across local midnight is split by date. The first date shows `continuesToNextDay: true`, `lastCheckOut: null`, `CONTINUES_PAST_MIDNIGHT` and status INCOMPLETE; the next date shows `carriedOverFromPreviousDay: true`, `firstCheckIn: null`, counts from 00:00 and has the real departure. A break that itself crosses midnight is not counted as a break on either date.

**Example (sanitized; the owner's worked example, a verified finished day)**
```
{ "status": "success", "message": "Attendance history.", "data": {
  "date": "2026-12-22", "timezone": "Asia/Kolkata", "branch": { "id": "<branch id>", "name": "Main Office" }, "hasData": true, "isProvisional": false,
  "summary": { "firstCheckIn": "2026-12-22T09:00:00+05:30", "lastCheckOut": "2026-12-22T18:00:00+05:30",
    "totalDurationMinutes": 540, "totalDurationSeconds": 32400, "totalBreakMinutes": 60, "totalBreakSeconds": 3600,
    "netWorkingMinutes": 540, "netWorkingSeconds": 32400, "presenceMinutes": 480, "breaksIncludedInNet": true, "breakCount": 2, "status": "COMPLETED", "engineStatus": "COMPLETED_OBSERVED",
    "verificationStatus": "VERIFIED", "reviewRequired": false, "currentState": "OUTSIDE", "carriedOverFromPreviousDay": false,
    "continuesToNextDay": false, "issues": [], "rejectedEventCount": 0 },
  "breaks": [ { "breakNumber": 1, "breakStart": "2026-12-22T13:00:00+05:30", "breakEnd": "2026-12-22T13:45:00+05:30", "durationMinutes": 45, "durationSeconds": 2700, "status": "COMPLETED" },
              { "breakNumber": 2, "breakStart": "2026-12-22T15:30:00+05:30", "breakEnd": "2026-12-22T15:45:00+05:30", "durationMinutes": 15, "durationSeconds": 900, "status": "COMPLETED" } ],
  "events": [ { "id": "<event id>", "eventType": "CHECK_IN", "eventTimestamp": "2026-12-22T09:00:00+05:30", "eventSource": "GEOFENCE_TRANSITION",
                "eventStatus": "ACCEPTED", "verificationStatus": "VERIFIED", "branch": { "id": "<branch id>", "name": "Main Office" },
                "receivedAt": "2026-12-22T09:00:05+05:30", "countsInCalculation": true } ],
  "officialAttendanceNotice": "<text from the server>" } }
```
Today, on a break since 13:00 (it is 15:00): `status: "ON_BREAK"`, `isProvisional: true`, `lastCheckOut: "...T13:00:00+05:30"`, `breaks: [ { "breakNumber": 1, "breakStart": "...T13:00:00+05:30", "breakEnd": null, "durationMinutes": 120, "durationSeconds": 7200, "status": "ONGOING" } ]`, `breakCount: 0`, `totalBreakMinutes: 0`.

## 9. Recovery and corrections
Employee: `GET recovery/` (paged), `POST recovery/` `{ "workingDate", "kind": "ADD_EVENT"|"CORRECT_TIME"|"EXCLUDE_EVENT", "payload": {...}, "reason": "3-300 chars" }` (201), `POST recovery/<id>/cancel/`. Approver: `GET recovery/approvals/`, `POST recovery/<id>/decision/` `{ "approve": bool, "remarks": "", "basisRevision": "<optional 32 hex>" }`. Status `pending | l2_pending | approved | rejected | cancelled`. Payload shapes and error codes (`INVALID_CORRECTION`, `INVALID_DATE`, `INVALID_REASON`, `ALREADY_DECIDED` 409, `REVISION_CONFLICT` 409, `NOT_AUTHORIZED` 403) are in `MOBILE_TEAM_PROMPT.md` section 11. Approval fixes only the Smart Geo summary; official attendance is handled by HR.

## 10. Error codes (all employee-facing codes found in the code)
| Code | HTTP | Meaning / what to do |
|---|---|---|
| `CHALLENGE_INVALID` | 400 | Challenge unknown, used or expired. Ask for a new one. |
| `SIGNATURE_INVALID` | 401 | Proof does not verify. Check the signed text and the key. |
| `DEVICE_NOT_AUTHORIZED` | 403 | No active device for this key. Enrol or ask HR. |
| `AUTHORIZATION_SUSPENDED` | 403 | After sign-out. Re-authorize. |
| `AUTHORIZATION_EXPIRED` | 403 | Re-authorize. |
| `EMPLOYEE_NOT_ELIGIBLE` | 403 | Smart Geo not enabled for this employee. |
| `CONSENT_REQUIRED` | 403 | Show consent. Retryable. |
| `DEVICE_TOKEN_INVALID` | 401 | Token no longer matches the registration. Ask for a new token. Retryable. |
| `DEVICE_TOKEN_DISABLED` | 503 | Uploads off on the server. Park the queue. |
| `DEVICE_ATTESTATION_FAILED` | 403 | Server enforces attestation and the proof failed. |
| `FACE_FAILED` / `FACE_REQUIRED` / `FACE_BLOCKED` | 401 / 400 / 429 | See section 6. |
| `NOT_AT_OFFICE`, `NOT_AT_MONITORING_BRANCH`, `NOT_ELIGIBLE_TODAY` | 403 | Daily check refused. |
| `NOT_APPLICABLE_TODAY`, `BRANCH_GEOFENCE_NOT_CONFIGURED` | 409 | Nothing to verify today / no fence. |
| `CONSENT_VERSION_MISMATCH` | 409 | Fetch the wording again. |
| `RATE_LIMITED` | 429 | Wait for `Retry-After` / `retry_after_seconds`. Retryable. |
| `SERVICE_UNAVAILABLE` | 503 | Temporary. Retryable. |
| `INVALID_REQUEST` | 400 | Bad body or unknown field. |
Feature-level answers (`FEATURE_DISABLED`, `NOT_ENABLED`, `NOT_CONFIGURED`) arrive as 403 or 503 codes from the challenge and enrol routes, and as the `feature` value from `config/`.

## 11. HR-side device endpoints (for reference; not for the employee app)
Manager in scope only. `GET admin/employees/<id>/device/` (state), `POST admin/employees/<id>/device/open-enrollment/` `{ "reason": "", "windowHours": 1 }` returns `{ "enrollmentCode", "enrollmentExpiresAt" }` (shown once), `POST admin/employees/<id>/device/revoke/` `{ "reason": "3-300 chars" }`. There is no HR screen for these yet.

## Push for ordinary notifications (leave, payslip, birthday, approvals ...)

Every in-app notification now also arrives as a Firebase push to the address registered with `POST push/token/` (same address as the face-check reminder).
- FCM `notification`: `title` = the notification title, `body` = the first 120 characters of its message on one line. No Android channel is set, so the app's default channel is used.
- FCM `data`: `type` = `NOTIFICATION`, `notification_id`, `module`, `reference_id`. On tap, open the notification list (or the screen for `module`/`reference_id`); the face-check reminder keeps `type` = `VERIFY_FACE`.
- Only phones with a registered push address get it (today that means Smart Geo employees). The server does nothing until `AUTO_ATTENDANCE_FCM_PROJECT_ID` and `AUTO_ATTENDANCE_FCM_CREDENTIALS_FILE` are set and Celery is running.
