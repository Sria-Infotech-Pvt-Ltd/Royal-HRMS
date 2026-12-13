# Firebase backend foundation (Task 3)

Project: **`geo-attendance-cfff0`** (project number 381966245377). It replaced the earlier, never-deployed project
`geo-attendance-c54bd` in Task 10A.2 (see `architecture/cloud_firebase_configuration.md`). **Rules, indexes and eight functions are deployed to the cloud (Tasks 10A.4–10A.5); no users or data exist yet**; the statement below dates from the earlier tasks
and the new project has an **empty Firestore `(default)` database (Native, Standard, asia-south1)**; since Task 10A.4 it has the application's security rules and 6 composite indexes deployed (index build state to be confirmed in the Console); Authentication is initialised with Email/Password enabled and 0 users (Task 10A.3, complete). Rules, indexes and functions are local files only, verified on the
local emulators; deployment is a separate, explicitly approved step.

## 1. Collections

All timestamps are Firestore `Timestamp`; durations are integer seconds.

### `users/{firebaseAuthUid}`
| Field | Type | Notes |
|---|---|---|
| employeeId | string | Business ID, separate from the UID |
| fullName | string | |
| email | string | |
| role | string | `admin` \| `employee` |
| isActive | bool | |
| createdAt, updatedAt | timestamp | |

No password or credential is ever stored. Profiles are created/changed only by trusted
backend code (see §6). **Employee ID uniqueness (future):** the creating function writes a
server-only marker document (e.g. `employee_id_index/{employeeId}`) in the same transaction
as the profile; `create` fails if it exists. Clients cannot read or write that collection
(default deny).

### `office/main` (single office)
`name`, `latitude`, `longitude`, `radiusMeters` (default 150, allowed 50–5000),
`timezone` (default `Asia/Kolkata`), `configVersion` (int, starts at 1, +1 per update),
`isActive`, `createdAt`, `updatedAt` (= server time), `updatedBy` (= admin UID).

### `attendance_events/{nativeEventUuid}`
`employeeUid`, `officeId`, `officeConfigVersion`, `eventType` (`CHECK_IN`|`CHECK_OUT`),
`detectedAt`, `receivedAt`, `latitude?`, `longitude?`, `accuracyMeters?`, `source`,
`classification`, `validationStatus`.

* The document ID **is** the native event UUID, so ingesting the same event twice writes the
  same document (idempotent; duplicates impossible by construction).
* `detectedAt` is the native detection time (epoch ms → Timestamp, millisecond precision) and is
  never rewritten. `receivedAt` is the server's trusted time.
* Location/accuracy are null when the platform did not provide them.
* `INJECTED_TEST` events are rejected at ingestion and are not representable by the Dart model.
* `classification`: `BOUNDARY_TRANSITION` (confirmed ENTER/EXIT), `INITIAL_PRESENCE` (found by a
  one-shot location check; **not** an arrival time), `RECONCILIATION` (state change noticed
  after reboot).
* `source`: `GEOFENCE_TRANSITION`, `INITIAL_LOCATION_CHECK`, `BOOT_RECONCILIATION`.
* `validationStatus`: `ACCEPTED` | `FLAGGED` (e.g. poor accuracy, large clock skew).

### `daily_attendance/{employeeUid}_{YYYY-MM-DD}`
`employeeUid`, `officeId`, `date` (office-local), `firstCheckIn?`, `lastCheckOut?`,
`presenceSeconds`, `breakSeconds`, `checkInCount`, `checkOutCount`,
`currentStatus` (`INSIDE`|`OUTSIDE`|`UNKNOWN`), `status` (`OPEN`|`INCOMPLETE`|`FINALIZED`),
`updatedAt`. `lastCheckOut` is provisional while `status == OPEN`; a missing check-out is
never fabricated. **Not implemented yet** — a later task computes it on the backend.

