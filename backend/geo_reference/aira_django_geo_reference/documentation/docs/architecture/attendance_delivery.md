# Attendance delivery queue and background synchronization foundation (Task 7.2)

Task 7.2 makes recorded attendance events **durable and deliverable**: a persistent queue in the existing native SQLite
database, a native WorkManager-based sync component with a replaceable transport, strict employee/environment isolation,
retry/backoff and interruption recovery. It does **not** upload anything: the trusted ingestion endpoint is Task 7.3, so in
the real app every event stays `PENDING` and the UI says so. No Firestore attendance document is ever written by the client.

## Architecture

```
Flutter (UI only)                         Native Kotlin (authoritative)
  AttendanceMonitoringCoordinator  --setSyncIdentity/clearSyncIdentity/requestSync/getSyncStatus-->  MainActivity (MethodChannel)
                                                                  |
  GeofenceProcessor  --(after commit)--> SyncScheduler.enqueue()  |  one SQLite DB (no second store)
                                              |                   v
                                   WorkManager unique work  -->  AttendanceSyncWorker
                                                                  |
                                       SyncEngine (pure Kotlin)  --+--> DeliveryQueue (SQL, atomic claims)
                                          | identity/epoch        |--> SyncIdentityStore (kv: uid/project/env + epoch)
                                          |                       |--> AttendanceTransport   (interface; UnavailableTransport in the app)
                                          |                       '--> SyncSessionProvider   (interface; UnavailableSessionProvider)
```

Responsibilities are separate: **queue** (`DeliveryQueue`, SQL only), **scheduling** (`SyncScheduler`, `SyncSchedulingPolicy`),
**authentication** (`SyncSessionProvider`), **transport** (`AttendanceTransport`) and orchestration (`SyncEngine`). Sync does not
depend on a Flutter screen, widget, Dart isolate, GPS polling, a foreground service or repeated app starts.

### Dependency and compatibility

`androidx.work:work-runtime:2.10.5` (the Java artifact: no coroutines/ktx, no Flutter background package). Checked against the
project: AGP 9.0.1, Gradle 9.1, Kotlin 2.3.20, compileSdk 36, minSdk 24 (WorkManager 2.10 needs minSdk 23). The newer 2.11.x line
exists; the stable 2.10.5 was chosen as the conservative version and works with this toolchain (debug and release builds pass).
WorkManager was not on the classpath before. It initialises through androidx.startup automatically.

## Queue schema (v3) and migration

`PRAGMA user_version` 2 → 3, non-destructive (`ALTER TABLE … ADD COLUMN`, new indexes/triggers). The existing columns are reused:
`delivery_state`, `delivery_attempts` (attempt count), `delivered_at` (**acknowledgement time**). New delivery-only columns:

| Column | Meaning |
|---|---|
| `delivery_claim_id` | lease owner (a UUID per claim) |
| `delivery_claim_expires_at` | lease expiry (ms) |
| `delivery_next_attempt_at` | earliest retry time for `RETRY_WAIT` |
| `delivery_last_attempt_at` | when the last attempt started |
| `delivery_failure_code` | sanitized code (never a message with data) |

Indexes: `events_queue` (partial, `monitoring_mode='EMPLOYEE'`: employee, project, environment, state, next attempt, time) and
`events_claims` (partial on `IN_FLIGHT`). Delivery metadata lives in separate columns from the immutable ownership/detection
columns, which are still protected by the v2 trigger. Current `PENDING` events stay `PENDING`; lab/legacy rows stay `NOT_SYNCABLE`.
Fresh and upgraded databases are identical (tested: columns, indexes, triggers) and a crash mid-migration is all-or-nothing.

Guards (triggers, tested on real SQLite): valid state names only; lab/legacy events can never change delivery state; `SYNCED` and
`REJECTED` are terminal; an employee event can never become `NOT_SYNCABLE`; undelivered employee events (including `REJECTED`)
cannot be deleted (only `SYNCED` ones may be pruned later).

## Delivery states

