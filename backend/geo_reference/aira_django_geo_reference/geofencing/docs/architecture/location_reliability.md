# Location detection reliability: causes, options, decision criteria

Status: analysis from code and from the real measurements the owner took (no live access in this task, nothing fabricated). Nothing described as "option" below is implemented.

## 1. What is measured and what is not

Measured (online events, live Firestore): server `receivedAt - detectedAt` 0.7-8.2 s (typically ~1 s); one outlier of 271.8 s; aggregation ~12 s after the last event. Event accuracy 12-41 m, two events at exactly 100 m.

Important: `detectedAt` of a boundary event is the instant the app PROCESSED the platform callback, not the instant the user crossed the boundary. Neither number above therefore contains the operating-system detection latency, which is the dominant delay for "slow entry/exit detection". It can only be measured on a device (section 6).

## 2. Actual causes of slow or missed detection (from code)

1. Geofence responsiveness: `GeofencingRequest` is built with `setInitialTrigger(0)` and the geofence with the default notification responsiveness (0 ms nominal). Play Services still batches and duty-cycles; typical ENTER latency is minutes (commonly 2-6 min), EXIT often longer, and worse when the phone is stationary, in Doze or on an aggressive OEM battery profile. This is a platform behaviour, not a bug in the app.
2. Radius: geometry is validated 50-5000 m. Small radii are crossed late (or never, with indoor fixes of 100 m).
3. Imprecise fixes: a fix worse than the accuracy bound classifies as UNKNOWN (`LocationPolicy.classify`); the initial check then records nothing and presence stays UNKNOWN until recovery retries. The two 100 m events are the fallback cap, i.e. an imprecise fix, not a precise one.
4. Presence UNKNOWN (owner decision, resolved): an ENTER callback is no longer downgraded and an EXIT is no longer swallowed; see the table below.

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

5. Registration drops: location services off, permission revoked, GEOFENCE_NOT_AVAILABLE, reboot, force-stop. These are handled by the dirty marker + re-registration, but nothing is detected while the registration is missing.
6. Doze/battery: the geofence broadcast gets a short temporary allow-list; the follow-up upload was ordinary WorkManager work and could be deferred (now expedited on API 31+, attendance_delivery.md).

No code change can make Android deliver a geofence callback earlier than Play Services decides.

## 3. Evaluation: adaptive Fused Location monitoring

Idea: besides the geofence, request `FusedLocationProviderClient.requestLocationUpdates` (PendingIntent, no service) with an interval chosen from the distance to the office (for example 5 min beyond 2 km, 1 min within 500 m, 15-30 s within 150 m or while the last state is near the boundary), switching to balanced-power/passive priority when far.

- Works without a foreground service ONLY while the app has a foreground-like state. In the background Android 8+ throttles location to a few updates per hour for apps without a foreground service, so PendingIntent updates alone do NOT give a reliable 1-minute cadence. This is the key limitation.
- Cheap and invisible, but unreliable in the background, which is exactly when it is needed.

## 4. Evaluation: location foreground service (FGS)

A properly implemented service would be the only way to get a dependable sub-minute cadence in the background.

Requirements:
- Manifest: `FOREGROUND_SERVICE` and `FOREGROUND_SERVICE_LOCATION` permissions (Android 14, API 34), service declared with `android:foregroundServiceType="location"`; it must be started while the app is visible or from an allowed exemption (an ENTER geofence callback is such an exemption on current Android; verify per OS version).
- A persistent, non-dismissible notification ("Tracking your location for attendance"), its own low-importance channel, tapping opens the app. Android 13+ lets the user dismiss it from the task manager.
- Google Play: a Foreground service permission declaration in Play Console with a demo video; the app already declares background location, so the prominent in-app disclosure and the data-safety form must also cover continuous location use. Review risk is real.
- Permissions: ACCESS_FINE_LOCATION and ACCESS_BACKGROUND_LOCATION already required; POST_NOTIFICATIONS must be granted for the notification to be visible (the service still runs without it, but the user cannot see it).
- Disclosure text (user facing): that location is used only near the office or during work hours, how to stop it, and that it is not shared.

