# Office setup (Task 5)

The admin's Office tab replaces the placeholder. One office, document `office/main`, schema and
security rules unchanged from Task 3.

## Layers
```
presentation: OfficeSetupScreen · OfficeMap · OfficeLocationFields · OfficeRadiusControl · OfficeStatusControl · OfficeCubit/State
domain:       OfficeConfig · OfficeDraft/OfficeInput · OfficeValidation · OfficeRepository · OfficeLocationProvider
data:         OfficeRepositoryImpl · OfficeRemoteDataSource (+ Firestore impl) · DeviceOfficeLocationProvider · mapper
```
Domain is pure Dart. Presentation imports no Firebase and no `MethodChannel`; widgets talk only to
`OfficeCubit`. The data source receives the `FirebaseFirestore`/`FirebaseAuth` of the **selected app**
(`FirebaseInstances`); `FirebaseFirestore.instance` is never used.

## OfficeRepository
`fetchOffice()` (server-confirmed; `Success(null)` = not configured yet, an expected state),
`watchOffice()` (server snapshots only), `createOffice(input)`, `updateOffice(input, expectedVersion)`.
The acting administrator is the **authenticated session's UID**, read in the data layer; no UID, timestamp
or version ever comes from the form.

### Transactions and versioning (`OfficeRepositoryImpl` over `OfficeTransaction`)
- **Create:** transaction reads `office/main`; if it exists → `conflict/already_exists`. Otherwise writes
  `configVersion: 1`, server `createdAt`/`updatedAt`, `updatedBy: uid`.
- **Update:** transaction reads the current document inside the transaction; a missing document or a
  `configVersion` different from the version the form was loaded from → `conflict/version_conflict`
  (nothing written, nobody overwritten). An input equal to the stored values writes nothing (no version bump).
  Otherwise it writes the changed fields, `configVersion = expected + 1`, server `updatedAt`, `updatedBy: uid`
  and **does not write `createdAt`** (it stays as stored).
- After commit the document is **re-read from the server**; success is reported only for what the server holds.
  If the commit succeeded but that confirmation read fails (the connection dropped right after the commit), the
  result is **`network/unconfirmed_save`** ("may have been saved, could not be confirmed"), **not** "not saved":
  the cubit treats it like a conflict — the draft is kept, further saving is blocked and **Reload** shows exactly
  what the server holds, so a change can never be both reported as failed and silently applied.
- Firestore retries a transaction when the document changed under it; the re-run re-checks the version.
- Transactions need connectivity and are never queued: offline (or a timeout) is a network/timeout failure,
  never a "saved". The Firestore rules remain the authorization boundary (active admin, exact fields,
  ranges, version +1, `updatedBy == auth.uid`, `updatedAt == request.time`, immutable `createdAt`).
- Failure mapping: invalid stored document → `serialization/invalid_office` (blocks editing; it needs
  correcting at the backend); permission denied → authorization; unavailable → network; hang → timeout.
  A new `FailureCategory.conflict` carries optimistic-concurrency failures.

## OfficeCubit (single owner of the form state)
`OfficeState` holds: `loadStatus` (initial/loading/unconfigured/loaded/failure), `saved` (last confirmed
office), `draft` (raw form text), `errors`, `saveStatus` (idle/saving/saved/conflict/failed),
`locationStatus` (idle/locating/failed), `lastFix`, `remoteOutdated`, `focusSerial`. Derived: `isDirty`,
`canSave`, `selectedPoint`, `timezoneMismatch`.

Rules: Save is disabled unless the form is dirty; duplicate saves, duplicate location requests and any save
during a conflict are ignored; invalid data is never sent; the draft survives every recoverable failure.
Staleness uses counters: a **load** result never replaces a draft edited after the load began, and a
**location** result never overwrites coordinates picked/typed after the request started. A server-confirmed
newer version silently refreshes a *clean* form but only raises a notice on a *dirty* one. A conflict keeps
the draft and offers **Reload** (explicitly discarding it). The cubit is created per admin session (the
router keys it by `sessionId`), cancels its subscription on close and never emits after close.