### Compatibility with the native event
Native SQLite/Kotlin `GeofenceEventRecord` → Dart `GeofenceEvent` (`features/geofencing`) → `AttendanceEvent.fromGeofenceEvent` (`features/attendance`).
Native fields kept as-is: `id` (UUID), `type`, `detectedAtMs`, `latitude`, `longitude`,
`accuracyMeters`, `source`, `classification`. Added at ingestion (not known on device):
`employeeUid`, `officeId`, `officeConfigVersion`, `receivedAt`, `validationStatus`.
The native `geofenceId` (`test-office-…`) is device-local and maps to `officeId = main`.
**Gap (design settled in Task 5, implemented in Task 7 — see `architecture/native_integration.md` and `technical_backlog.md`):** the device does not yet store which `configVersion` it was monitoring when
an event fired; the backend must resolve it (e.g. by `detectedAt` against version history) or the
native layer must record it.
The Firestore Dart `OfficeConfig` is distinct from the geofence layer's `GeofenceTarget`
(renamed from the old `OfficeConfig`; behaviour unchanged).

## 2. Role permissions (enforced by `firestore.rules`, default deny)
| Operation | Admin | Employee |
|---|---|---|
| Read own profile | ✔ | ✔ |
| Read other profiles | ✔ | ✘ |
| Create profile / change role or active flag | ✘ (backend only) | ✘ |
| Read office config | ✔ | ✔ |
| Write office config | ✔ validated, version +1 | ✘ |
| Read all / own attendance events | ✔ / ✔ | ✘ / ✔ |
| Create/update/delete attendance events | ✘ | ✘ |
| Read all / own daily summaries | ✔ / ✔ | ✘ / ✔ |
| Write daily summaries | ✘ | ✘ |
| Unauthenticated, inactive, no-profile users | ✘ everything | |
| Unknown collections | ✘ | ✘ |

Employees must query with `where('employeeUid', isEqualTo: <own uid>)`; unscoped queries are denied.
The office rule validates exact field set, types, latitude/longitude ranges, radius 50–5000,
`updatedBy == auth.uid`, `updatedAt == request.time`, immutable `createdAt`, and
`configVersion == previous + 1` (or `1` on first create). Rules cannot validate that `timezone`
is a real IANA name.

**Admin SDK bypasses rules.** Every future Cloud Function must itself: verify the ID token,
load `users/{uid}`, require `isActive == true`, require `role == 'admin'` for admin operations,
and verify event ownership (`employeeUid == token uid`). Rules protect clients only.

## 3. Indexes (`firestore.indexes.json`)
| Index | Query it serves |
|---|---|
| `attendance_events`: employeeUid ↑, detectedAt ↓ | `where employeeUid == uid orderBy detectedAt desc` (employee history) |
| `daily_attendance`: employeeUid ↑, date ↓ | `where employeeUid == uid orderBy date desc` (employee days) |
| `daily_attendance`: date ↑, employeeUid ↑ | `where date == D orderBy employeeUid` (admin day overview) |
| `users`: role ↑, isActive ↑, fullName ↑ | `where role == 'employee' and isActive == true orderBy fullName` |

Not added (single-field/equality queries need no composite): `daily_attendance where date == D`
unsorted, `attendance_events` by `detectedAt` range, `users` by `role` alone.

## 4. Emulator and rules tests
* `firebase.json` has `firestore` (rules + indexes) and `emulators` (auth 9099, firestore 8080, UI off).
* Tests use the isolated project id **`demo-geo-attendance`**; no `.firebaserc` exists, the test
  file refuses to run without `FIRESTORE_EMULATOR_HOST` or with a non-`demo-` id, and the
  production Firebase config files were not changed.
* Fixtures (privileged setup): `admin1`, `emp1`, `emp2`, `inactive1` (inactive employee),
  `inactiveAdmin`, plus an office, events and daily summaries.
* Commands:
  ```
  cd firebase_tests
  npm install
  npm run test:emulator     # starts the Firestore emulator, runs 30 tests, shuts down
  ```
  Requires Node, Java and the Firebase CLI. The Auth emulator is configured (verified to start)
  but not needed by these tests; Task 4 will use it.