Battery estimate (order of magnitude, device dependent, to be MEASURED): high-accuracy updates every 30-60 s: roughly 3-6 % per hour of continuous use; balanced power every 2-5 min: about 1 % per hour or less. Running only within work hours or within ~1 km of the office keeps the daily cost to a few percent. These are estimates, not measurements.

Start/stop strategy (recommended if built):
1. Idle: geofence only, no service.
2. Start the service when (a) the ENTER/near-office signal arrives (a second, larger "approach" geofence, e.g. 1-2 km, would serve), or (b) the work-hours window opens and the last known state is OUTSIDE/UNKNOWN near the office, or (c) the app is opened.
3. While running: adaptive interval (30-60 s within 300 m of the boundary, 2-5 min otherwise), stop after a verified EXIT beyond a margin, after a quiet period (no movement for N minutes), or at the end of work hours.
4. Always stop on sign-out, device revocation, permission loss or monitoring stop.

How it complements the geofence without double events: both feed the SAME `GeofenceProcessor` / `PresenceMachine` (BOUNDARY kind for geofence callbacks; the service would submit position-derived INSIDE/OUTSIDE with a hysteresis margin). The machine already suppresses same-state observations (duplicate INSIDE after INSIDE records nothing) and `RegistrationDecision` never fabricates synthetic ENTERs, so whichever source sees the crossing first records the single event and the other is a no-op. Service-derived transitions should be recorded with a distinct source/classification so the server can grade them (they are observed from fixes, comparable to geofence evidence), and they need a tolerance so GPS jitter at the boundary cannot flip-flop (require N consecutive fixes beyond radius + accuracy).

## 5. Recommendation and decision criteria

Recommendation: do NOT build the foreground service yet. First measure on real devices (section 6) with the current geofence-only design plus the fixes in this task. Build it only if the measurements show detection latency the owner cannot accept.

Decision criteria (after real-device runs of at least 10 entries and 10 exits per device model, screen off, stationary, battery saver on and off):
- Median ENTER/EXIT detection <= 3 min and p90 <= 8 min: keep geofence only.
- p90 > 8 min or any missed transition in >= 1 of 10 runs, on devices that matter to the business: build the FGS (section 4), scoped to near-office/work-hours.
- Missed transitions concentrated on a few OEMs: document OEM battery exemptions (user instruction) before building the service.
- If Play review of the FGS declaration is not acceptable to the owner: stay with geofence plus a manual "I am at the office" fallback (a product decision, not implemented).

## 6. How to read the measurements already in the app

`DetectionLatencyLog` writes `files/detection_latency_diag.json` (last 20 events): `callbackReceivedAtMs`, `detectedAtMs`, `recordedAtMs`, `callbackToRecordedMs`, `notificationShownAtMs`, `detectedToNotificationMs`, `ackedAtMs`, `detectedToAckedMs`. It measures only what happens AFTER the callback reaches the app. The release app is not debuggable, so `adb run-as` does not work on it; read it on a debug build (`adb shell run-as <applicationId> cat files/detection_latency_diag.json`). A minimal read-only "Latency diagnostics" section in the existing secondary diagnostics screen (new native read method, no primary UI) is recommended before the real-device run but was NOT implemented here because it needs a new native channel method and a new widget outside the scope of the fixes.

To measure the dominant part (crossing to callback), a person must walk across the boundary and record the real wall-clock time of the crossing, then compare with `callbackReceivedAtMs`. Nothing can infer it from the logs.

## 7. Notifications: every path where a genuine check-in/out would NOT notify

Code: `GeofenceProcessor.process` -> `recordedHook` -> `AttendanceNotificationService.onRecorded` (post-commit, failures swallowed).

