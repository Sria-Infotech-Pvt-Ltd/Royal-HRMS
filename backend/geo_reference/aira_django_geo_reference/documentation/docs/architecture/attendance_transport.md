# Real attendance transport (Task 7.3.3)

Pipeline: native detection → SQLite queue → WorkManager → native Firebase authentication → `ingestAttendanceEvents` callable → Firestore
transaction → server acknowledgement → local delivery state. It runs in the WorkManager process: **no Flutter engine, isolate or screen**.

## Architecture

* **SDK, not custom HTTP.** `firebase-functions` (BoM 35.2.0 → 23.0.0, the version FlutterFire already resolves) is now on the app's compile classpath. The SDK attaches
  the signed-in user's token itself; no token is read, stored or logged by transport code. Resolved runtime versions are unchanged (auth 25.0.0, common 23.0.0, functions 23.0.0).
* `CallableAttendanceTransport` (implements `AttendanceTransport`) → `FunctionsGateway` seam → `SdkFunctionsGateway`
  (`FirebaseFunctions.getInstance(namedApp, "asia-south1")`, `useEmulator(host, functionsPort)` for the emulator, 40 s bound).
* `AttendanceRequestBuilder` (pure) and `AttendanceResponseParser` (pure) own the contract; the transport only orchestrates.
* `SyncComponents.transport(context)` always returns the real transport. `transportOverride` is a unit-test seam never assigned by production code (architecture-tested).
  `UnavailableTransport` is no longer wired.

## Environment isolation and the production gate

The endpoint comes **only** from the validated persisted `NativeFirebaseConfig` (now with `functionsPort`; emulator requires it). Event metadata can never select it:
config project/environment, session and every event must equal the sync identity, otherwise `CONFIG_MISMATCH` / `FOREIGN_EVENT` and **no call is made**.
Emulator config is accepted only in debuggable builds. Production is gated by `TransportActivation.PRODUCTION_UPLOADS_ENABLED`, a BuildConfig value that is `false` unless the build is made with the Gradle property `productionUploads=true` (exactly `true`; asserted `false` by default in a unit test): the shipped release build reports `transportAvailable=false`, probes the session informationally and sends nothing.
**Enabling production is a deliberate, owner-approved build flag (`-PproductionUploads=true` or env `ORG_GRADLE_PROJECT_productionUploads=true`) that needs the approval checklist below.** Such a build is for controlled synthetic testing only while App Check is not enforced. The `ENFORCE_APP_CHECK` server flag is unchanged.

## Request contract (derived from `ingest_validation.ts`)

