# Automatic attendance aggregation (Task 7.4.3)

Connects the pure calculation engine (`attendance/calc/`, Task 7.4.2, **unchanged**) to Firestore: a trusted event that is committed to
`attendance_events` automatically produces/updates `daily_attendance/{uid}_{date}`. Code: `functions/src/attendance/aggregation/`
(`logic.ts` pure helpers, `service.ts` Firestore access, `triggers.ts` Cloud Functions entry points).

## Source audit and contract resolutions

* **Engine contract** (`CalculationInput/Result`) takes events, an eligibility timeline, office geometry per version and an explicit `calculationAsOfMs`. The aggregator supplies each from Firestore: events from `attendance_events`, the timeline from `employee_eligibility` (`loadChain`; missing/inconsistent ⇒ no timeline ⇒ nothing is confirmed), geometry from `office_history`, the zone from `office/main` (fallback `Asia/Kolkata`), `calculationAsOfMs` = the processing instant (never read inside the engine).
* **Ingestion** commits and acknowledges an event in its own callable. Nothing in ingestion imports aggregation (asserted by a test that reads the sources).
* **`daily_attendance` mismatch resolved:** the existing contract (`firstCheckIn, lastCheckOut, presenceSeconds, breakSeconds, checkInCount, checkOutCount, currentStatus, status, updatedAt`) is kept and fed from the engine's `compat` block (`status` is only `OPEN`/`INCOMPLETE`, never `FINALIZED`); everything else is **additive and optional**, so the Dart model and any older document still parse.
* **Indexes** needed by the new queries were missing: added `attendance_events (employeeUid ↑, detectedAt ↑)` (forward reads; the existing one is ↓) and `daily_attendance (dayClosed ↑, dayEnd ↑)` (day-closure sweep).

## Trigger architecture

| Function | Source | Purpose |
|---|---|---|
| `aggregateOnAttendanceEvent` | `onDocumentCreated attendance_events/{id}` | enqueue the event's detection time, then process the employee |
| `aggregateOnEligibilityTransition` | `onDocumentCreated employee_eligibility/{uid}/transitions/{v}` | re-evaluate around a status change (the first/provisioning transition is skipped: it cannot change any existing summary) |
| `reconcileAggregation` | `onSchedule every 5 minutes` | durable recovery + day-closure sweep (needs Cloud Scheduler: see prerequisites; **not deployed**) |
| `reconcileAggregationEmulator` | `onRequest` POST | emulator-only manual reconciliation (404 outside the emulator / for non-POST) |

* **No recursion:** the triggers listen only to the immutable sources, only to creations. Nothing listens to `daily_attendance`, `aggregation_work` or `aggregation_runs`, so a summary write cannot trigger itself (asserted by a test over the trigger registrations).
* **Ingestion independence:** the handlers run after the event is committed and acknowledged, never throw (a failure is recorded durably, with a sanitized code and backoff, then retried by reconciliation — no Cloud Functions retry storm), and an aggregation failure can neither lose nor delay an event. Verified with the REAL ingestion callable while aggregation is genuinely failing.

## Durable work record and fencing (`aggregation_work/{uid}`, server-only)

`generation` (a counter, +1 per enqueue, observability only), `epoch` (the **fencing token**, +1 per claim), `dirtyTimes{ms→token}`, `dirtyDates{date→token}` (each marker carries a **unique token** of the write that set it), `leaseOwner/leaseUntil`, `nextAttemptAt`, `attempts`, `lastErrorCode`, `lastSuccessAt`, `overflow`, `rescanNext`.

1. **enqueue** (after the source is committed): a **blind, commutative write** (`set … merge`, `generation: increment(1)`, the detection time marked with a fresh token, `nextAttemptAt = now`) — no read, no transaction. (An earlier read-modify-write version made 44 of 50 concurrent enqueues abort; see the closure document.)
2. **claim** (transaction): needs pending markers and no live lease; `epoch++`, takes a lease, `nextAttemptAt = leaseUntil` (so a worker that dies is found by reconciliation when its lease lapses — the lease **is** the watchdog), and **snapshots the markers with their tokens**.
3. **expand**: converts the dirty times into the affected local dates (below), durably, under the fence. Times within 36 h share one expansion (the union of their ranges is exactly `[start(first) .. end(last)]`, because the previous event and the first later `CHECK_IN` are monotone in `t`), so a 50-event backlog costs two expansions, not fifty.
4. **chunks** (≤ 7 consecutive dates, ≤ 4 chunks per run): load context → run the engine → one **commit transaction** that (a) verifies this worker still holds the newest epoch and an unexpired lease, (b) refuses to overwrite any summary written under a newer epoch, (c) writes only summaries whose *material* content changed, and (d) clears only markers **whose token is unchanged** since the claim/expansion; a date that could only be marked `INCOMPLETE_CONTEXT` keeps its marker so it is retried.
5. **finish**: releases the lease; pending markers ⇒ `nextAttemptAt = now`, otherwise `null`; failure ⇒ error code + exponential backoff (30 s → 1 h cap).