1. The platform never delivers the callback (see section 2). No notification, no event. FCM cannot change this: it cannot create a location callback.
2. Presence UNKNOWN: a genuine ENTER notifies as a check-in (`BOUNDARY_TRANSITION`); an uncertain ENTER is `INITIAL_PRESENCE` ("Attendance monitoring started", at most once per employee per day); an EXIT is recorded as a check-out unless its triggering location clearly contradicts it.
3. Same-state suppression: an ENTER while presence is already INSIDE (for example Play Services re-emitting after a re-registration) records nothing.
4. Monitoring disabled (`monitoringEnabled=false`, e.g. precondition failed) or an obsolete generation: the callback is dropped by the processor.
5. Non-employee (lab/legacy) events, `INJECTED_TEST` and `RECONCILIATION`: never notified by design.
6. POST_NOTIFICATIONS denied on Android 13+, notifications disabled for the app, or the channel set to "none": `canPost()` is false. The event is already claimed in the ledger, so it is NOT replayed after the user grants the permission (deliberate: no replay of old events).
7. The notification layer failing after the claim (SecurityException, `getLaunchIntentForPackage` null): the event stays claimed and silent. Rare; not changed because a retry would risk duplicates.
8. The application process hook not installed (`GeoAttendanceApplication.onCreate` wraps `install` in `runCatching`): no notification, recording unaffected.
9. Force-stopped app or removed registration: no callbacks until the user opens the app again.

No defect was found that warranted a code change in the notification path; the real defects found are the avoidable restarts (fixed) and, for the user-visible delay, the upload deferral (fixed).

### FCM decision

FCM is NOT required for attendance events (detection and the local notification are native; the server never needs to wake the phone to record attendance). The only genuine candidate is a remote notice of device-change approval/revocation to an employee whose app is closed. Recommendation: defer; do not add `firebase_messaging` now. If added later it needs its own task (token registration, topic/privacy review, Play data-safety update).

## 8. "Task 12" (performance improvements)

No Task 12 specification exists in this repository or session; nothing was invented. What existed before this work: the employee dashboard read data on start, pull-to-refresh, date selection, app resume, midnight rollover and three bounded follow-up reads (3/10/30 s) after the delivery queue acknowledged; the monitoring coordinator polled native presence/sync counts every 10 s; there was no snapshot listener for attendance data (listeners existed only for the office and the user profile); `attendance_engine_closure.md` section 6 holds emulator timing observations only. What this work added: `watchDay` live listeners, a foreground local-events poll with a "recorded on this phone" timeline, and expedited immediate uploads. Not done / still missing: admin overview real-time (kept as refresh), any production-capacity or load measurement, FGS/adaptive location.

## 9. Measurement stages (what can and cannot be measured)

