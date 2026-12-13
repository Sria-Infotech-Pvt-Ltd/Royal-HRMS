# Deferred physical geofencing tests (to run in Task 10, end-to-end)

Decision: finish the full application flow first, then do real-world movement testing.
**Nothing below has been verified on real GPS boundary crossings.** Verified so far on the
moto g06 power (Android 15): permission flows, one-shot location, geofence registration call
success, initial-presence detection, debug-injected events (source `INJECTED_TEST`), local
persistence across process restart, duplicate prevention, stop, clear-history confirmation.

Pending (Task 2.1 Phases D and E):
- D1–D2 foreground exit / entry
- D3–D4 background exit / entry
- D5–D6 screen-locked exit / entry
- D7–D8 exit / entry after removing the app from recents
- D9 multiple consecutive cycles; D10 boundary fluctuation
- Offline entry/exit; event persistence after reopen with real events
- E: reboot (BootReceiver restore + reconciliation), force-stop (not bypassable; re-register on
  open), location services off/on, background permission revoke/restore, airplane mode,
  stop/restart, configuration replacement with real events (generation-based stale filtering)
- Not verifiable by logs: that the app-update reinstall re-registered the geofence
- Record per crossing: crossing time, detection time, latency, distance, accuracy, app/screen/network
  state, expected vs actual event, source, pass/fail. Each needs the user's approval for
  device-wide actions (reboot, force-stop, settings toggles).

## Added by Task 7.5 — native geofence transitions
The emulator's Play-services geofencer did not deliver ENTER/EXIT for simulated GPS in five end-to-end attempts (see `architecture/attendance_engine_closure.md`). On a physical device verify, with the real app and `adb`-independent movement: ENTER → `CHECK_IN/BOUNDARY_TRANSITION`, EXIT → `CHECK_OUT/BOUNDARY_TRANSITION`, several entry/exit cycles in one day with the expected presence and break totals in `daily_attendance`, and that the boundary events are `ACCEPTED` (not flagged) when taken at the office edge.

## Task 10.1 / 10.1.1 status (see `testing/physical_geofence_verification.md`)
Setup done on the moto g06 power (APK installed in place, `adb reverse` mappings, baseline of the existing native data). **No physical ENTER/EXIT scenario has been run.** A startup blocker (a persisted Firebase session whose backend identity no longer existed) was found and fixed in code and verified on the emulator; the corrected APK awaits approval. Still pending exactly as listed above: D1-D10 and E (reboot, force-stop, location services off/on, background permission revoke/restore, airplane mode, stop/restart, configuration replacement). The owner's local Firebase export was empty after a reboot: the local admin, office and employee must be recreated before the physical run.

## Task 10A.2 note
The application id changed to `com.sriainfotech.geoattendance` and the app now targets the cloud project `geo-attendance-cfff0` (configured only; not deployed). Physical tests must use the new id and a cloud staging backend (Task 10A.3) or the local emulators; the old `com.example.geo_attendance` installation is preserved and unverified. Every item above is still pending.