```
PENDING --claim--> IN_FLIGHT --accepted/already accepted--> SYNCED (terminal)
   ^                  |  \-- retryable / failed request --> RETRY_WAIT --(time passes, claim)--> IN_FLIGHT
   |                  |  \-- permanent rejection ----------> REJECTED (terminal, kept for review)
   |                  |  \-- auth required / denied --------> BLOCKED_AUTH --(session available)--> PENDING
   '--release (never sent: logout / no endpoint)-----'  \-- lease expired (worker died) --> RETRY_WAIT (CLAIM_EXPIRED)
```

`PENDING`: waiting. `IN_FLIGHT`: claimed under a lease. `RETRY_WAIT`: recoverable failure. `BLOCKED_AUTH`: no matching authorized
session or the server denied authorization (events are kept, **never deleted** because an account is deactivated).
`REJECTED`: permanent server rejection. `SYNCED`: trusted acknowledgement. `NOT_SYNCABLE`: lab/legacy.

## Claims, leases and concurrency

A claim is one transaction: recover expired leases → select eligible events for the exact identity (oldest first, bounded
`LIMIT`) → conditional `UPDATE … WHERE delivery_state IN ('PENDING','RETRY_WAIT')` setting the claim id, expiry, `attempts+1`
and last-attempt time. Two workers can never claim the same event (tested with concurrent threads). A result is applied by a
conditional `UPDATE … WHERE id=? AND delivery_claim_id=? AND delivery_state='IN_FLIGHT'`, so a **stale worker cannot acknowledge an
event a newer claim owns**, and a duplicate acknowledgement is a no-op. An abandoned `IN_FLIGHT` claim (process killed) becomes
`RETRY_WAIT/CLAIM_EXPIRED`, eligible immediately, with the attempt still counted.

## Retry and backoff

Exponential backoff from 30 s (`30s × 2^(attempt-1)`), capped at 6 h, ±20 % jitter, never below 15 s. A retryable failure moves the
event to `RETRY_WAIT` with `next_attempt_at`; the worker schedules itself for the earliest retry (≥15 s). There is no
immediate-retry loop: an unavailable endpoint, missing session or empty queue schedules **nothing** (login, resume, a new
event, and WorkManager's network constraint are the triggers). Work is bounded to 50 events per batch and 20 batches per run; a
run that stops at the bound reports `MORE_WORK` and a follow-up run is enqueued. Retryable failures never auto-reject; only the
server can reject.

## Scheduling

`SyncScheduler.enqueue` uses unique work `attendance-sync` with `ExistingWorkPolicy.APPEND_OR_REPLACE`, a `NetworkType.CONNECTED`
constraint and an initial delay. `APPEND_OR_REPLACE` means a trigger arriving while a run finishes queues another run **after**
it, so a late event is never lost, while many triggers collapse into at most one waiting run. Triggers: event recorded
(employee events only, after commit), employee login (sync identity set), app resume, boot/process recovery
(`BootReceiver`), recoverable failure (delayed), and `MORE_WORK`. No exact alarms, no foreground service, no battery-optimization
exemption, no extra permissions (architecture-tested). WorkManager gives **no guarantee of immediate execution**; Doze,
battery saver, OEM background limits and a user **force-stop** (which cancels WorkManager jobs until the app is opened again)
can delay or prevent runs. Events are safe regardless: they are durable rows.

## Employee and environment isolation

The device delivers for one **sync identity** — Firebase UID + project + environment — set by the Flutter coordinator on a
settled, authorized employee session and cleared on logout/loss of authorization (stored in the kv table: no credential). It is
epoch-versioned: every change bumps `sync_epoch`. The engine only ever queries `monitoring_mode='EMPLOYEE' AND employee_uid=?
AND project_id=? AND environment=?`; lab, legacy, administrator and other-employee/other-environment events are invisible to it
(and un-updatable by triggers). It additionally requires the resolved session to match the identity exactly.

* **Logout:** `clearSyncIdentity` first (epoch++), then the monitoring stop. A worker re-checks identity/epoch before every claim
  and before every send; a claim not yet sent is released (`PENDING`, attempt not counted). A request already in flight is not
  aborted: its per-event outcomes are applied by claim id to the events' own employee. No new attempt runs under the old session.
* **Account switching:** the new identity syncs only its own events; the previous employee's unsynced events stay queued and
  resume when they sign in again. Nothing is reassigned.
* **Status:** `getSyncStatus(employeeUid)` returns counts only for the current identity and `applicable=false` for anyone else;
  `getEmployeeEvents` now requires the UID and filters on it (a Task 7.1 gap that exposed every employee's events on a shared
  device is fixed).

## Native Firebase authentication feasibility (audit result)

* The app module's compile classpath has **no** `firebase-auth`/`firebase-common` (they come only through the FlutterFire plugin
  modules at runtime, Auth 25.0.0 via BoM 35.2.0). Native code would need explicit BoM-aligned dependencies (same artifacts the
  app already ships).
