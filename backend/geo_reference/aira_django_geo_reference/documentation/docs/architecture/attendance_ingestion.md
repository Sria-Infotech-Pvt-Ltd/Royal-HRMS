# Trusted attendance ingestion and office configuration history (Task 7.3.1)

The server is the **authority** for attendance. This task adds (1) an immutable office configuration history, (2) server-only
office writes, and (3) the callable `ingestAttendanceEvents` that validates delayed device events against the office version
that was in force when they were detected and stores them idempotently. **The native transport is NOT enabled**: the app still
uploads nothing (Task 7.3.3), and native background authentication is Task 7.3.2. Daily aggregation is Task 7.4.

## Isolation incident and the device guard

During Task 7.2 two commands (`settings put secure location_mode` and `emu geo fix`) were sent to an emulator that had become a
*different* AVD (`Pixel_8`, running AIRA HRMS) because its serial had been reused after my AVD exited. Nothing was restored (no
permission to touch that AVD's settings). Prevention, implemented in `tools/avd_guard.sh` and tested in `tools/test_avd_guard.sh`
(26 checks against a fake `adb`, no device needed):

* the target is found by **AVD name** (`tools/avd_guard.conf`: `geo_attendance_task71`), never by a remembered serial;
* the name is **re-read immediately before every command**; if it changed, or cannot be confirmed (empty answer), the guard aborts;
* exactly one running emulator may carry that name; zero or several abort; deny-listed AVDs (`Pixel_8`, …) are never considered;
* the foreground app must be the launcher or `com.sriainfotech.geoattendance` (the application id since Task 10A.2); a denied package (AIRA HRMS) aborts;
* every command is issued with an explicit `-s`; caller-supplied `-s/-e/-d/-a` are refused, so nothing can address "all devices";
* `tools/run_integration_on_dedicated_avd.sh` runs integration tests only through the guard (isolated Firebase ports 19099/18080/15001).

A residual window exists inside `flutter test` itself (it installs to the serial the guard resolved a moment earlier); the guard
verifies immediately before launching it. Backend-only tests need no device and were preferred for this task.

## Office configuration history

`office_history/main_v{N}` (deterministic id; server-written, **admin-readable only**, never client-writable):
`officeId`, `configVersion`, `name`, `latitude`, `longitude`, `radiusMeters`, `timezone`, `isActive`, `effectiveFrom`
(server time), `validTo` (null while current), `replacedByVersion`, `createdBy` (admin UID), `provenance`
(`recorded` | `backfilled_current` | `migrated_current`). `office_history_meta/main` records `firstKnownVersion`.

**Office writes moved server-side.** `office/main` is no longer writable by any client (rules deny create/update/delete);
the callable `saveOffice` (administrators only) commits, in **one Admin-SDK transaction**: the office document (version+1,
`createdAt` preserved, server `updatedAt`/`updatedBy`), the new immutable history entry, and the previous entry's `validTo`
and `replacedByVersion` (the only mutation history ever receives, set once). Reasons: only a server transaction can make
"office changed" and "history recorded" atomic and impossible to bypass. Behaviour kept: optimistic concurrency (expected
version, conflict on mismatch), unchanged saves create no version, deactivation/reactivation are ordinary versions, create vs
existing office conflicts, and the Flutter repository keeps its `network/unconfirmed_save` semantics (a lost response after a
server commit is never reported as "not saved"). Employees still read `office/main` directly (unchanged).

Concurrent administrators are serialized by Firestore; exactly one of N simultaneous updates with the same expected version
wins (tested). A failure before commit leaves neither the office nor history changed (tested with an injected failure).

### Existing office migration

`migrateOfficeHistory` / `functions/src/scripts/migrate_office_history.ts` records **only the current version** (effective since
the office document's real last `updatedAt`) with `provenance: migrated_current`, and `firstKnownVersion = current`. Earlier
versions cannot be reconstructed and are **not invented**. It is idempotent, never overwrites history, prints no coordinates, and
`assertSafeEnvironment` refuses any non-`demo-*` project, a missing/non-local `FIRESTORE_EMULATOR_HOST` and service-account
credentials; running against production would need an explicit override variable that this repository never sets. It was not
run against production. An update of an office that predates history self-heals (backfills the current version, closes it).
Events that refer to a pre-history version are accepted as **`UNVERIFIED_OFFICE_VERSION`** (flagged for review, location not
checked) rather than lost; if history was never initialized at all the outcome is *retryable* until it is.

## The ingestion endpoint

`ingestAttendanceEvents` (callable, region `asia-south1` — unchanged, `timeoutSeconds: 60`, `maxInstances: 10`). The Firebase
Auth UID **is** the employee identity; a different `employeeUid` in the payload is a per-event rejection.

### Request (`schemaVersion: 1`)
`{ schemaVersion: 1, events: [ … ] }` with 1–50 events, ≤128 KB. Each event is exactly the native `DeliveryEvent`:
`id` (UUID v4 — the idempotency key), `employeeUid`, `projectId`, `environment`, `officeId` (`main`), `officeConfigVersion`
(int ≥1), `registrationGeneration`, `type` (`CHECK_IN|CHECK_OUT`), `detectedAtMs` (int, epoch ms), `source`
(`GEOFENCE_TRANSITION|INITIAL_LOCATION_CHECK|BOOT_RECONCILIATION`), `classification`
(`BOUNDARY_TRANSITION|INITIAL_PRESENCE|RECONCILIATION`), optional `latitude`+`longitude` (a pair or neither), optional
`accuracyMeters`, optional `monitoringMode` (only `EMPLOYEE`), optional `attempt` (ignored). Unknown fields, `INJECTED_TEST`,
LAB/LEGACY, NaN/∞, out-of-range values and impossible (source, classification, type) combinations are rejected. Initial presence
is only ever `CHECK_IN` with `INITIAL_LOCATION_CHECK`, and is never a boundary crossing. No artificial checkouts exist.

### Response (`schemaVersion: 1`)
`{ schemaVersion: 1, results: [ { index, eventId|null, outcome, code, flags?, ackedAtMs? } ] }` — **exactly one result per
submitted event**, in order. `outcome` ∈ `accepted | alreadyAccepted | retryable | authRequired | authorizationDenied | rejected`,
`code` is a sanitized machine code (no stack traces, paths or other employees' data). `ackedAtMs` is the stored `receivedAt`.

Request-level failures are callable errors (never partial): `unauthenticated` (→ native `AuthRequired`), `permission-denied`
with reason `not_employee | inactive | no_profile` (→ native `AuthorizationDenied`, **events stay blocked/retained, not
rejected**, because an inactive account may be reactivated and historical events must not be lost), `invalid-argument`
(`invalid_request`, `unsupported_schema_version`, `unexpected_field`), `out-of-range` (`batch_too_large`, `request_too_large`),
`resource-exhausted` (`rate_limited`, retryable).

| Result code | Outcome | Meaning |
|---|---|---|
| `ACCEPTED` / `ACCEPTED_FLAGGED` | accepted | stored; flagged events asked for review |
| `ALREADY_ACCEPTED` | alreadyAccepted | identical retry; original `receivedAt` returned |
| `DUPLICATE_IN_REQUEST` | alreadyAccepted | same id twice in one request with identical content (mirrors the first) |
| `BACKEND_UNAVAILABLE`, `OFFICE_HISTORY_UNAVAILABLE` | retryable | not stored; retry |
| `EMPLOYEE_MISMATCH`, `ENVIRONMENT_MISMATCH`, `UNKNOWN_OFFICE_VERSION`, `OFFICE_INACTIVE_AT_DETECTION`, `BEFORE_OFFICE_VERSION_EFFECTIVE`, `FUTURE_TIMESTAMP`, `INVALID_TIMESTAMP`, `TOO_OLD`, `BEFORE_EMPLOYEE_CREATED`, `DEBUG_EVENT`, `UNSUPPORTED_MONITORING_MODE`, `INVALID_*`, `UNEXPECTED_FIELD`, `INCOMPLETE_COORDINATES`, `EVENT_CONTENT_CONFLICT`, `EVENT_ID_CONFLICT` | rejected | permanent; the client keeps the event as `REJECTED` for review |

## Environment isolation

The backend derives its project from trusted runtime configuration (`GCLOUD_PROJECT`/`GOOGLE_CLOUD_PROJECT`; `demo-*` ⇒
emulator, otherwise production). The event's `projectId` and `environment` are **assertions**, compared to that; a mismatch is
`ENVIRONMENT_MISMATCH`. Emulator events therefore cannot be accepted by a production backend (tested with an injected
production identity) and the demo project cannot reach live Firebase. There is no production fallback.

## Historical office validation

Each event is checked against `office_history/main_v{officeConfigVersion}`, never against the latest office alone:

| Situation | Outcome |
|---|---|
| version recorded and in force | accepted |
| detected after the version was **replaced** (device offline, still on that version) | accepted, flag `STALE_OFFICE_VERSION` |
| detected **before** the version took effect (> skew tolerance) | rejected `BEFORE_OFFICE_VERSION_EFFECTIVE` (a device cannot know a version before it exists) |
| version recorded as **inactive** | rejected `OFFICE_INACTIVE_AT_DETECTION` (native never monitors an inactive office) |
| version newer than anything recorded | rejected `UNKNOWN_OFFICE_VERSION` |
| version older than the first recorded one | accepted, flag `UNVERIFIED_OFFICE_VERSION` |
| history never initialized | retryable `OFFICE_HISTORY_UNAVAILABLE` |

Timestamps and office versions are never rewritten.

## Timestamp policy (device clocks are untrusted)

`CLOCK_SKEW_TOLERANCE` **10 min**: phones drift by seconds to minutes; this tolerates that without trusting arbitrary skew. Future
by ≤60 s: normal; 60 s–10 min: accepted with `CLOCK_AHEAD`; > 10 min: `FUTURE_TIMESTAMP` (permanent: the recorded time is
unreliable, and the event is kept client-side for review). Before 2025-01-01 or non-positive: `INVALID_TIMESTAMP`. Older than
400 days: `TOO_OLD` (beyond any plausible offline period). Delivery later than 24 h is **informational** (`LATE_DELIVERY`, does not
by itself make an event `FLAGGED`): offline devices are normal. `receivedAt` is the server clock and is never used as the
detection time. **Employee eligibility limitation:** no employee activation/deactivation history exists, so the only historical
bound is the profile's `createdAt` (`BEFORE_EMPLOYEE_CREATED` if detected earlier than creation minus tolerance); events during a
period the employee was inactive cannot be recognized, and a currently inactive employee's events are held (not accepted)
until reactivation. A future employee status history would close this gap.

## Location policy (evidence, never proof)

Distance is great-circle (haversine) to the **historical** center. Structural validity (ranges, pairs, finite numbers) is separate
from suspicion, which only **flags** (`LOCATION_INCONSISTENT`) — coordinates never cause a rejection and their absence is
normal (`NOT_AVAILABLE`). Slack = `max(100 m, 25 % of the radius)` for Android's geofence latency and low-power fixes. A boundary
ENTER is inconsistent only when `distance − accuracy > radius + slack`; a one-shot inside check (initial presence /
reconciliation check-in) only when `> radius + 25 m`; an EXIT only when reported deep inside (`distance + accuracy < radius −
slack`). Accuracy above 500 m is `LOW_ACCURACY` (location check `UNRELIABLE`: not judged). Server validation **does not prove physical
presence**: spoofed locations, rooted devices, manipulated clocks and fabricated payloads from a valid session remain possible.

## Idempotency and concurrency

The document id is the event UUID. In one transaction per event: if it exists — same employee and same **content hash** ⇒
`alreadyAccepted` (original `receivedAt`, nothing written); different content ⇒ `EVENT_CONTENT_CONFLICT`; another employee's
document ⇒ `EVENT_ID_CONFLICT` (no data disclosed); otherwise `create` (create-only, so concurrent identical submissions create exactly
one document — tested with 6 parallel calls). Canonical identity = SHA-256 of
`[id, employeeUid, officeId, officeConfigVersion, registrationGeneration, type, detectedAtMs, source, classification,
latitude|null, longitude|null, accuracyMeters|null]`; `attempt`, `projectId` and `environment` are routing data and not content;
absent optionals equal `null`; numbers are compared exactly as sent. Accepted records are never overwritten. A lost response is
healed by the retry (`alreadyAccepted`).

## Partial batches

Events are judged independently and sequentially; a malformed or rejected event never blocks the others. Nothing is
acknowledged before its transaction committed. A transient failure of one event yields `retryable` for only that event.

## Stored document

`attendance_events/{uuid}`: the existing contract (`employeeUid, officeId, officeConfigVersion, eventType, detectedAt, receivedAt,
latitude, longitude, accuracyMeters, source, classification, validationStatus`) plus server metadata: `validationFlags[]`,
`locationCheck`, `registrationGeneration`, `contentHash`, `ingestionSchema`. The Dart mapper reads the original fields unchanged.
`daily_attendance` is not written.

## Security rules (verified on a real emulator)

Clients (employees, administrators, anonymous) cannot create/update/delete `attendance_events`, `office/main`, `office_history`,
`office_history_meta`, `ingest_limits` or `daily_attendance`; employees read only their own attendance; inactive accounts read
nothing; history is readable only by active administrators. No existing rule was weakened; the previous office write rules were
removed (the callable is the only writer). No new index was required.

## Abuse prevention

Batch ≤50 events, request ≤128 KB, per-employee fixed window of 5 min (≤30 requests, ≤1000 events) and ≤5000 events/day
(`ingest_limits/{uid}`, server-only; `resource-exhausted`), 60 s function timeout, ≤10 instances, bounded Firestore work (history
read once per distinct version per request; one small transaction per event). The limiter bounds cost; it does **not** make
fabricated events impossible: **authentication alone does not prevent fabricated attendance**. **App Check** is a production
requirement that cannot attest in the emulator: it is controlled by `ENFORCE_APP_CHECK=true` (default off); enable it with the
Play Integrity provider before production. No paid infrastructure was introduced.

## Queue-security review (native)

* `getEmployeeEvents` accepted any UID — **fixed**: it is bound to the current authorized sync identity (uid + project +
  environment must all match); with no identity, or another account, it returns nothing.
* Accepted outcomes require the matching event id: the engine only reads outcomes for the events it claimed; unknown/foreign
  ids in a response cannot acknowledge anything, `AlreadyAccepted` for another id is `REJECTED/IDENTITY_MISMATCH`, an empty/wrong
  map leaves events un-acknowledged (tests).
* `REJECTED` stays terminal at the database level; a review/requeue workflow is future work.
* **Scheduling defect fixed:** one unique-work chain let a long backoff (up to 6 h) block a freshly recorded event behind it.
  Immediate triggers (`attendance-sync`, deduplicated: at most one waiting run) and delayed retries (`attendance-sync-retry`,
  `REPLACE`) are now separate chains. A waiting run covers any trigger; a merely *running* one does not.
* Retry timestamps in the future are handled by the engine (`RETRY_LATER` + earliest `next_attempt_at`) without blocking new events.

## Production prerequisites

Blaze plan; deploy rules **and** functions together; run `migrateOfficeHistory` once (explicit, reviewed override) and review
`UNVERIFIED_OFFICE_VERSION` events; enable App Check; Play Integrity; budgets/alerts on function and Firestore usage; confirm
`asia-south1` matches the Firestore location; decide a retention/pruning policy.

## Requirements for the next tasks

**7.3.2 (background auth):** an authenticated session usable by the WorkManager worker without Flutter running (SDK-managed
tokens, explicit named app in emulator mode with emulator host/ports, default app in production), a `SyncSessionProvider` that
returns `Authorized` only for the matching uid/project/environment. **7.3.3 (transport):** implement `AttendanceTransport` over
this callable: map request-level `unauthenticated`→`AuthRequired`, `permission-denied`→`AuthorizationDenied`,
`resource-exhausted`/network/5xx→`Failed`/retryable, and each result to an `EventOutcome` by `eventId` (identity-matched);
send ≤50 events; treat `retryable` per event; never mark `SYNCED` without `accepted`/`alreadyAccepted`.

## Remaining physical tests

Real-device background delivery, offline-to-online with queued events, App Check in production, load behaviour of the limiter.

## Task 7.4.1 update
Ingestion now evaluates **historical employee eligibility** at the original detection time and answers already-committed events before any time- or history-dependent rule. New codes:
`EMPLOYEE_INELIGIBLE_AT_DETECTION` (rejected), `ELIGIBILITY_HISTORY_UNAVAILABLE` / `ELIGIBILITY_HISTORY_INCONSISTENT` (retryable); new flags `UNVERIFIED_EMPLOYEE_ELIGIBILITY`, `ELIGIBILITY_TRANSITION_NEARBY`.
The request size limit counts UTF-8 bytes. See `employee_eligibility_history.md`.