| Stage | Where it is recorded | Observable by the app? |
|---|---|---|
| Boundary crossing -> Android/Play Services callback | nowhere | NO. Android does not expose when it decided the transition. Only a person timing the real crossing can measure it. |
| Callback -> SQLite record | `DetectionLatencyLog.callbackToRecordedMs` | yes (native) |
| Record -> notification | `detectedToNotificationMs` (`notificationShownAtMs`) | yes (native) |
| Record -> Firebase ack | `detectedToAckedMs` (`ackedAtMs`) | yes (native) |
| Record -> Flutter dashboard applies the local event | `EmployeeDashboardCubit.phoneEventAppliedAt` (event id -> device time first applied; compare with the event's `detectedAt`). Diagnostics data only, no UI | yes (Dart, foreground only; driven by the native push `geo_attendance/local_events`, with a 30 s safety poll as fallback) |
| Ack -> aggregation | server summary `calculationAsOf` vs the event's `receivedAt` | yes (server data) |
| Aggregation -> dashboard render | snapshot listener delivery time vs `calculationAsOf` | by comparing `loadedAt` with `calculationAsOf` |

Measured (real, owner-supplied, read-only): upload lag 0.7-8.2 s (typically ~1 s), one 271.8 s outlier, aggregation ~12 s after the last event. Emulator measurements are taken later by the main agent and are not reported here.
Engineering TARGETS (not measurements): local record < 1 s after the callback, dashboard/notification < 1 s after the record (the dashboard is driven by a native post-commit push through `LocalEventBus` and the `geo_attendance/local_events` EventChannel followed by a local snapshot read, expected well under 1 s while the app is in the foreground with a live engine; fallback poll 30 s; NOT yet measured on a device, see employee_dashboard.md).

## 10. Hybrid geofencing: what was evaluated and why nothing was added

- Freshness/accuracy validation already exists (`LocationPolicy`: fresh fix, accuracy bound, boundary margin; the last-known fallback accepts only a fix <= 2 min old and <= 100 m).
- A bounded fresh-location confirmation after an ENTER/EXIT callback, used ONLY as evidence, is feasible (one `getCurrentLocation` after `processBoundary`, never delaying or altering `detected_at`, never creating or cancelling a transition; it could add coordinates/accuracy to the already-recorded event's evidence). It is not implemented: events are immutable once inserted (database trigger), so the evidence would need a separate record, a schema/contract change, and there is no audit evidence yet that the current accuracy is the problem.
- Hysteresis: the audit found no jitter path that flips state, because transitions come from the platform geofence (not from raw fixes) and `PresenceMachine` suppresses same-state observations. Hysteresis would only be needed for a fix-derived (service) source, see section 4.
- Outer zones may only trigger a bounded one-shot location check and must never generate attendance. Not implemented; part of the FGS design if ever built.
- The foreground service is NOT implemented and cannot be justified without physical measurements.

## 11. Notifications on the physical phone (verification status)

POST_NOTIFICATIONS was not granted until the owner granted it (2026-12-04 ~11:20). Until then `canPost()` is false: events recorded before that were claimed in the ledger and silent, by design they are not replayed afterwards. For events after the grant (the 12:59 and 13:03 boundary events): a BOUNDARY check-in/out is not subject to the once-per-day rule (only INITIAL_PRESENCE is); the ledger claim is keyed by event id and lives in the kv table of the same SQLite database, which survives an app update (the database is not wiped by an in-place update; a reinstall/uninstall wipes it). The office name comes from `rememberOfficeName` (set when monitoring starts); if it is missing the text falls back to "the office". Conclusion from code: such events WOULD notify provided the channel was enabled. This is code analysis plus the JVM tests (`AttendanceNotificationTest`); it is NOT verified on a device or emulator in this task. The nine "would not notify" paths are listed in section 7.

FCM token ownership, if ever adopted (design only, nothing added, no `firebase_messaging` dependency): register the token under the employee_devices registry entry bound to the device fingerprint and `authVersion` (Task 13), rotate it on `onTokenRefresh` through the authenticated callable, delete it on revocation/sign-out. Use only for device-change approvals and admin alerts; never for attendance detection (FCM cannot create a location callback).

## 12. Live timers, listeners and read cost

Live timers: the office tile ticks during an open inside session (verified start, or an observed start labelled "observed") and the outside tile during an open outside interval after a check-out, anchored on the server snapshot (`calculationAsOf` + `openPresence/openOutside elapsedSecondsAsOf`) plus the time since it; never negative (a device clock behind the server cannot shrink it), capped to 24 h and to the date's end; only for TODAY; no tick for historical dates or after the date ends (midnight rollover moves `todayKey`, clears today's data and reloads). One 1 s UI ticker, only while the app is in the foreground and an open session exists; no Firebase reads/writes per second; on resume the value is recomputed immediately. Completed totals are not altered: only the open session is added, so no time before the first attendance and none after the final check-out enters the completed break total. A skewed device clock can still offset the live part (the server time is unknown to the device); the next snapshot corrects it. Live elapsed of an open VERIFIED session is now added to the office tile (previously the tile showed closed intervals only until the check-out).

Firestore read cost (employee, per day, estimates): a snapshot listener bills one read per document returned initially and one per changed document afterwards. Today's listeners: 1 summary document + the day's events (typically 2-6 documents) = about 3-7 reads on subscribe, then 1 read per new/changed document (a summary update after every event, an event document when it arrives; ~2 reads per event). Re-subscribing on every resume costs the initial reads again (served from cache where unchanged, billed only for changed documents when the listener resumes within 30 minutes). A date selected in History adds the same for that date while selected. Compared with the previous three follow-up reads of two queries after each acknowledgement, the cost per event is similar or lower; the cost grows only with resumes. Estimates, not measurements.