**Guarantees (all tested):** duplicate/retried triggers never double-count (summaries are recomputed, never accumulated, and unchanged results are not rewritten); at most one worker per employee runs; a stale worker (lost lease) cannot commit — its attempt fails with `LEASE_LOST` and cannot touch the newer worker's bookkeeping; events that arrive during a calculation leave newer markers (a marker set after the claim — even for the same date — carries a different token and survives; this needs no ordering between writers, which is what allows the blind enqueue), so another calculation always follows; `calculationAsOf` is **not** relied upon for ordering, only the epoch/generation fence is.

## Affected dates and context loading (derived from the pairing algorithm)

The engine's state after any `CHECK_IN` is canonical (`open = that entry, lastOut = null`), regardless of history. Therefore:

* **Affected dates of a change at instant `t`:** from the previous *considered* event up to the first considered `CHECK_IN` strictly **after** `t` (the resynchronization point). With no later `CHECK_IN` the interval stays open only if the last event is a `CHECK_IN`, then every date through today carries it; otherwise through the last event's date. The range is also extended to the **latest existing summary that still carries an open interval**, because a change that resolves that interval makes those later days stale. "Considered" is *exactly* the engine's admission rule (valid structure, right office, not future / not yet received, not known-ineligible unless ingestion flagged it as near an eligibility transition). This covers late/out-of-order events, overnight intervals, repeated/ambiguous transitions and missing entries/exits.
* **Context for the dates [a..b]:** *back* — every event from the last considered `CHECK_IN` before `a`'s start (none older can matter; none ⇒ nothing older is needed); *the dates in full*; *forward* — the first considered event after `b`'s end plus its same-instant group (it resolves an open interval or a pending break). It is **not** "one event before and one after". Known-ineligible events are skipped when searching (the engine drops them too).
* **Proven equivalent:** a randomized test computes every date from this bounded context and compares it, field by field, with a full-history calculation (26 events × 4 dates × 6 seeds). A test also shows that recalculating one late date reads a small neighbourhood (<120 events) of a 288-event history.
* **Bounds:** walks use pages of 8 (≤ 500 events); the window ≤ 2000 events; dirty markers ≤ 500. **Beyond a limit nothing is truncated:** the date's summary is written as an explicit `INCOMPLETE_CONTEXT` document (all totals zero, `reviewRequired`, reason `AGGREGATION_CONTEXT_LIMIT`, `status INCOMPLETE`), the work record keeps `lastErrorCode = CONTEXT_LIMIT`, and a later successful run replaces it. Marker overflow ⇒ `DIRTY_OVERFLOW` (operator action).

## Outside-time fix, versioning and recalculation (calculationVersion 2)