* In a WorkManager process with **no Flutter engine**, the only `FirebaseApp` is the default one auto-initialised from
  `google-services.json` — the **production** project. In emulator mode Dart uses a **named** app (`emulator`) that exists only
  while the engine runs. The default app must never be assumed to represent the session; using it for emulator data would be a
  production fallback.
* A native named app could be created with the same options and the emulator host/ports (build-time Dart defines that native code
  does not have today) and would, by Firebase Auth's per-app-name local persistence, plausibly restore the session and refresh
  tokens through the SDK. That is **unverified**, needs those settings passed natively, and the production path additionally
  needs a real session — which cannot be tested here (no production access, and no endpoint exists).
* **Decision:** no native authentication is implemented. `UnavailableSessionProvider` (and `UnavailableTransport`) are the only
  wiring in the app; without an endpoint events stay `PENDING`, and once an endpoint exists but no verified session does they
  become `BLOCKED_AUTH`. No password/token is stored in SQLite, SharedPreferences or WorkManager input (architecture-tested).
  Task 7.3 must either implement the SDK-based provider (preferred, running in the worker) or make the app deliver while Flutter runs.

## Transport contract (for Task 7.3)

`AttendanceTransport.send(identity, session, events) → TransportResponse`: `Unavailable` (nothing sent), `Failed(code)` (whole
request failed: timeout/offline/5xx), or `Outcomes(byEventId)` with one outcome per event: `Accepted`, `AlreadyAccepted(eventId)`,
`Retryable(code)`, `AuthRequired`, `AuthorizationDenied`, `Rejected(code)`. Each `DeliveryEvent` carries the event UUID (the
idempotency key), employee UID, office ID + configuration version, project, environment, registration generation, type, original
detection time, source, classification and optional latitude/longitude/accuracy. Rules enforced by the engine:

* Only `Accepted`/`AlreadyAccepted` (identity-matching) mark an event `SYNCED`. Timeouts, exceptions, missing outcomes and
  `Unavailable` never do (a missing outcome is `RETRY_WAIT/MISSING_OUTCOME`).
* `AlreadyAccepted` whose id differs from the event's UUID is `REJECTED/IDENTITY_MISMATCH` (server identity conflict, needs review).
* Partial batches are resolved per event.
* Retries resend the **original UUID and immutable payload**; no replacement UUID is ever generated.

## Idempotency

The queue is built so a repeat is always safe: request sent but response lost, server accepted but the app died before saving the
acknowledgement, a worker dying after claiming, repeated retries, partial batches, duplicate scheduling and session changes are all
covered by claim leases + per-event outcomes. **End-to-end idempotency still requires the server (Task 7.3)** to treat the event
UUID as the idempotency key, answer `AlreadyAccepted` for a repeat with identical content and reject a same-UUID different-content
event.

## Security and limitations

No Firestore writes (rules still deny client writes to `attendance_events`/`daily_attendance`), no credentials, no precise
coordinates in logs, no WorkManager input data, no cross-environment/cross-account delivery, no automatic deletion of rejected or
undelivered events; Android backup stays disabled (Task 7.1). A rooted device or a user with file access can edit the local
database (including delivery columns and timestamps); the server must validate every event and never trust the queue.

## Task 7.1 risk review (findings)

