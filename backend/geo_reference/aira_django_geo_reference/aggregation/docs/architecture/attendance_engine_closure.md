# Attendance engine — integration and closure (Task 7.5)

The attendance engine (Task 7) is verified end to end and closed. This document is the single place that states what the system is, what was
**actually observed** on the dedicated AVD and the isolated emulators, what is guaranteed, and what is still unproven.

## 1. Architecture (one page)

```
 Android device                                        Firebase (isolated emulators here; nothing deployed)
 ┌───────────────────────────────────────────┐        ┌────────────────────────────────────────────────────────────────┐
 │ Geofence (Play services)  ──► GeofenceProcessor│    │ ingestAttendanceEvents (callable, schemaVersion 1)              │
 │ one-shot initial/reconcile checks ─┘     │        │   auth → active EMPLOYEE → per-event: identity, environment,    │
 │ SQLite v3: events (immutable ownership)  │  HTTPS │   time policy, EMPLOYEE ELIGIBILITY at detectedAt (7.4.1),      │
 │ DeliveryQueue (claims, leases, retry)    │ ─────► │   OFFICE HISTORY (7.3.1), location evidence → attendance_events │
 │ WorkManager (no Flutter engine needed)   │        │   (create-or-compare by UUID: idempotent)                       │
 │ Native Firebase auth (SDK-managed)       │ ◄───── │ per-event outcomes (accepted / alreadyAccepted / retryable …)   │
 └───────────────────────────────────────────┘        │                                                                │
          ▲ status channel (local only)               │ onDocumentCreated attendance_events  ─┐  (never recursive)   │
          │                                           │ onDocumentCreated eligibility change ─┤                      │
   Flutter UI (monitoring card)                       │   aggregation_work/{uid}: blind enqueue, lease + epoch fence    │
                                                      │   → bounded context → PURE calc engine (7.4.2) → daily_attendance│
                                                      │ reconcile (scheduled; emulator entry) · backfill · rescan       │
                                                      └────────────────────────────────────────────────────────────────┘
```
Ownership of each concern: native layer *detects and records*; the queue *delivers*; ingestion *decides what is accepted*; the engine *calculates*;
the aggregator *persists and recovers*. Clients never write attendance or summaries (rules).

## 2. End-to-end verification evidence (dedicated AVD, isolated emulators)

`integration_test/attendance_engine_e2e_test.dart` driven by `tools/run_attendance_engine_e2e.sh`:

