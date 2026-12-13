# Employee-bound attendance monitoring (Task 7.1)

Connects the authenticated employee, the server-confirmed office, device permissions and the native Android
geofencing into one lifecycle, and makes every native attendance event belong to the right employee and office
configuration **at the moment of detection**. It does **not** synchronize events, aggregate days or add a full
attendance dashboard (Task 7.2+).

## Components

```
Flutter
  features/monitoring/domain/monitoring_eligibility.dart     MonitoringStatus, MonitoringSession, pure eligibility rules
  features/monitoring/presentation/cubit/
      attendance_monitoring_coordinator.dart                 the lifecycle owner (a Cubit, app-scoped, screen-independent)
      monitoring_state.dart
  features/monitoring/presentation/widgets/monitoring_status_card.dart   minimal dashboard status + recovery action
  app/monitoring_bridge.dart                                  AuthBloc -> coordinator (one-way observation)
  features/geofencing/...                                     MethodChannel repository (+ startEmployeeMonitoring / stopEmployeeMonitoring)
Kotlin (android/app/src/main/kotlin/.../geofence)
  MonitoringConfig.kt        modes, delivery states, native-boundary validation
  MonitoringPolicy.kt        pure start/stop/restore/inject decisions
  GeofenceSchema.kt          versioned schema + v1->v2 migration + DB guards
  SqlDb.kt / GeofenceStore.kt  SQL abstraction + store logic (real SQLite in JVM tests)
  GeofenceProcessor.kt       presence state machine glue; stamps ownership at detection time
  GeofenceManager.kt         registration, generations, restore (uses the policy)
```

AuthBloc remains the **only** owner of authentication. The coordinator never imports auth state or the auth
repository; `MonitoringBridge` maps settled `AuthState`s to a `MonitoringSession` (or "none") and feeds it.

## Eligibility (all required)

1. valid authenticated session; 2. role `employee`; 3. account active; 4. profile server-authorized (guaranteed by
`AuthAuthenticated`) — **not** by login alone; 5. office exists (server-confirmed); 6. office active; 7. precise
location; 8. background location; 9. device location services on; 10. native registration succeeds **and is read back
as confirmed**. Administrators, inactive employees, missing profiles and unsupported roles never start monitoring.
Order of reported blockers: office, then permissions (none → precise → background), then location services.

## Lifecycle

`login → observe office → evaluate → (permissions) → configure native → register → expose CONFIRMED status`.

| Event | Behaviour |
|---|---|
| Login / session restore | `onSession`; any registration left by **another** UID is stopped first; the office is observed. Nothing starts from cached data alone. |
| Duplicate notification (same uid/session/role) | no-op. Identical office re-emission → no native call (`_applied` + native read-back). The native layer is idempotent too. |
| App resume | re-evaluates permissions/location services and retries a failed office observation. |
| Logout, access denied, deactivation, role → admin | the coordinator generation is bumped **synchronously**, the office subscription is cancelled and `stopEmployeeMonitoring` is sent. Late replies of the old session are ignored. |
| Account switching | previous owner stopped; new employee gets a new native generation and their own ownership. |
| Office edited / version bumped | new native generation, new geofence, `officeConfigVersion` updated; callbacks of the previous generation are rejected. |
| Office deleted / deactivated | native monitoring stopped; state `officeNotConfigured` / `officeInactive`. |
| Permission revoked / services off | reported on resume; the registration cannot deliver events until fixed. |
| Native registration failure | typed failure; permission failures map to the matching recovery state; retry available. |
| Temporary network loss | an authorized registration **keeps running** and the UI says `Offline — previous setup in effect`. See limitations. |
| Reboot / app update | native `BootReceiver` re-registers only an enabled, still-active registration (below). |

## Native configuration contract (`startEmployeeMonitoring`)

`employeeUid` (Firebase Auth UID — never the business employee ID), `projectId`, `environment` (`production|emulator`),
`officeId` (`main`), `officeConfigVersion` (≥1), `latitude`, `longitude`, `radiusMeters` (50–5000), `timezone`. Validated
natively (`MonitoringConfigValidator`); failures return `INVALID_CONFIG: <field>` (field name only). Lab monitoring uses
`startMonitoring` (mode `LAB`, environment `lab`, no owner). Other methods: `stopEmployeeMonitoring` (only if an employee
registration is active), `stopMonitoring` (lab; refused while employee monitoring is active), `getEmployeeEvents`
(employee events), `getEvents` (lab/legacy only), `clearEvents` (lab/legacy only), `getStatus` (adds `mode`, `ownerUid`,
`generation`, `projectId`, `environment`, `officeId`, `officeConfigVersion`).

**`officeConfigVersion` (the Firestore office document version) and the native registration `generation` are different
values and are stored separately.** The generation increments whenever owner, office version or geometry changes
(request ID `test-office-g<N>`); the receiver and the one-shot initial check drop anything from an older generation.

## SQLite schema (v2) and migration