* **Cold start with unresolved auth:** until `AuthBloc` settles, the coordinator changes nothing; an obsolete registration of the
  *same* (possibly remotely deactivated) employee keeps detecting — correctly owned — until the device reconnects. Stale
  registrations of a *different* UID are stopped as soon as a session settles. Documented policy; not changed.
* **Logout enforced natively before async unregister:** yes — native `stop` persists `monitoringEnabled=false` and ends the
  registration in one transaction before `removeGeofences` completes; 7.2 additionally clears the sync identity first.
* **Permission revocation:** detected on resume/launch (Android kills the process on revocation, geofences stop firing);
  not instantaneous.
* **Offline authorization/reconnect:** consistent with 7.1 (authorized registration keeps running; applied on reconnect).
* **Migration with queued events:** safe (tested v2→v3 with queued events).
* **Account switching exposure:** `getEmployeeEvents` returned all employees' events — fixed (UID required and filtered).
* Unrelated: the `stopped` monitoring status is defined but never emitted; the lab "location services" recovery only offers a re-check.

## Deferred physical tests (Task 10)

Real offline→online recovery on a physical device, reboot with queued events, force-stop behaviour, OEM battery restrictions, and
background worker execution with the app removed from recents.

## Required for Task 7.3

A trusted callable/HTTP ingestion function: authenticate the caller, require an active employee, accept batches of the
`DeliveryEvent` payload, validate UID == caller, office version and timestamps against server history, enforce idempotency on the
event UUID, return per-event outcomes in the contract above, write `attendance_events` server-side only, and define rate/size
limits; plus a native (or Flutter-run) authenticated session provider that satisfies `SyncSessionProvider`.

## Task 7.3.1 update
Scheduling now uses two unique-work chains (`attendance-sync` immediate + deduplicated, `attendance-sync-retry` delayed with REPLACE) so a long
backoff cannot block a fresh trigger; `getEmployeeEvents` is bound to the current sync identity. The server endpoint this queue will talk to
exists (`ingestAttendanceEvents`) but the native transport is still `UnavailableTransport`. See `attendance_ingestion.md`.

## Task 7.3.2 update
`SyncComponents` now wires the real `NativeSessionProvider` (native Firebase Auth, server-confirmed employee profile). The engine probes the session even without a transport
(informational, throttled, never touches events); definite failures block, transient ones retry. Uploads remain disabled (`UnavailableTransport`). See `native_authentication.md`.

## Task 7.3.3 update
The real transport (`CallableAttendanceTransport`, Firebase Functions SDK) replaces `UnavailableTransport`; production uploads stay disabled behind `TransportActivation.PRODUCTION_UPLOADS_ENABLED=false`.
See `attendance_transport.md`.

## Attendance reliability update: delivery latency

Measured upload lag (server receivedAt minus detectedAt) for online events: 0.7-8.2 s, typically ~1 s; aggregation ~12 s later. Outliers: one 271.8 s event (accuracy 100 m, indoor) and earlier events pending behind the upload gate before it was enabled. Candidate causes of the 271.8 s outlier, from code (not proven, no device log for it): (a) exponential retry after failed attempts, 30/60/120/240 s with jitter, whose cumulative wait lands in that range; (b) the immediate run being deferred by Doze/standby job batching (ordinary WorkManager work with a CONNECTED constraint is not exempt); (c) a non-definite session failure (token refresh/offline) retried after ~30 s; (d) `RESOURCE_EXHAUSTED` forces at least 5 min. (d) is excluded here (it would be >= 300 s).

Change: the IMMEDIATE sync run (delay 0) is now an expedited WorkManager request on API 31+ (`SyncSchedulingPolicy.useExpedited`), with `RUN_AS_NON_EXPEDITED_WORK_REQUEST` when the quota is exhausted, so it is not deferred by Doze job batching. Delayed backoff retries stay ordinary work (WorkManager forbids delayed expedited work) and API < 31 is unchanged (expedited there needs a foreground-service notification). Retry delays were NOT changed (backoff protects the server). Unchanged by design: `probeSession` throttle (5 min) only applies while the transport is unavailable and never blocks a real delivery. To prove (b) on a device, compare `detectedToAckedMs` in the latency log with the device idle/screen off.
