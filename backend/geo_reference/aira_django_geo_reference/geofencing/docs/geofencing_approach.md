# Task 2 — Geofencing approach (Android)

## Decision
Native Android `GeofencingClient` (Google Play Services `play-services-location:21.3.0`),
called from Kotlin through a MethodChannel. Events are received by a manifest-registered
`BroadcastReceiver` (no Flutter engine needed) and written to a native SQLite database
(state + event in one transaction). Flutter only configures, displays and reads.

## Alternatives
| Option | Verdict |
|---|---|
| Native GeofencingClient + own Kotlin glue (chosen) | Hardware-assisted, low battery, survives screen-off/process death, free. Needs ~300 lines Kotlin. |
| Flutter geofencing packages (e.g. geofence_service, native_geofence-style plugins) | Several rely on foreground services/Dart isolates or are lightly maintained; Dart-isolate delivery adds a failure mode. Not adopted; none verified against AGP 9 / Android 15 here. |
| geolocator position stream / Dart timers | Foreground/service-bound, high battery, killed by OEM/Doze. Excluded by the brief. |
| Paid SDKs (e.g. Radar, Transistorsoft background-geolocation commercial license) | Cost/approval required. Not used. |

## Behaviour and limits
- Play Services geofences are dropped on reboot, location-mode toggle, permission revoke, app data clear and force-stop. Reboot is handled by `BootReceiver` (only when monitoring was enabled and permissions remain). Force-stop cannot be bypassed: Android blocks all receivers until the user opens the app again; the app re-registers on open.
- Swipe-away from recents is not a force-stop; geofence delivery continues.
- Android 11+: background location can only be granted from system settings ("Allow all the time"); foreground permission must be granted first.
- Platform latency is typically tens of seconds to a few minutes (Android documents ~2 min responsiveness at best; stationary/Doze can be longer). Radius < 100 m is less reliable; lab minimum is 50 m, default 150 m.
- No dwell/hysteresis is used (ENTER/EXIT only), so boundary jitter can produce extra pairs; a dwell delay would delay short-break exits by that amount. Evaluate with real data before adding one.
- Initial state: a single one-shot location check at Start (accuracy-aware; ambiguous = Unknown) — never continuous tracking. Initial presence is labelled `INITIAL_PRESENCE`, an initial Outside produces no event, post-reboot disagreements are labelled `RECONCILIATION`.
- Licensing: Play Services location is free to use under the Google APIs terms; `permission_handler` is MIT.
