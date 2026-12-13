# Physical Android geofence verification (Task 10.1)

**Status: IN PROGRESS. No physical crossing scenario has been executed. Nothing in this file claims native ENTER/EXIT verification.**
Native INITIAL_PRESENCE alone does not satisfy Task 10.1.

## 1. Device and environment

| Item | Value |
|---|---|
| Device | motorola moto g06 power (XT2535-10), Android 15 / API 35, user build, serial ZA223BVMPM (verified before each operation; read-only discovery) |
| App | `com.example.geo_attendance` 1.0.0 (versionCode 1), first installed 2026-11-29; updated in place (`adb install -r`) 2026-12-02, data preserved |
| Backend | the owner's local demo project `demo-geo-attendance`: Auth 9099, Firestore 8080, Functions 5001, loopback only, reached from the phone through `adb reverse` (USB only) |
| Build | emulator-environment debug APK, `EMULATOR_HOST=127.0.0.1`; `PRODUCTION_UPLOADS_ENABLED=false`; `firebase_options.dart` untouched |
| Accounts | synthetic only (a bootstrap administrator created by the owner; the office and employee are to be created by the owner through the app) |

## 2. Approved setup operations performed (2026-12-02)

1. Ports free; no existing emulator export found anywhere; functions recompiled; Auth/Firestore/Functions started with `--export-on-exit build/physical/firebase_data`; all functions loaded. No seed script was run.
2. APK SHA-256 verified, installed with `-r` (no uninstall, no data clearing). First install time unchanged.
3. `adb reverse` for 9099, 8080, 5001 applied and verified with `reverse --list`.
4. Read-only baseline of the phone's native database (copy via `run-as`, inspected with `sqlite3 -readonly`): see section 3.
5. The app was launched (log: "Starting in EMULATOR · demo-geo-attendance").

## 3. Pre-existing data on the phone (identified separately; never cleared)

Native database (schema v3): registration generation 2, EMPLOYEE mode for a **previous** synthetic employee (uid prefix `emp-d205`) from an earlier, now-gone local backend; office version 1, radius 150 m; monitoring enabled and registered; native presence INSIDE; sync identity bound to that previous employee. Events: 1 legacy lab INITIAL_PRESENCE (`NOT_SYNCABLE`) and 1 INITIAL_PRESENCE of the previous employee (`SYNCED`). Pending uploads: 0. Both stay under their original owners.

## 4. Incident: invalid persisted session blocked startup (Task 10.1.1)

