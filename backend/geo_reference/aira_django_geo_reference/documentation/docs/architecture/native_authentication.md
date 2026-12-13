# Native Firebase authentication for the Android background worker (Task 7.3.2)

Goal: a WorkManager worker must be able to prove, **without a Flutter engine, isolate or screen**, which authenticated employee,
Firebase project and environment it acts for, before any future delivery (Task 7.3.3). Nothing is uploaded in this task:
the transport is still `UnavailableTransport`, no event can become `SYNCED`, the app writes no attendance documents.

## Feasibility findings (all verified, not assumed)

| Question | Finding | Evidence |
|---|---|---|
| Does the native Firebase Auth SDK see the FlutterFire session? | **Yes.** FlutterFire is a thin wrapper over the same `FirebaseAuth` instance of a `FirebaseApp`; the SDK persists the signed-in user itself, keyed by app name + application id. Native and Dart share it. | Plugin source (`FlutterFirebaseAuthPlugin.kt` uses `FirebaseAuth.getInstance(app)`), emulator tests |
| Can a named app be recreated after process death and restore the session? | **Yes**, if native creates it with the **same name and options** as Dart (`emulator`, same appId/apiKey/projectId). | Cold-start proof (pid 16766, fresh process): `AUTHORIZED` |
| Token refresh without Flutter? | **Yes**, `FirebaseUser.getIdToken(false)` refreshes only when needed; `getIdToken(true)` was exercised in the fresh worker process (`forcedRefresh: OK`). | Cold-start diagnostic |
| Emulator host config preserved? | `FirebaseAuth.useEmulator(host, port)` only records a per-app endpoint (idempotent, no "already used" exception in SDK 25.0.0 bytecode). Native applies it from the persisted config **before any operation**; Dart's `automaticHostMapping:false` host is passed through unchanged (127.0.0.1 via adb reverse, or 10.0.2.2). | Bytecode + emulator tests |
| Safe sharing of one Auth instance? | **Yes.** `FirebaseApp.initializeApp(name)` throws if the name exists, so native **never replaces or deletes** an app. FlutterFire's `initializeCore` adopts apps that already exist and a same-name `initializeApp` with a matching API key returns the existing app. | Plugin source; restore proof: native first, then Flutter adopts the app and session |
| Logout / account switch invalidation? | Immediate in-process (same Auth instance: `NO_USER` / `UID_MISMATCH`), plus epoch invalidation of in-flight resolutions. | Emulator tests, Kotlin tests |
| Init before the Flutter engine? | **Yes**, demonstrated. | `native_auth_restore_test.dart` |

No blocker was found. The provider is real; `UnavailableSessionProvider` is no longer wired (it remains only as a Kotlin type used by one unit test).

## Dependencies