## Screen behavior
Name · map (pin + meter-based geofence circle, tap to select, pan/zoom, legend) · Use current location ·
latitude/longitude · radius slider (50–1,000 m) + numeric field (50–5,000 m) with a small-radius advisory ·
active/inactive switch (confirmed when turning off) · read-only timezone (Asia/Kolkata) · Save.
No default or fabricated coordinates are ever saved: a new office starts with nothing selected and a
"tap the map" hint. The map only visualizes; it performs no detection and moving it never registers a native
geofence. Edits survive switching admin tabs (the tab keeps its state); leaving the screen with edits asks
first (`PopScope`). Signing out discards edits without a prompt (not intercepted by the shell).

A stored timezone other than `Asia/Kolkata` is reported and **never silently overwritten**: saving is
blocked until the admin explicitly chooses "Use Asia/Kolkata".

## Validation (mirrors the Firestore rules)
Name required, trimmed, ≤ 100 chars · latitude finite in [−90, 90] · longitude finite in [−180, 180] ·
radius finite in [50, 5,000] (default 150) · timezone fixed. NaN/Infinity rejected. Advisory below 100 m;
no accuracy is ever promised.

## Current location
One-shot only, via the existing native `getCurrentLocation` (a fresh high-accuracy fix, never a cached one)
behind `OfficeLocationProvider`. Foreground permission is requested **only** when the admin taps the button;
background location is never requested; location services are checked; a 20 s timeout applies. Failure codes:
`permission/foreground_denied`, `permission/foreground_permanently_denied` (offers app settings),
`locationUnavailable/services_disabled`, `timeout/location`. Manual entry always works. Coordinates are never
logged. No continuous tracking.

## Map technology
`flutter_map` 8.3.2 + `latlong2` 0.10.1 (resolved with no change to any existing package).
Tile provider is configurable (`MapTileConfig`; `--dart-define=MAP_TILE_URL=…`, `MAP_TILE_ATTRIBUTION=…`,
`MAP_TILES_ENABLED=false`). The default is **OpenStreetMap standard tiles for limited development use only**,
complying with the OSM tile usage policy: the app identifies itself with its package name as User-Agent,
attribution (“© OpenStreetMap contributors”) is always visible, tiles are fetched only for the visible map
(no bulk download, no prefetch, no offline store) and normal HTTP caching applies. **Before production,
switch to a provider whose terms allow your traffic** (OSM's public servers are not for heavy production use).
No Google Maps, API key or billing. Tile failure shows a notice but never erases the selection or blocks
manual entry. Automated tests never touch tile servers (no tiles, or an injected failing provider).

## Offline behavior
(Found by the real-emulator tests: with the Firestore client's `disableNetwork()` the Android transaction commit
still succeeds while server reads fail, which is exactly the "committed but unconfirmed" case above; a genuine
outage fails the transaction and writes nothing — verified separately with the emulator stopped.)

Reads need the server (`Source.server`); saves need connectivity. Offline, the screen shows a load failure
(Retry) or a save failure ("Nothing was saved", edits kept). Nothing is queued.

## Activation and deactivation
`isActive` is persisted through the existing contract and bumps the version like any other edit. Turning
it off is confirmed and explained: once automatic attendance exists (Task 7), an inactive office stops
employee monitoring. Nothing starts or stops monitoring in this task, and no monitoring status is shown.

## Task 7.3.1 update: server-only writes and history
`office/main` can no longer be written by any client. Saves go through the trusted `saveOffice` callable, which commits the office,
an immutable `office_history/main_v{N}` entry and the previous entry's validity boundary in one transaction. The Flutter repository
(`OfficeRepositoryImpl`) now uses `OfficeCallableDataSource` (`FunctionsOfficeDataSource`, injected `FirebaseFunctions`) for writes and
`FirestoreOfficeDataSource` (reads only) for observation; conflict and `network/unconfirmed_save` behaviour are unchanged. Firestore's
`disableNetwork()` no longer affects saves. See `attendance_ingestion.md`.