## 5. Planned ingestion flow (not implemented)
1. Native layer stores every event in SQLite (offline-safe, already done).
2. Sync worker (future) uploads unsynced events in order via an authenticated callable function.
3. Function: verify token → load profile → require active → reject `INJECTED_TEST` →
   check `employeeUid` equals the caller → validate fields → write
   `attendance_events/{uuid}` with `create` semantics (existing ID = already ingested, return success)
   and `receivedAt = serverTimestamp()` → mark `ACCEPTED`/`FLAGGED`.
4. Device marks the event synced only after the function confirms it.
5. Recalculation of `daily_attendance` for the affected office-local date(s) is triggered from the
   same function or a Firestore trigger.

**Offline strategy:** events are durable locally, may arrive hours late and out of order. Ordering
uses `detectedAt`, not `receivedAt`; recalculation of a day is a pure function of that day's events
so a late event simply re-runs it. Days already `FINALIZED` need an explicit admin reopen policy
(to be decided).

**Future trusted operations (not built, not deployed):** create employee account + profile;
deactivate employee (profile flag + revoke refresh tokens); bootstrap the first admin (one-off
Admin-SDK script run by the project owner, never from the client); ingest event; dedupe by
UUID; reject injected events; recalc daily attendance; handle delayed/out-of-order events.

## 6. Known limitations
* Client-reported location, accuracy and timestamps are **not independently trusted evidence** of
  physical presence; a rooted/spoofed device can forge them. Backend plausibility checks
  (accuracy, clock skew, impossible movement) can only flag, not prove.
* Android geofence delivery is best-effort and delayed (seconds to minutes); no dwell/hysteresis
  yet, so boundary jitter can create extra pairs. Geofences are lost on reboot/force-stop and
  re-registered on reboot (when enabled) or app open.
* `INITIAL_PRESENCE` is not an arrival time; real boundary-crossing times are only
  `BOUNDARY_TRANSITION` events.
* Each guarded read costs a profile lookup (`exists` + `get`); acceptable for the MVP.
* Admin role is stored in Firestore, not custom claims; a role change takes effect immediately.

## Task 6 additions
- **Server-only collections** (rules deny every client, admin included): `employee_id_reservations/{NORMALIZED_ID}`
  (one document per employee ID: `employeeId`, `requestId`, `uid`, `state: reserved|active`, timestamps) and
  `employee_provisioning/{requestId}` (durable provisioning state: admin, non-secret fields, a hash of them, the
  chosen Auth UID, `state`, lease and attempt count — **never a password**).
- `users/{uid}` keeps its contract; the only writers are the trusted functions (`createEmployee`, `updateEmployee`,
  `setEmployeeActive`). Admins may *read* profiles (the Employees list queries `role == 'employee'`).
- Functions emulator on port 5001 (`firebase.json`), region `asia-south1`. See `architecture/employee_management.md`.
- Rules tests: 36 (6 new); bootstrap-script guard tests: 5 (`firebase_tests/bootstrap-admin.test.mjs`).

## Task 7.3.1 additions
- `office/main`: **no client writes** (rules); written only by `saveOffice`.
- `office_history/{officeId_vN}` (admin-readable, server-written), `office_history_meta/main`, `ingest_limits/{uid}` (server-only).
- `attendance_events/{uuid}`: written only by `ingestAttendanceEvents`, with extra server metadata (`validationFlags`, `locationCheck`,
  `registrationGeneration`, `contentHash`, `ingestionSchema`). Rules tests: 44 (incl. 5 bootstrap-script guards).
- Functions: `saveOffice`, `ingestAttendanceEvents` (region `asia-south1`). See `architecture/attendance_ingestion.md`.

## Single-device binding (Task 13)
Collections `employee_devices` (+`periods`), `device_change_requests`, `device_audit`, `device_enforcement` are admin-read-only; `device_challenges`, `device_limits`, `device_enrollment_codes` are server-only; no client writes. Employee reads of `attendance_events`, `daily_attendance` and `office/main` additionally require `deviceOk(uid)` (employees without registry/marker are unaffected). Callables, contract, rollout and rollback: `docs/architecture/device_binding.md` (sections 7 and 8). Rules tests: `firebase_tests/rules.test.mjs` cases 50-62.