1. Administrator signs in **through the UI**; creates the office **through the UI** (server writes the immutable history); creates an active employee **through the UI** (server records the eligibility history).
2. Delivery is switched off with the **simulated** `debugSetOutage` seam; the employee signs in with the **simulated GPS inside the office**.
3. The **native** one-shot location check records a real, employee-owned **`CHECK_IN` / `INITIAL_LOCATION_CHECK` / `INITIAL_PRESENCE`** in SQLite (provenance asserted; no injected event anywhere in the flow). Nothing reaches the server.
4. Logout stops native monitoring, clears the sync identity, makes the events unreadable, **preserves the pending event**; no event is fabricated.
5. Connectivity returns; the employee signs in again; the pending event (original UUID and detection time) and a second initial-presence of the new registration are delivered by WorkManager through the **real callable**, accepted by **real ingestion**, and the **real Firestore trigger** creates `daily_attendance`.
6. The Dart `DailyAttendance` model parses the **actually generated** document (read through the employee's own Firestore client, so the rules are exercised too).
7. **Cross-layer consistency, event by event:** SQLite = `attendance_events` = summary for the event UUID, employee UID, office id and version, event type, source, classification, **original detection time to the millisecond**, validation status (`ACCEPTED`), delivery state (`SYNCED`), server `receivedAt` ≥ detection, and the same office-local date everywhere.
8. Semantics checked in the summary: initial presence is **not** a verified arrival (`firstCheckIn == null`); the repeated entry is reported (`REPEATED_TRANSITIONS`) and not bridged (the open interval starts at the *latest* entry); presence is `0` confirmed.
9. A departure is then delivered through the **real ingestion endpoint** (clearly labelled *not native detection*); the real trigger updates the summary: `currentStatus OUTSIDE`, `presenceSeconds 0`, **`observedPresenceSeconds 75`** reported separately, status `REVIEW_REQUIRED` for the repeated entry.

### What was NOT achieved: native boundary transitions on the emulator
Across **five** end-to-end attempts and three movement strategies (a single fix, a steady GPS feed, an interpolated path at 15 m/s with simulated accelerometer motion) the emulator's Play-services geofencer registered the geofence, evaluated an initial state ("initial event filter not matched"), and **never reported an ENTER or EXIT** after the simulated GPS moved across the boundary. Native `GEOFENCE_TRANSITION` events (real ENTER/EXIT crossings) are therefore **unverified on this platform**. The test probes for a native EXIT on every run and records the result (`native-exit-probe observed:false`); it never substitutes a debug-injected event. Verifying real crossings, entry/exit cycles and the break/multi-visit totals from native events is a **physical-device** item (Task 10). Those totals *are* verified from events delivered through the real ingestion endpoint (Task 7.4.3 suites).

## 3. Defects found and fixed during closure (what real integration exposed)

| # | Defect | Fix |
|---|---|---|
| 1 | An enqueue failure in the trigger handler was swallowed: a committed event with **no durable pending work** is lost for good. | The enqueue failure is rethrown and the triggers use `retry: true` (processing failures stay recorded + reconciled). |
| 2 | The loader's notion of a usable event was weaker than the engine's (malformed/future/not-yet-received events could be taken as the canonical `CHECK_IN`). | `considered()` now mirrors the engine's admission rules exactly. |
| 3 | A late event that resolved an earlier open interval left **stale summaries on later days** that still carried it. | Affected dates extend to the latest summary that carries an open interval (found by the randomized equivalence test). |
| 4 | "Known outside since yesterday" counted as *touching* a day: a summary would be created for every day an employee is not at the office. | Open-outside no longer counts as a recorded day (still reported). |
| 5 | Context-limited dates cleared their markers: **unrecoverable**. | They stay dirty (retried with backoff); the summary is an explicit `INCOMPLETE_CONTEXT`. |
| 6 | Dirty-range overflow was not recoverable. | Explicit `DIRTY_OVERFLOW` + `rescanEmployee` (windowed, durable). |
| 7 | 50 concurrent enqueues fought over one document (44/50 aborted in the emulator; retries made it worse). | Enqueue is a **blind commutative write** with unique tokens (no read-modify-write); 0 failures, 177 vs 1 578 reads, 3.6 s vs 115 s. |
| 8 | Each dirty time expanded separately (≈800 reads for a 50-event backlog). | Times within 36 h share one expansion (proved monotone): 79 reads. |
| 9 | An employee reading **their own not-yet-existing summary** got `permission-denied` (null `resource`), breaking the first-day dashboard read. | Rules: a `get` of an id starting with the caller's own uid is allowed (missing ⇒ not-found). Rules test 44. |
| 10 | Ingestion flagged every event within 10 minutes **after account creation** as `ELIGIBILITY_TRANSITION_NEARBY`. | No tolerance after a PROVISIONED creation (nothing can exist before the account); a BASELINE keeps it. |
| 11 | The engine dropped an event ingestion had accepted *with* the nearby flag as "known-ineligible" (misleading reason, event vanished from counts). | The engine honours the flag: kept as unverified. Loader mirrors it. |
| 12 | `effectiveAt` was documented as "the commit". | Corrected: a clock reading taken inside the transaction callback just before the commit (see `employee_eligibility_history.md`). |

## 4. Recovery guarantees (all exercised by tests)

A committed event is never permanently missed because of: failure **before** the durable enqueue (rethrown, platform retry — tested with a mock db, labelled); failure **after** enqueue before processing (durable markers + `nextAttemptAt`, reconciliation); failure **during** summary persistence (atomic commit, nothing partial; markers kept); **worker termination** (lease is the watchdog, new epoch fences the dead worker); lease expiry and stale commits (`LEASE_LOST`); duplicate trigger delivery (idempotent, no rewrite); concurrent arrival (token markers survive an older worker's clear); a **lost trigger delivery** or events that predate aggregation (`backfillEvents`: durable cursor, bounded, idempotent, emulator-only entry, never touches events); an incomplete or over-limit context (explicit `INCOMPLETE_CONTEXT`, retried). Ingestion's acknowledgement never depends on any of it.

## 5. Offline and lifecycle results
Offline record → preserve → deliver (original UUID + detection time) is verified natively (this flow) and in the delivery suite (multiple events, real connection failure, lost acknowledgement, idempotent retry). Delayed events correct earlier summaries (real triggers, shuffled arrival equivalence). Deactivation/reactivation, logout, account switching, admin denial, debug/legacy exclusion, direct-write denial: delivery and monitoring suites. Office deactivation, radius/location change and registration replacement are covered by the monitoring suite; none fabricates an event.

## 6. Performance observations (emulator; NOT production capacity)
Exact counts are of the documents **our code** reads/writes (a measurement seam; the emulator exposes no billing counters; transaction retries are included).

| Workload | Result |
|---|---|
| Normal day, 8 events, one trigger each | **183 → 175 reads, 56 writes total** (≈22 reads, 7 writes per event), ≈55–65 ms per event |
| 50 delayed events, one trigger each, racing (before the fix) | 44/50 handler failures, 1 578 reads, 115 s |
| Same, after the fix | **0 failures**, 177 reads, 104 writes, 3.6 s; real triggers: 50 enqueues, 50 claims, consistent in ≈1.3 s |
| Same 50 events coalesced into one pass | **78 reads, 6 writes**, 67 ms |
| 20 employees × 8 events concurrently | 3 500 reads, 1 120 writes, 1.9 s total (≈12 ms/event); no cross-employee mixing |
| Real triggers, 10 employees × 8 events | 80 enqueues, 80 claims, all consistent in ≈0.85 s |

A coalescing debounce (one trigger → one pass per employee per burst) would cut work further but was not needed for correctness; it is a backlog item. Per-employee write contention remains a **production** unknown until measured on a deployed project.

## 7. Dashboard read contracts
See `dashboard_read_contract.md` (fields, three distinct statuses, provisional elapsed semantics, missing/incomplete handling, freshness).

## 8. Remaining limitations and blockers
* **Native ENTER/EXIT not observable on the emulator** (above); initial presence and reconciliation are the only native event sources verified here.
* A fresh registration (after logout/login) discovers presence again and records a second `INITIAL_PRESENCE` with no check-out in between (by design: no artificial check-out). The engine reports it as `REPEATED_TRANSITIONS` (review), not as attendance.
* The AVD's clock drifts relative to the host (observed 32–34 s behind): events near an account's creation can be flagged; the e2e test measures and waits it out. Real devices have their own skew; the server policy (±10 min tolerance, flag-not-reject) is the mitigation.
* Reconciliation and the day-closure sweep need Cloud Scheduler (billing) in production; not deployed. Production uploads remain disabled (`PRODUCTION_UPLOADS_ENABLED=false`).
* One timezone per calculation; `FINALIZED` is never produced (a finalization/reopen policy is future work); no review workflow for `REVIEW_REQUIRED`/`REJECTED`.
* Firestore per-document write limits under bursts, trigger cold-starts and real throughput are unmeasured.

## 9. Production prerequisites (nothing was deployed)
Deploy functions (Firestore triggers + scheduler), `firestore.rules` and the **new composite indexes** (`attendance_events employeeUid↑ detectedAt↑`, `daily_attendance dayClosed↑ dayEnd↑`) **before** enabling aggregation; Cloud Scheduler + Blaze billing; run the office-history and eligibility migrations first; App Check (Play Integrity) and the production upload gate are separate approvals; monitor `aggregation_work` records with `lastErrorCode`.

## 10. Deferred physical test checklist (Task 10)
Real geofence **ENTER/EXIT** crossings and multi-visit days; reboot with queued events and reconciliation; force-stop then recovery; app removed from recents; airplane-mode and long-offline recovery; permission revocation in system settings; OEM battery/Doze limits; GPS accuracy and drift near the boundary; device clock skew/manual clock change; token expiry on a physical device; Play-services geofencer behaviour on a Moto-class device.

## 11. Task 8 readiness
**Ready** for the employee/administrator dashboards: the read contract is defined, the rules allow the reads (including the not-yet-existing summary), the Dart model parses real documents, the three statuses are separable, and every server path is verified under the real triggers. **Not ready for production attendance** until the physical-device checklist and the production prerequisites are done.

## 12. Roadmap
| Task | Scope | State |
|---|---|---|
| 7 | Native monitoring, delivery, ingestion, eligibility/office history, calculation, aggregation, closure | **closed (this document)** |
| 8 | Employee dashboard (today, history, provisional elapsed, pending/upload status) | next |
| 9 | Administrator dashboards (day overview, review of `REVIEW_REQUIRED`/`REJECTED`/`FLAGGED`) | after 8 |
| 10 | Physical-device validation and production enablement (checklist above) | after 9 |

## Final regression record (Task 7.5, resumed run)

| Suite | Result |
|---|---|
| Backend (real Auth+Firestore+Functions emulators) | 201/201 |
| Direct service/reliability/equivalence/perf suites | 35/35 |
| Firestore rules | 50/50 |
| Dart analyzer / `flutter test` / `tsc --noEmit` | clean / 674 passed / clean |
| Kotlin unit tests | 201 passed, 0 failed |
| AVD guard | 31/31 |
| Android (dedicated AVD, isolated Firebase): employee / auth / office | 12 / 17 / 17 passed (see first-run notes) |
| Monitoring `LOCATION_INSIDE` | 14 passed, 1 skipped; `background_missing` 1 passed, 14 skipped |
| Native auth / both cold-start proofs / delivery (15) / e2e (attempt 8) | passed |
| APK builds (production debug, emulator debug, production release 57.2 MB) | all succeeded; production uploads gate `false`; auth 25.0.0, common 23.0.0, functions 23.0.0 |

First-run failures (kept, not hidden):
- Employee suite, first run in resumed segment: failed at test 13-14 ("timed out waiting for duplicate ID error") as the AVD died (QEMU hanging-thread watchdog under host swap pressure). Passed 12/12 on a fresh AVD. Environmental; not proven code-independent.
- Auth/office first attempt: AVD lost (same cause); passed 17/17 each on rerun.
- Monitoring `LOCATION_INSIDE` first run: 3 failures (tests 11, 13, 14) because the simulated GPS fix was not set before the run (runner omission). Passed with the fix set.
- **Unresolved:** monitoring test 14 run *in isolation* (`--plain-name`) failed 4/4 (1 timeout, 3 "extra INITIAL_PRESENCE, gen=2 after app restart"). It passes inside the full suite. It is order-dependent and an app restart with the device inside the office creates a new registration generation and a new INITIAL_PRESENCE. Not diagnosed further; tracked as a limitation.
- Native ENTER/EXIT delivery by the emulator's geofencer remains unverified (physical device required).

## Task 7.5.1 — stability findings (monitoring test 14, restart behaviour, E2E repeatability)

**Root cause of the isolated test-14 failures: the test, not production.** The test's "restart" used `employeeDashboard()` → `loginViaUi()`, which signs out any restored session first. The new app instance therefore saw a *logout* (native `stopEmployeeMonitoring` ends the registration), and the following login started **generation 2**, whose initial location check legitimately recorded a new `INITIAL_PRESENCE` (inside the office). Evidence: diagnostics before/after the old restart `gen=1 → gen=2`, same office version/owner/`INSIDE`; with a true restart (new app, same persisted session) the same test shows `gen=1 → gen=1`, `events 1 → 1`.

Two further test races surfaced in the full suite and are explained by evidence:
- **Baseline taken too early (the 6→8 and 4→5 differences):** earlier tests leave emp1 events in the shared native database, so "an event exists" was true while this registration's initial check was still pending (`presence=UNKNOWN`). The check finished after the snapshot and was counted as a restart event. It was the registration's own late initial observation. The test now waits for `presence=INSIDE` plus a short settle before baselining.
- **Test 13 wording race:** the sync line polls native state every 10 s, and the test read the first text (`4 attendance records are being synchronized.`) instead of waiting for `will be retried`. The test now waits for the line.
- The very first isolated probe (one timeout, "emp1's queue to equal emp1's events") was not reproduced in 1 + 5 + 3 later runs; its cause is **unproven** (host under memory pressure at the time is a candidate, not a finding).

**Production code was not changed.** `MonitoringPolicy.decideStart` returns `Unchanged` for an identical registration, so a real restart keeps the generation, presence and queue; a new generation (owner/office change, or logout/login) correctly starts a new initial observation, classified `INITIAL_PRESENCE`/`INITIAL_LOCATION_CHECK` (never `BOUNDARY_TRANSITION`), which the calc engine treats as observed, not confirmed (`daily_attendance_calc` test "INITIAL_PRESENCE is not a verified physical arrival"). Generation fencing is covered by `OwnershipProcessorTest.delayedCallbacksOfAnObsoleteGenerationAreRejected`; unchanged start by `MonitoringPolicyTest.repeatedIdenticalStartDoesNotCreateANewGeneration`.

**Tests changed** (`integration_test/monitoring_emulator_test.dart`): new `restartKeepingSession` helper (real restart); test 14 uses it and baselines on resolved presence; new test **16** (three consecutive restarts keep generation/presence/events, inside and outside the office; logout/login = generation + 1 and only `INITIAL_LOCATION_CHECK/INITIAL_PRESENCE` events of the new generation); test 13 waits for the retry text; diagnostic `DIAG` lines.

**Results.** Test 14 alone, 5 consecutive deterministic runs (reseed + geo fix each): 5/5 passed. Test 16: inside passed, outside passed (0 events, gen unchanged). Full monitoring suite: first run after the test-16 addition **failed 3** (tests 13, 14 — the races above — and the framework-reported teardown line), after the two test fixes **15 passed, 1 skipped, 0 failed**; `PERM_SCENARIO=background_missing`: 1 passed, 15 skipped. Analyzer clean, Dart 674, Kotlin 201/0, emulator-configured debug APK built; `PRODUCTION_UPLOADS_ENABLED=false`. Backend suites were not rerun (no backend/calc code touched).

**E2E attempts 1–8 (from the Task 7.5 record, classified by available evidence):** application/test-related: 1 (Dart read of a missing own summary denied → real rules defect, fixed), 2 (first event was INITIAL_PRESENCE because the GPS moved before the initial check — test ordering); emulator-related: 3–6 (native ENTER/EXIT never delivered by the emulator geofencer across strategies → restructured, labelled); environmental: 7 (AVD clock 32 s behind caused KNOWN_INELIGIBLE/NEARBY flags → measured and waited; stale Functions code → isolated stack restart); 8 passed. Repeatability in 7.5.1: **3 consecutive runs passed** (reset + reseed + `pm clear` each). Every run reports `native-exit-probe observed:false`: native ENTER/EXIT remain **unverified**, nothing was injected to simulate them.