`firebase-bom:35.2.0` (the BoM the FlutterFire plugins already resolve) + `firebase-auth` (no version). Resolved runtime classpath is
**unchanged**: firebase-auth 25.0.0, firebase-common 23.0.0, firebase-functions 23.0.0. No Firestore/Functions native dependency was added:
the employee check uses the Firestore REST endpoint with the user's own ID token (`HttpURLConnection`), so security rules decide.
Test-only: `org.json:json` (Android's `org.json` is stubbed in JVM tests).

## Components (Kotlin, `geofence/`)

* `NativeFirebaseConfig(.kt)` – non-secret config + strict validator + `NativeFirebaseConfigStore` (kv table, re-validated on load). Release builds
  never accept an emulator config; emulator needs a `demo-` project, the named app `emulator`, an `AIza…` key of the right shape, a bare host and ports 1–65535;
  production needs the default app, a non-demo project and no emulator fields. Nothing secret is stored (architecture test).
* `NativeFirebase(.kt)` – idempotent, synchronized app resolution behind seams (`FirebaseAppFactory`, `AuthGateway`). Emulator: the named app only,
  never the default app, never replaced; production: the native default app must already exist and have the intended project. Any mismatch fails closed.
* `NativeSessionProvider` – config → project/environment match → intended app → signed-in uid == identity uid → SDK token → server-confirmed profile →
  epoch + user re-check. Typed `SessionFailure` (NO_USER, UID/PROJECT/ENVIRONMENT_MISMATCH, CONFIG_MISSING/INVALID, AUTH_EXPIRED, TOKEN_REFRESH_FAILED,
  ACCOUNT_DISABLED, EMPLOYEE_INACTIVE, UNSUPPORTED_ROLE, PROFILE_MISSING, NETWORK_UNAVAILABLE, AUTHORIZATION_UNAVAILABLE, SESSION_INVALIDATED, INIT_FAILED).
  `definite` failures block delivery (`BLOCKED_AUTH`); transient ones keep events pending and schedule a retry. Events are never altered.
* `EmployeeProfile.kt` – `users/{uid}` read through REST with the user's ID token; `role == employee && isActive == true` or nothing. Admins and unknown roles are
  `UNSUPPORTED_ROLE`; a rules-denied read (403) cannot be told apart from "missing profile" and is reported as inactive (both block). The ingestion function remains
  the final authority.
* `SyncEngine` – without a transport it still probes the session (throttled to once per 5 minutes per identity epoch) so the app can show an honest state;
  the probe changes no event. With a transport (7.3.3) a definite failure blocks, a transient one retries.
* `SyncComponents` – always wires `NativeSessionProvider`; `sessionsOverride` is a unit-test seam never assigned by production code (architecture test).

## Environment isolation rules

Every resolution starts from the persisted, validated config; `FirebaseAuth.getInstance()` is never called without an explicit app; emulator mode never touches the
default app; release builds never activate emulator config; `APP_ENV`, the named-app architecture and `automaticHostMapping:false` are unchanged. The identity and config
are cleared together on logout. Config reaches native with `setSyncIdentity` (Dart `nativeFirebaseSettingsFor(AppEnvironment)` in `lib/app/`).

## Token handling

The SDK owns tokens: refresh happens only when the SDK decides (or in the debug diagnostic). Tokens exist in memory only inside the audited files
(`NativeFirebase`, `EmployeeProfile`, `NativeSessionProvider`, `AuthDiagnostics`); an architecture test forbids passwords/refresh/access tokens everywhere, ID-token handling
elsewhere, and logging/SharedPreferences/SQL writes in those files. `Authorized.tokenProvider` re-reads the SDK token at use time and returns null if the user or identity changed.
**Guarantees/limits:** a revoked, disabled or deleted account is only detected when a refresh or a profile read reaches the server; while offline the device keeps events (never lost)
but cannot know about revocation; an ID token already issued stays valid until it expires (≈1 h) even if the account is disabled.

## Invalidation (epoch)

The sync identity has an epoch that changes on login, logout and account switch. The provider re-checks it (and the current Auth uid) after every blocking step (token, profile
read) and returns `SESSION_INVALIDATED` instead of a stale authorized session. Tested for logout, switch and sign-out during the profile read.

## What "without Flutter" means here

Distinguished states (only the tested ones are claimed): app **backgrounded** (not tested separately: strictly weaker), screen/Activity **destroyed**, Flutter **engine absent**
(proved: `flutterEngineConfigured=false` in the worker process), process **terminated** (`run-as … kill -9`/system stop) and **recreated** (new pid), then native
restores app + session. **Not tested and not claimed:** device reboot, user force-stop with later automatic start (a force-stop cancels JobScheduler jobs until the app next starts),
natural token expiry.

## Proof on the dedicated AVD (`tools/native_auth_cold_start.sh`)

1. `native_auth_cold_prepare_test.dart` signs in, persists identity+config, schedules a **debug-only** WorkManager diagnostic job (+45 s), `--no-uninstall`.
2. The app process is gone (`flutter test` stops it). A new process is started **without an Activity** through WorkManager's own exported receiver, which re-registers the job.
   The job ran in that fresh process: `flutterEngineConfigured=false`, `result=AUTHORIZED`, `uidMatches`, `projectMatches`, `forcedRefresh=OK`.
3. `native_auth_restore_test.dart` (new process): native resolves **first** (restores app + session), then the real app boots; Flutter adopts the app, no login screen, same uid.

The diagnostics (`debugResolveSession`, `debugScheduleAuthDiagnostic`, `AuthDiagnosticWorker`) refuse to run in non-debuggable builds and write only stable codes + pid/uptime.

## MethodChannel review

`setSyncIdentity` validates uid/project/environment **and** the Firebase config (rejected: bad host, wrong app name, bad key, bad port, emulator config with a production identity, production project with
emulator settings); `clearSyncIdentity` also clears the config; `getEmployeeEvents` now also requires the SDK's persisted native user to equal the identity's employee (same project/env), otherwise returns nothing;
`getSyncStatus` is limited to the current identity and now carries `sessionCode`/`sessionCheckedAtMs`; `startEmployeeMonitoring`/`stopEmployeeMonitoring` are unchanged (identity-bound by 7.1 policy). Limitation: they
remain callable by Dart code; the trust boundary is the app itself, not a separate process.

## Dashboard placeholder

`MonitoringStatusCard` shows, only with queued records or a checked session: sign-in required (NO_USER/AUTH_EXPIRED/TOKEN_REFRESH_FAILED), session mismatch, offline, authorization unavailable,
not authorized (inactive/role/profile/disabled), "Server upload is not enabled in this build", and the pending count. No success timestamp (only a real upload confirmation can show one).

## Outstanding 7.3.1 issues (carried forward; none blocks 7.3.2)

No historical employee-activation history (a deactivated-then-reactivated employee's old events are judged by current state); stale/pre-history office versions are accepted **with flags**; 400-day maximum event age;
10-minute future tolerance; recovery path for terminal `REJECTED` events is undefined; App Check is not configured for production; transient backend/rules test failures after emulator restarts were observed (not reproduced);
a residual AVD-serial window remains between watcher checks. **Must be decided before 7.3.3:** App Check production configuration and the rejected-event recovery policy. Before 7.4: employee activation history.


## Cloud project consistency (Task 10A.2)
In production the native layer uses the default `FirebaseApp` created from `android/app/google-services.json`, which now belongs to
`geo-attendance-cfff0` / `com.sriainfotech.geoattendance`. `NativeFirebase` rejects a Dart-supplied `projectId` that differs from that
app's project, so Flutter and native can never silently use different projects. The application id change created a separate sandbox
(own SQLite database, own authentication state); nothing is migrated from the old `com.example.geo_attendance` installation.