`PRAGMA user_version` 1 → 2, run by `SQLiteOpenHelper` and by `GeofenceSchema.migrate`; a fresh install runs v1 then the same
migration so both are identical. Non-destructive: only `ALTER TABLE … ADD COLUMN`, new tables/indexes/triggers.

`events` (existing columns kept: `seq, id, type, detected_at, geofence_id, lat, lng, accuracy, source, classification`) gains
`employee_uid, office_id, office_config_version, project_id, environment, registration_generation, monitoring_mode,
delivery_state, delivery_attempts, delivered_at`. Existing rows become `monitoring_mode=LEGACY, environment=legacy,
delivery_state=NOT_SYNCABLE`, owner NULL — **never assigned to the current employee**. `registrations` has one row per
generation (mode, owner, project, environment, office id/version, geometry, timezone, created/ended). A v1 saved office becomes
a LEGACY registration.

DB-level guards (triggers, tested on real SQLite):
* ownership/detection columns are **immutable** (only `delivery_*` may change);
* `EMPLOYEE` events must carry uid, office, version, project, generation and `delivery_state=PENDING`;
* lab/legacy events can never carry an employee or be syncable;
* undelivered employee events cannot be deleted (the lab's *Clear* removes lab/legacy rows only).

State change + event insert share one transaction (rolled back together if the insert fails).

## Ownership rules

Ownership is read from the registration of the generation that produced the observation, at detection time — never from
the current session and never at sync time. No registration → `LEGACY`, unowned. No artificial check-out is created on
logout, office change or stop; recorded events are preserved. Initial presence stays `INITIAL_PRESENCE` (not a verified
crossing); a one-shot initial check finding OUTSIDE creates no event (a native EXIT while UNKNOWN is now recorded; see the state machine table in location_reliability.md section 2, item 4); duplicate transitions are ignored; coordinates/accuracy are never invented.

## Permission flow

Employee dashboard card → explains why background location is needed (dialog) → `coordinator.requestPermissions()`:
foreground/precise first, then background (the Android-required order). Permanent denial or an approximate-only grant shows
**Open settings**; returning to the app re-evaluates. Only location permissions are requested. Battery optimization is
never changed and there is no continuous GPS polling.

## Debug laboratory isolation

The lab uses mode `LAB`, environment `lab`, no owner. Native policy: the lab cannot start/stop while employee monitoring is
active; employee monitoring may replace lab monitoring; injection is refused in employee mode and in non-debuggable builds
and injected events are always `LAB`/`NOT_SYNCABLE`; release builds do not restore lab/legacy registrations and do not start
the lab at all. The lab only calls lab methods and the coordinator only calls employee methods (architecture-tested).

## Reboot and background

`BootReceiver` → `restore(reconcile=true)` re-registers only an **enabled, not-ended** registration whose permissions are
present. A persisted configuration is **not** proof of current authorization: it lets native detection resume until the
Flutter coordinator reconciles it at the next launch (stop if no/other session, replace/stop once the server confirms the
office). Force-stop, revoked permissions, OEM battery limits and Doze can still prevent delivery. Physical reboot and real
movement are Task 10.

## Offline behaviour and limitations

* While the office cannot be read, a registration authorized for the **same** employee keeps running; otherwise nothing is
  started and the card shows an error with Retry.
* Remote deactivation or an office change **cannot be detected immediately** while the device is offline; it is applied
  when the device reconnects (profile listener / revalidation on resume). Events detected in the gap carry the registration
  that was in force on the device; the server must validate them against the office version history (Task 7.2/backend).
* Android may delay or skip geofence events; geofencing is best-effort.

## Security and privacy

No password or token reaches native code or the native database (architecture-tested). Logs contain failure codes only.
Backup: `android:allowBackup="false"`, `fullBackupContent="false"` and `data_extraction_rules.xml` exclude the attendance
database from cloud backup and device transfer (the previous default allowed backup). Native events are **not tamper-proof**:
device clock changes, mock locations and rooted devices can falsify detection time and position; the server must treat them
as untrusted evidence. Emulator and production data are separated by project/environment stamped on every event; lab/debug
events can never enter the attendance pipeline.

## Deferred physical tests (Task 10)

Real exit/entry movement, reboot restoration, force-stop behaviour, permission revocation in settings on a physical device,
OEM battery restrictions, airplane-mode recovery.

## Preparation for Task 7.2

Events are already `delivery_state=PENDING` with immutable ownership; 7.2 adds the durable queue/WorkManager upload, idempotent
ingestion keyed by event UUID, delivery state transitions (`PENDING → SYNCING → SYNCED/REJECTED`, with attempts), logout-safe
draining and server-side validation against the office version history.

## Task 7.2 update
Delivery of the recorded events (durable queue, WorkManager scheduling, claims/leases, retry, isolation) is described in
`attendance_delivery.md`. Notable changes to 7.1 behaviour: the coordinator now also sets/clears the **sync identity**
(`setSyncIdentity` / `clearSyncIdentity`) and requests a delivery pass on resume; the dashboard card shows a minimal delivery
line; `getEmployeeEvents` requires the employee UID and returns only that employee's events.

## Attendance reliability update: presence survives a restart of the same registration

Observed problem: the same employee/office produced 3-4 `INITIAL_PRESENCE` events per day, which the server engine counts as `REPEATED_TRANSITIONS` (review required). Cause: every path that ENDS a registration (`stop` from the Dart coordinator on sign-out, a failed precondition such as location services off or a permission change, office reload with a changed version, a reinstall that wipes the database) made the next `start` a NEW generation with presence reset to UNKNOWN, so the one-shot initial check recorded a fresh `INITIAL_PRESENCE` check-in although the employee had been inside all along.

Fix (native, `PresenceMemo` / `PresenceCarryOver` in `RegistrationDecision.kt`, wired in `GeofenceManager`): when a registration is ended or replaced, its last KNOWN presence is remembered in the existing kv table together with employee, project, environment, office, geometry and timezone. A new generation of the SAME employee + office + geometry on the SAME office-local day within 12 h inherits that presence instead of UNKNOWN, then runs ONE verification fix with the RECONCILE kind: same state records nothing; a different precise state records a non-boundary `RECONCILIATION` (no notification, never a fabricated boundary); an imprecise fix changes nothing. A different employee, office, geometry, day, an unknown/older memo or the lab never inherits. A reinstall (database wiped) cannot be bridged and still produces one `INITIAL_PRESENCE`.

## Attendance reliability update: what the server reasons mean

`REPEATED_TRANSITIONS`: a CHECK_IN arrived while an interval was already open (or a second CHECK_OUT after an exit). The engine cannot tell "restarted while inside" from "an exit was missed", so it does not bridge the two entries (the interval restarts at the later one) and requires review. It is counted for INITIAL_PRESENCE too (they are CHECK_IN events). Reviews seen in the live data (two employees, 2026-12-03/04) were produced by this restart pattern, not by two real entries; the engine behaved as designed, the avoidable input is what the native fix removes. Proposed (NOT implemented, requires a functions deployment): treat a non-boundary check-in while an interval is open as a "re-observation" counted separately. It was not changed because it would silently count unproven time when an exit really was missed.

`ELIGIBILITY_UNVERIFIED`, `FLAGGED_EVENTS` etc. are unchanged.

## Unknown-presence transitions (resolved)

The former open question is decided: a native ENTER/EXIT while presence is UNKNOWN is boundary evidence unless `CallbackOriginPolicy` finds it uncertain or contradicted.

State machine (`PresenceMachine`, origin vetted by `CallbackOriginPolicy`; server combinations unchanged):

| Previous | Input | Result |
|---|---|---|
| UNKNOWN | native ENTER, genuine origin | CHECK_IN, `GEOFENCE_TRANSITION` + `BOUNDARY_TRANSITION`, presence INSIDE |
| UNKNOWN | native ENTER, uncertain origin (within 10 s of the last successful addGeofences, or fresh triggering fix with accuracy clearly outside the radius) | CHECK_IN observed: `INITIAL_LOCATION_CHECK` + `INITIAL_PRESENCE`, presence INSIDE (never verified) |
| UNKNOWN | native EXIT, genuine origin | CHECK_OUT, `GEOFENCE_TRANSITION` + `BOUNDARY_TRANSITION`, presence OUTSIDE (server treats an exit without a verified arrival as unmatched) |
| UNKNOWN | native EXIT, fresh triggering fix with accuracy clearly inside the radius | nothing recorded, presence stays UNKNOWN, diagnostic in `last_error` |
| UNKNOWN | one-shot initial check INSIDE / OUTSIDE | CHECK_IN `INITIAL_PRESENCE` / silent OUTSIDE |
| INSIDE / OUTSIDE | native ENTER/EXIT of the other state | CHECK_IN / CHECK_OUT `BOUNDARY_TRANSITION` |
| same state | any duplicate | nothing |
| carried-over INSIDE/OUTSIDE | RECONCILE fix, same state | nothing |
| carried-over INSIDE/OUTSIDE | RECONCILE fix, different precise state | CHECK_IN/OUT `BOOT_RECONCILIATION` + `RECONCILIATION`, presence updated, no notification |
| any | imprecise / straddling fix (UNKNOWN) | nothing |

Callback-origin heuristic (setInitialTrigger(0): Play Services emits no synthetic ENTER on registration, so a callback of the current generation is genuine unless the above applies). Limits: a callback with a missing/stale/accuracy-less location is trusted; a genuine ENTER within 10 s after a re-registration is downgraded to observed evidence; the check only runs while presence is UNKNOWN; it is a heuristic, not proof. JVM tests cover the pure functions; the real reboot/BOOT_COMPLETED path is not verifiable on the emulator and remains a physical-device requirement.
