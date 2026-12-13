# Native integration

**Unchanged from Task 2**: Kotlin `GeofencingClient`, `GeofenceReceiver`/`BootReceiver`, SQLite
(`geofence_lab.db`), MethodChannel `geo_attendance/geofence` with methods `getStatus`, `getEvents`,
`startMonitoring`, `stopMonitoring`, `restoreMonitoring`, `getCurrentLocation`, `clearEvents`,
`debugInject`. Flutter side: `NativeGeofenceRepository` (data) implements the domain
`GeofenceRepository`; `native_geofence_mapper.dart` is the only place that knows the map keys.

## How attendance ingestion will consume native events (without coupling)
`attendance` depends on the geofencing **domain** contract (`GeofenceRepository.getEvents`, or a
future "unsynced events" contract) and converts with `AttendanceEvent.fromGeofenceEvent`.
Geofencing imports nothing from `attendance`/Firebase.

## Auth and the Geofence Lab
Authentication does not touch native monitoring. The Lab (debug only) is isolated: its SQLite history is not
associated with any user, nothing is uploaded, and signing in/out does not start or stop it. See
`authentication.md` for the Task 7 requirements (owner UID and `configVersion` captured natively at
detection time, environment/session tagging, logout and account-switch safety).

## Native generation vs Firestore `configVersion` (Task 5 design, implemented in Task 7)
| | native **registration generation** | Firestore **`configVersion`** |
|---|---|---|
| Owner | the device (SQLite `generation`, request ID `test-office-g<N>`) | the server (`office/main`, +1 per admin save) |
| Changes when | this device (re)registers a different geofence | any admin saves a change |
| Purpose | drop callbacks of a replaced registration; keep local state consistent | identify the office rules an event was captured under |
| Scope | one device | all devices |

They are independent: one configVersion may span several generations (restart, re-register), and a new
generation need not mean a new version.

Today `GeofenceTarget` (lat/lng/radius) is all native knows. In Task 7 native receives a **registration
record** per generation — `officeId`, `configVersion`, coordinates, radius, `isActive`, `employeeUid`,
`environment`, `sessionId` — stored with that generation. Events are stamped **from the record of the
generation that produced them**, at detection time:
- A callback carries its generation in the request ID; one that is not the current generation is
  ignored (existing behavior) and can never be attributed to a newer configuration.
- `configVersion` is never inferred from the latest Firestore document, so an event detected under version 3
  stays version 3 even if the admin has since saved version 4.
- **Reconfiguration** (version, coordinates, radius or timezone changed): the app notices the new
  office document, native registers a new generation with the new record and re-establishes presence;
  earlier events keep their original version.
- **Deactivation** (`isActive=false`): native removes the geofence and disables monitoring, closing the
  generation; no events are recorded afterwards. Events from before keep their version.
- **Offline gap:** until the device learns of a change it keeps monitoring under its last known version;
  the backend must validate such events against office version history (see `technical_backlog.md`).

## Mandatory future requirements (not implemented)
- The native layer must record, **at detection time**: the authenticated employee UID and the office
  `configVersion` in force. They must never be inferred from the current session or office at sync time.
- Locally persisted events carry session/environment ownership; test (`INJECTED_TEST`) events are
  kept separate and never synced.
- Durable native sync queue (extend SQLite with a synced flag/owner — a future schema change);
  WorkManager is the likely scheduler (feasibility to confirm); Firebase Auth in background needs a
  token strategy designed in the sync task.
- Idempotent server ingestion keyed by native UUID; delayed and out-of-order events ordered by
  `detectedAt`; logout/account-switch must not upload another account's events; server-side
  authorization per `firebase_backend.md`; daily attendance computed on the backend.

## Task 7.1 update: employee ownership

The native layer now records WHO and WHICH office version each event belongs to, stamped at detection time from the
`registrations` row of the generation that produced it (schema v2, see `attendance_monitoring.md`). `configVersion`
(Firestore office version) and the registration `generation` remain separate. The channel adds
`startEmployeeMonitoring`, `stopEmployeeMonitoring` and `getEmployeeEvents`; the lab methods are unchanged but isolated
(`LAB` mode, no owner, never syncable). Backup of the attendance database is disabled in the manifest.

## Task 7.2 update: delivery queue
Schema v3 adds delivery-queue metadata (claim/lease, retry schedule, failure code) beside the immutable event data. New channel
methods: `setSyncIdentity`, `clearSyncIdentity`, `requestSync`, `getSyncStatus(employeeUid)`; `getEmployeeEvents` now requires
`employeeUid`. Background work is `androidx.work:work-runtime:2.10.5`. See `attendance_delivery.md`.