**Symptom (owner's logcat):** the app stopped on the startup network-error screen; Retry did nothing. Firebase Auth: `INVALID_REFRESH_TOKEN`; Firestore `UNAUTHENTICATED`; Flutter saw `cloud_firestore/unavailable` and `Auth profile failed (network/unavailable)`.

**Root cause.** The Auth SDK restores the cached user locally with no server check. The profile read then needs a token; the cached ID token had expired, the refresh failed because the new local backend had never heard of that user, and Firestore reports a failed token refresh as `unavailable`. The app classified `unavailable` as a plain network error ("never grant access; allow a retry") and Retry repeated the same path forever. Nothing ever asked the Auth SDK whether the session itself was valid.

**What the real SDKs throw** (reproduced on the dedicated AVD against an isolated Auth emulator, persisted user whose account was deleted on the backend; `getIdToken()` of an unexpired cached token still succeeds):

| Call | Observed |
|---|---|
| `getIdToken(true)` (forced refresh) | `FirebaseAuthException`, **code `unknown`**, message `An internal error has occurred. [ INVALID_REFRESH_TOKEN` |
| `reload()` | `FirebaseAuthException`, code `user-not-found`; the SDK then signs the user out itself |
| a later `getIdToken(true)` | `no-current-user` |
| Firestore `get` with a still-valid cached token | `permission-denied` |
| Firestore `get` when the token must be refreshed (owner's phone) | `unavailable` (cannot be told apart from an outage by the Firestore error alone) |

**Recovery implemented** (smallest change inside the existing architecture):
* `sessionFailureFromException` (auth data layer): for operations on an existing session only, `user-not-found`, `user-token-expired`, `invalid-user-token`, `no-current-user`, `requires-recent-login`, `invalid-credential`, and `unknown`/`internal-error` whose text names `INVALID_REFRESH_TOKEN`, `TOKEN_EXPIRED`, `USER_NOT_FOUND`, `INVALID_ID_TOKEN` are **definitive** ("Your session has expired. Please sign in again."); `user-disabled` is an authorization failure; everything else (connectivity, `unknown` without those names, `too-many-requests`) keeps its ordinary category. Sign-in mapping is unchanged.
* `AuthBloc`: after an **ambiguous** profile failure (network, timeout, unknown) the bloc asks the SDK once per attempt (`revalidateSession`: `reload()` + forced token) and ends the session only on a definitive authentication/authorization answer, through the existing `_endSession` (supported SDK sign-out, login screen with the message). A successful or inconclusive check keeps the recoverable screen. Generation checks discard results after sign-out, retry or account switch. If the SDK signs the user out itself while a restored session is being verified, the login screen carries the same message.
* Recoverable startup screen: a permanent **Return to sign in** action (the ordinary coordinated sign-out), so the user is never stuck even if the SDK cannot tell an outage from an invalid session.
* No token is force-refreshed continuously or per attendance event; no Firebase preference/token storage is touched.

**Native guarantees.** When the session ends, `MonitoringBridge` -> `AttendanceMonitoringCoordinator` stops the previous employee's monitoring and clears the native sync identity; **no attendance row is deleted**. Verified on the AVD: the pending record stayed `RETRY_WAIT` under its owner; after another employee signed in it was **not attempted again** and not uploaded under the new session; the new employee's own record uploaded. While the session is unresolved (startup error) monitoring and the sync identity are left alone (permitted offline behaviour); background delivery under a stale cached token fails safely and keeps the record.

**Offline guarantees.** A genuine outage never logs anyone out (real-SDK tests: Firestore unreachable with a valid session, and every backend unreachable: the recoverable screen stays; "Return to sign in" works, ends monitoring, clears the identity, keeps the record). An unresolved or new session is never authorized from cached profile data.

**Limitations.** (1) If the SDK cannot distinguish the cases the user must tap "Return to sign in". (2) Until a cached ID token expires (<= 1 h) a deleted account's token is still accepted by a local emulator's callable/Firestore (a production backend with token revocation checks would reject it sooner); native delivery in that window uploads only under the record's own owner. (3) Reproduction of the exact `unavailable` form needs an expired cached token; it was reproduced by pointing the app at an unreachable Firestore while Auth reported the user gone (same ambiguous failure, real SDKs).

**Tests.** Unit: `session_recovery_test` (valid session, invalid refresh token, deleted/disabled account, Firestore unavailable with and without a valid session, offline, temporary backend failure, unknown errors, Retry, user-initiated sign-out, races, account switching), `session_failure_mapper_test` (observed codes), splash and bridge tests (monitoring cleanup, queue preserved). Real SDK on the AVD: `tools/run_invalid_session_recovery.sh` modes `probe`, `recover`, `offline`. Regression: analyzer clean, 915 Dart tests (architecture tests included), 201 Kotlin, AVD guard 31, auth 17, native auth 11, monitoring 15 (+1 skipped), delivery 15, cold-start proof.

## 5. Physical scenarios

| ID | Scenario | Result |
|---|---|---|
| A | Outside baseline (no fabricated CHECK_OUT) | not executed |
| B | Foreground ENTER | not executed |
| C | Foreground EXIT | not executed |
| D | Background (Home) ENTER/EXIT | not executed |
| E | Screen-locked ENTER/EXIT | not executed |
| F | Multiple visits, duplicate suppression, summary totals | not executed |
| G | USB disconnected then WorkManager upload | not executed |

Per-event evidence (to be filled; no coordinates): owner-supplied approximate crossing time, native detection time, event UUID, type, source/classification, registration generation, office version, local persistence, acknowledgement, server `receivedAt`, flags, summary, detection and upload latency. Native ENTER/EXIT must be `BOUNDARY_TRANSITION`; INITIAL_PRESENCE, reconciliation and injected events do not count.

## 6. Current blockers

* The owner's local Firebase session is **not running**: the machine rebooted on 2026-12-03 and the export directory `build/physical/firebase_data` is **empty**, so the local administrator, office and employee must be recreated.
* The phone is not currently listed by `adb`; USB reconnection and the `adb reverse` mappings must be re-applied.
* The corrected APK (section 7) has **not** been installed.

## 7. Corrected build awaiting approval

`build/physical/geo_attendance_physical_emulator_debug_v2.apk`, SHA-256 `d110afe95f3214defc52d84d7f8661420e1b2963ba10d70725843b36578b9430`, emulator environment at 127.0.0.1:9099/8080/5001, `PRODUCTION_UPLOADS_ENABLED=false`. Install only with `adb -s <verified serial> install -r` (data preserved).

## 8. Remaining release blockers (unchanged)

Physical ENTER/EXIT (this task), locked/background behaviour, reboot and force-stop, OEM battery restrictions, natural token expiry, long offline recovery, the lost initial check (reconcile-on-launch), production App Check / Play Integrity, Cloud Scheduler and billing, production deployment and upload activation, production identifiers and tile provider, employee test 13-14 investigation.

## 9. Update (Task 10A.2): new application identity and Firebase project
Everything above was recorded for the old application `com.example.geo_attendance` and the local emulators and is kept as history. The app now has the permanent id `com.sriainfotech.geoattendance` and builds against the cloud project `geo-attendance-cfff0` (cloud-configured only; no database, no deployment, no users, uploads disabled; see `architecture/cloud_firebase_configuration.md`).
* The new id installs **beside** the old app with a separate sandbox (empty native database, no session). The old installation on the phone was not touched; its native database holds the earlier records and it may still have an active geofence registration. Retirement procedure (not performed): record counts read-only, sign out in the old app, revoke its location permission, then decide about uninstall with the owner.
* The APK listed in section 7 (`..._v2.apk`, old id) is **superseded**; do not install it. New artifacts are under `build/task10a2/` (checksums in the cloud configuration document). Nothing was installed on the phone in this task.
* The physical scenarios A–G remain **not executed**.