* **Rule.** Per date, `breakSeconds`/`unconfirmedOutsideSeconds` are the outside intervals clipped to the date's attendance window (first to last presence of that date; open presence to `min(asOf, dayEnd)`; carried-over presence starts at 00:00). A gap that spans midnight counts on neither date. Full rule and edge cases: `daily_attendance_calculation.md`, `attendance_business_rules.md`.
* **Affected dates re-audited, no change needed.** A summary of date `D` depends on presence intervals overlapping `D` and outside intervals overlapping `D`'s window. An event at `t` can only change intervals between the previous considered event and the first later `CHECK_IN`, which is exactly the recalculated range; any date whose window changes overlaps that range. The outside gap no longer attaches to dates without presence, so nothing outside the range depends on it. Covered by a direct test (late visit for an earlier date).
* **Version.** `CALCULATION_VERSION = 2` (`calc/types.ts`), stored as `calculationVersion` on every summary and part of `materialOf`, so any recalculation of a v1 summary rewrites it. Nothing recalculates untouched old summaries by itself (the trigger only recomputes affected dates; reconciliation only drains dirty work), hence the tool below.
* **Recalculation tool** `functions/scripts/recalculate_daily_attendance.js` (logic in `src/scripts/recalculate_daily_attendance.ts`; same engine and context loader as the triggers). Dry-run by default (prints old vs new presence/break/unconfirmed outside, review reasons, status per employee/date; writes nothing). `--apply` needs `--project <id>` and, outside the local emulator, `--allow-projects <list>` containing it (given by the owner at run time; no default project; refuses a demo project without the emulator and an emulator with a non-demo project; refuses credentials in an emulator run; refuses a project that differs from `GCLOUD_PROJECT`). It rewrites only `daily_attendance` documents whose `calculationVersion` is missing or < 2 and whose material content changes, inside a transaction that re-checks the document (a live worker's newer write wins), keeps the existing `calcEpoch`/`sourceGeneration`, never writes events or work documents, and is bounded (`--page-size`, `--max-docs`, `--uid`, `--from/--to`) and resumable (`--start-after <docId>`; a rewritten document is no longer stale, so a re-run is a no-op). Proven on the isolated emulator in `test/recalculate_daily_attendance.test.ts`.

## Summary schema (`daily_attendance/{uid}_{date}`)

Existing (unchanged meaning): `employeeUid, officeId, date, firstCheckIn, lastCheckOut, presenceSeconds (=confirmed), breakSeconds (=confirmed), checkInCount, checkOutCount, currentStatus, status (OPEN|INCOMPLETE), updatedAt (server timestamp)`.
Additive: `timezone, calculationVersion, calculationAsOf (Timestamp), calculationStatus (COMPLETE|INCOMPLETE_CONTEXT), summaryStatus (NO_RECORDED_EVENTS|REVIEW_REQUIRED|INCOMPLETE|PROVISIONAL|COMPLETED_OBSERVED), reviewRequired, reviewReasons[], dayStart, dayEnd, dayClosed, firstObservedPresence, observedPresenceSeconds, unverifiedPresenceSeconds, ineligiblePresenceSeconds, carriedOverConfirmedSeconds, carriedOverPresence, unconfirmedOutsideSeconds, presenceBasis, openPresence{since, elapsedSecondsAsOf, basis, carriedOver, startEventId, endsAtEligibility}, openOutside{since, elapsedSecondsAsOf, startEventId}, quality{…counts…}, calcEpoch, sourceGeneration`.
Durations are integer seconds; instants are Firestore `Timestamp`s. A date with nothing recorded and nothing touching it is **not created** (never a document that says "nothing happened", never an absence). The Dart `DailyAttendance` model reads all additions as optional and rejects present-but-malformed values.

## Day closure and open intervals

The engine's status semantics are kept; `FINALIZED` is never written (late events can still arrive, up to the ingestion age limit). A day summary computed during the day says `dayClosed=false/PROVISIONAL`; because no event arrives at midnight, the reconciliation **day-closure sweep** (`dayClosed == false && dayEnd <= now`, bounded to 20 per run) re-queues such days once so they become `COMPLETED_OBSERVED`/`INCOMPLETE`/`REVIEW_REQUIRED`. Delayed events reopen/correct earlier dates through the normal path. **Open intervals are stored as their start** (`openPresence.since`) plus a snapshot `elapsedSecondsAsOf`; **elapsed time is never rewritten as time passes** (material comparison ignores the snapshot, tested): a dashboard should compute a clearly labelled *provisional* elapsed duration from `since`. No shift, payroll or absence rules exist.

## Reconciliation

`reconcile()` (bounded, one run at a time via `aggregation_runs/reconcile` lock): processes employees whose `nextAttemptAt` has passed (failed runs after backoff, pending work, and workers that died — their lease lapsed), then enqueues ended-but-not-closed days, processing at most 20 + 20 employees. Everything left over stays durable (markers + `nextAttemptAt`). Tests: a failed attempt is retried only after its backoff; seeded state of a terminated worker is ignored while its lease is valid and reclaimed (new epoch) afterwards; overlapping runs are refused.

## Security

`daily_attendance`: employees read only their own (and only while active), administrators read any, **no client create/update/delete** (rules tests 42). `aggregation_work` and `aggregation_runs`: no client access at all (rules test 43). Logs contain only a sanitized code, the source, counts and a **hashed** employee id — never coordinates, tokens, event ids or raw uids (asserted by a source test). `reconcileAggregationEmulator` refuses outside the emulator.

## Cost and scaling (no prices invented)

Representative day: one employee, 4 visits = 8 events, all online. Per event the trigger does roughly: 1 invocation; ~6–7 small transactions' writes on the work record and summaries (enqueue, claim, expand, commit, finish ≈ 5 work-document writes + 1–2 summary writes) and about 50–70 reads (work record ×5, eligibility head+transitions, office zone/history, the bounded back/forward walks of ≤ 8 documents each, the window of that day's events, the day's summary documents). So ≈ **8 invocations, ≈ 40–55 writes and ≈ 400–550 reads per employee-day**, plus ≈ 1–2 reconciliation reads per day-closure and ≈ 288 scheduler invocations per day (every 5 minutes, independent of employee count). These are order-of-magnitude estimates from the code, not measurements.
Risks: a device that delivers a batch of 50 events triggers 50 invocations that contend on one work document (most return `lease_held` after one read; Firestore sustained writes to a single document are limited, so enqueue transactions retry); employees with a long-open interval re-evaluate every date through today when a related event arrives (bounded by the 500-date cap); `maxInstances: 10` caps parallelism; recalculating a late event costs reads proportional to the days between the surrounding events. Mitigations in place: material-change comparison (no redundant summary writes), small walk pages, chunking, per-employee lease, bounded reconciliation.

## Production prerequisites (nothing was deployed)

Cloud Functions deployed for `asia-south1` with Firestore triggers (Eventarc) enabled; **Cloud Scheduler + a billing-enabled (Blaze) project** for `reconcileAggregation`; deploy `firestore.rules` and the **two new composite indexes** *before* the functions (queries fail without them); run the one-time eligibility and office-history migrations first (otherwise aggregation sees no eligibility and confirms nothing); App Check/Play Integrity and `PRODUCTION_UPLOADS_ENABLED` are separate approvals; monitor the `aggregation_work` records with `lastErrorCode != null`.

## Testing honesty

* **Real integration (Functions + Firestore + Auth emulators, `aggregation_triggers.test.ts`, 9 tests):** the actual Firestore triggers fire from events committed in Firestore and from the real ingestion callable; eligibility changes come from the real `setEmployeeActive` function; one failure is a genuine stored condition (`overflow`) recovered through the emulator reconciliation endpoint. No service call, no injected failure.
* **Direct invocation (`aggregation_direct.spec.ts`, 22 tests, run without the Functions emulator so the real triggers cannot race the interleavings, `npm run test:direct`):** uses an injected clock, a failpoint that throws at a named step, hooks that pause a worker, and a *seeded* work record that represents what a terminated worker leaves behind. These simulate the effect of a slow/crashed worker; they are **not** real infrastructure outages.
* **Pure:** 11 logic/structure tests.

## Requirements for Task 7.5

Read `daily_attendance` only (never recompute client-side): honour `calculationStatus` (hide/flag `INCOMPLETE_CONTEXT`), `summaryStatus`/`reviewReasons`, `dayClosed` as of `calculationAsOf`; compute a labelled provisional elapsed time from `openPresence.since`; show confirmed, observed and unverified durations separately; never present `NO_RECORDED_EVENTS` as absence; use the existing (employeeUid, date) and (date, employeeUid) indexes; paginate admin overviews.


## Task 7.5 additions

* **Reliability fix:** an enqueue failure is rethrown (`retry: true` on the document triggers; a small bounded jittered retry first). Previously it was swallowed and a committed event had no durable pending work.
* **`backfillEvents`** (`aggregation_runs/backfill`, durable `(receivedAt, id)` cursor, bounded, leased, idempotent): catches up events that predate aggregation or whose delivery was lost. Never writes events, creates no duplicate summaries, respects eligibility/office history exactly like the live path. Emulator-only HTTP entry `aggregationToolsEmulator` (`{op:'backfill'}`); not a deployed production function.
* **`rescanEmployee`**: the explicit recovery for `DIRTY_OVERFLOW` (range beyond 500 dates). It re-marks the range in windows, clears the overflow flag and stuck time markers, and records `rescanNext` until the range is complete. While an employee is in `DIRTY_OVERFLOW` **no zero summary is published**.
* **Incomplete context** keeps its dates dirty: recovery is automatic once the context fits (or the limit is raised), with backoff capped at 1 h. A reader must treat `calculationStatus == INCOMPLETE_CONTEXT` as "unknown", never as zero attendance (`dashboard_read_contract.md`).
* **Open-outside is not a recorded day.** Being known-outside since an earlier departure no longer creates a summary for each following day.
* **Rules:** `daily_attendance` `get` is allowed for ids starting with the caller's own uid so a missing own summary answers not-found.
* **Measured** costs and the contention fix: `attendance_engine_closure.md` §6.