`{schemaVersion: 1, events: [...]}`, ≤ 50 events, ≤ 120 000 JSON chars (server limit 128 KiB). Per event, exactly the server's allowed keys:
`id, employeeUid, projectId, environment, officeId, officeConfigVersion, registrationGeneration, type, detectedAtMs, source, classification, monitoringMode ("EMPLOYEE"), latitude, longitude, accuracyMeters, attempt`.
Absent optionals are **omitted** (the server treats missing and null alike; the content hash normalizes both to null). Nothing is rounded, rewritten or invented; the original
uuid and content are reused on every retry (`attempt` is not part of the idempotency hash).
**SDK quirk (found by inspecting the SDK):** the Functions SDK encodes a Kotlin `Long` as an `Int64Value` wrapper object, which the server rejects. `detectedAtMs` is therefore sent as a
Double (exact below 2^53; round-trip tested through the SDK's own serializer). An event that cannot be represented (non-finite coordinate, half a coordinate pair, bad timestamp) is excluded
with `Rejected("NOT_SERIALIZABLE")` without touching its neighbours; overflow events are left for the next claim (`BATCH_FULL` / `REQUEST_FULL`).

## Response validation

Supported `schemaVersion` only (else request-level `UNSUPPORTED_RESPONSE_VERSION`). A result acknowledges an event only if its `index` is in range **and** its `eventId` equals that
event's own uuid. Duplicate index entries, unknown indexes/ids, missing entries, unknown outcome strings → the event gets **no outcome** (the engine retries it; never SYNCED, never lost).
`accepted`/`alreadyAccepted` require a positive `ackedAtMs`, else `Retryable("MALFORMED_ACK")`. Codes are sanitized to `[A-Z0-9_]{1,40}`.

## Outcome and error mapping

| Server | Queue |
|---|---|
| accepted | SYNCED with the server `receivedAt` |
| alreadyAccepted (uuid matches) | SYNCED with the **original** server time |
| retryable | RETRY_WAIT with the existing exponential backoff |
| authRequired / authorizationDenied | BLOCKED_AUTH (events kept; resume when a valid session exists) |
| rejected (`EMPLOYEE_MISMATCH`, `ENVIRONMENT_MISMATCH`) | **BLOCKED_AUTH, not REJECTED**: it means "this request was not made by the owner/environment", never a verdict on the event |
| rejected (other) | REJECTED (terminal, preserved, never retried, never deleted) |
| UNAUTHENTICATED / PERMISSION_DENIED (request level) | every sent event → authRequired / authorizationDenied |
| RESOURCE_EXHAUSTED | retry with at least 5 minutes (the server window) |
| UNAVAILABLE, DEADLINE_EXCEEDED, INTERNAL, CANCELLED, network, unexpected SDK error, INVALID_ARGUMENT/OUT_OF_RANGE (protocol) | request-level failure: all events retried with their original ids |

A timeout is never treated as proof the server did not accept; the retry returns `alreadyAccepted`.

## Authentication, account switching and logout

Before dispatch the engine re-checks the identity epoch **and** `session.isCurrent()` (epoch + signed-in uid), and the gateway checks `currentUser.uid == identity uid` immediately before
the SDK call. Residual race: the SDK attaches whoever is signed in at the instant it builds the call. If that were someone else, the server (final authority) answers `EMPLOYEE_MISMATCH` for the
other employee's events, which maps to BLOCKED_AUTH (events preserved), and it can never accept employee A's event as employee B (the uid is checked server-side). An already-dispatched request may
finish after logout: its acknowledgements are applied by claim id to exactly the claimed events (stale-ack protection), never to the new identity.

## REST authorization review (7.3.2 code)

Production uses HTTPS to `firestore.googleapis.com` only; emulator requests go to the validated emulator host/port only. The uid is percent-encoded as one path segment (unsafe characters are refused),
redirects are **not followed** (a 3xx is treated as unavailable; the Authorization header cannot leak), connect/read timeouts are bounded, the response is capped at 64 KB, errors carry no body, tokens/profile
fields are never logged, and nothing is cached as authorization proof. Covered by `RestReaderSecurityTest` (fake HTTP server). Firestore rules were not touched.

## Idempotency and lost acknowledgement

The document id is the event uuid; the server stores the immutable content hash. Debug-only seam `debugDropNextAcks` makes the REAL call succeed (server commits) but drops the answer client-side:
the event stays RETRY_WAIT, the retry (same uuid, same content) returns `alreadyAccepted` with the original `receivedAt`, the local event becomes SYNCED, and exactly one document exists.
Verified on the emulator (test 03) and in unit tests. Duplicate requests (re-sent identical payload by a direct call) return `alreadyAccepted`.

## Offline, outage and WorkManager

Immediate trigger chain (`attendance-sync`, deduplicated, APPEND_OR_REPLACE) and delayed retry chain (`attendance-sync-retry`, REPLACE) are unchanged: a new event never waits behind a long retry, and a
queue larger than one batch continues through `MORE_WORK` (bounded to 20 batches × 50 per run) rather than a chain of workers. No foreground service. The status poll in the Flutter coordinator (10 s while a session
exists) only reads counts; delivery does not depend on it.

## Flagged and rejected events (MVP decisions)

A server-accepted FLAGGED event is SYNCED locally (**SYNCED means delivered, not confirmed physical attendance**); its `validationStatus`/`validationFlags` stay on the cloud record and are never rewritten.
REJECTED events stay in SQLite, are not retried or deleted, and show as "rejected by the server and kept for review". There is no manual requeue. Future: a controlled review/resolution workflow (admin review of
FLAGGED/UNVERIFIED_OFFICE_VERSION attendance and approve/requeue of REJECTED). **Task 7.4 daily aggregation must distinguish ACCEPTED from FLAGGED events.**

## Status presentation

The card shows (for the current employee/environment only): pending, being synchronized, will be retried after `<office time>`, waiting for sign-in, rejected and kept for review, offline/authorization states, "Server upload
is not enabled in this build", and `Last successful synchronization: <office time>` only after a real acknowledgement. Times use `OfficeTime.formatDateTime` (office timezone; unsupported zones are labeled UTC).

## Production requirements (NOT done; nothing was deployed)

Firebase App Check (Play Integrity provider, production `ENFORCE_APP_CHECK=true`, app registered, **no production debug tokens**), Google Play Integrity API enabled, Firebase billing (Blaze) for Functions,
deployment of the functions and `firestore.rules`, the one-time `migrateOfficeHistory` with explicit sign-off, a deliberate build with `productionUploads=true`, and an explicit production activation approval.

## Evidence

See the implementation report and `tools/native_delivery_cold_start.sh`: a scheduled retry (not a diagnostic) delivered an event in a process without a Flutter engine; the cloud document matches the original uuid and
detection timestamp; the restored app reports the same event SYNCED. **Not demonstrated:** reboot, force-stop recovery, natural token expiry, physical geofence crossing.

## Deferred physical tests

Real crossing, reboot with queued events, force-stop then automatic recovery, OEM background limits, airplane-mode recovery, long offline periods, token expiry on a physical device.

## Requirements for Task 7.4 (daily attendance)

Aggregate from `attendance_events` server-side; treat `ACCEPTED` and `FLAGGED` differently; handle INITIAL_PRESENCE (not a verified crossing), missing CHECK_OUT, late delivery (`LATE_DELIVERY`), `STALE_OFFICE_VERSION`/`UNVERIFIED_OFFICE_VERSION`,
and the employee activation history gap noted in 7.3.1.

## Synchronization pipeline verification (production activation readiness, 2026-12-03)

**Build gate (verified).** `./gradlew --offline :app:generateReleaseBuildConfig -PproductionUploads=true` yields `PRODUCTION_UPLOADS_ENABLED = true`; without the property it yields `false` (default regenerated afterwards). Only the exact value `true` enables it.

**Exact APK command.** In this Flutter SDK `--android-project-arg` (abbr `-P`) is passed to Gradle as `-P<key=value>` (flutter_tools `build_info.dart`). Either form works:

    flutter build apk --release --dart-define=APP_ENV=production --android-project-arg=productionUploads=true
    ORG_GRADLE_PROJECT_productionUploads=true flutter build apk --release --dart-define=APP_ENV=production

`APP_ENV=production` selects `AppEnvironment.production()` (project `geo-attendance-cfff0`, default Firebase app, region `asia-south1`); it is mandatory (no default) and rejects any emulator value. It does NOT by itself enable uploads; the Gradle gate does. google-services.json targets `geo-attendance-cfff0`; native config validation requires environment `production`, app `[DEFAULT]`, no `demo-` project, no emulator fields, and functions region `asia-south1`.

**Automatic scheduling triggers (no gap found, no code change).** WorkManager (NetworkType.CONNECTED, unique chains `attendance-sync` and `attendance-sync-retry`) is enqueued by: a new EMPLOYEE event (GeofenceManager), `setSyncIdentity` (every time the coordinator sees an eligible signed-in employee, i.e. each app start with a valid session), `requestSync` on app resume, `BootReceiver` on BOOT_COMPLETED and MY_PACKAGE_REPLACED, and the worker's own follow-up (MORE_WORK / RETRY_LATER). So after an APK upgrade with the gate on, old PENDING rows are drained at package replacement (if network is available) and again on first app open. While the gate is off the transport is unavailable: rows stay PENDING and nothing is scheduled (no battery burn).
Ownership: the queue is scoped by employeeUid/projectId/environment; events of another user are never claimed. With no valid or non-matching session, waiting rows are parked as BLOCKED_AUTH and are returned to PENDING by the next run in which the matching user has an authorized session (triggered by sign-in via setSyncIdentity). Offline/refresh trouble is a retry, never a block. Retry backoff 30 s to 6 h, +/-20 % jitter; rate limit minimum 5 min. Duplicates: event UUID is the server document id; a lost acknowledgement leads to a retry that the server answers as already accepted. There is no delete path for events in the queue.
Office versions: each event carries its `officeConfigVersion`; the server resolves it against `office_history` (`main_vN`); an unknown pre-history version is accepted and flagged UNVERIFIED_OFFICE_VERSION, a missing history is retryable (OFFICE_HISTORY_UNAVAILABLE).

**Pre-activation checklist.** (1) Owner confirms test employee EM01 is synthetic. (2) Cloud admin/employee login in the app is confirmed. (3) Cloud Scheduler job for `reconcileAggregation` confirmed (needs `gcloud auth login`; the listing was not possible on 2026-12-03). (4) Pending local rows reviewed: rows older than the employee account creation would be flagged or rejected by the server. (5) Build with the exact command above on an owner-approved device. (6) After first sync verify `attendance_events`, `daily_attendance`, `aggregation_runs` read-only.

**Read-only cloud snapshot (2026-12-03).** Functions deployed in asia-south1 (nodejs22, v2): ingestAttendanceEvents, aggregateOnAttendanceEvent, aggregateOnEligibilityTransition, reconcileAggregation (scheduled), plus createEmployee, saveOffice, setEmployeeActive, updateEmployee. Firestore: attendance_events 0, daily_attendance 0, aggregation_runs 0, office/main v1 with office_history `main_v1`, employee_eligibility 3 (one transition for EM01), users 4.
