# Daily attendance calculation engine (Task 7.4.2)

A **pure, deterministic, server-side TypeScript** function that turns validated attendance events into daily attendance summaries.
It lives in `functions/src/attendance/calc/` and has **no Firebase dependency, no clock, no I/O and no writes**. It is not wired to any
trigger, schedule or screen (Task 7.4.3 does that). Verified by 49 pure unit/property tests that need no emulator.

```
calc/types.ts                 contracts (input, output, errors)
calc/local_time.ts            IANA timezone → local date / day bounds (Intl; DST-aware)
calc/eligibility_timeline.ts  trusted eligibility input → state at an instant / segments
calc/flags.ts                 informational vs undermining validation flags
calc/engine.ts                normalization → grading → pairing state machine → per-date summaries
```

## Source audit (what exists today, exactly)

* **Stored event** (`attendance_events/{uuid}`): `employeeUid`, `officeId` (`main`), `officeConfigVersion`, `eventType` (`CHECK_IN`|`CHECK_OUT`), `detectedAt` (device time, **the time used here**), `receivedAt` (server), `latitude/longitude/accuracyMeters` (nullable), `source` (`GEOFENCE_TRANSITION`|`INITIAL_LOCATION_CHECK`|`BOOT_RECONCILIATION`), `classification` (`BOUNDARY_TRANSITION`|`INITIAL_PRESENCE`|`RECONCILIATION`), `validationStatus` (`ACCEPTED`|`FLAGGED`), `validationFlags`, `locationCheck` (`NOT_AVAILABLE`|`NOT_CHECKED`|`CONSISTENT`|`INCONSISTENT`|`UNRELIABLE`), `registrationGeneration`, `contentHash`, `ingestionSchema`.
* **Flags emitted by ingestion:** `CLOCK_AHEAD`, `LATE_DELIVERY`, `UNVERIFIED_OFFICE_VERSION`, `STALE_OFFICE_VERSION`, `LOW_ACCURACY`, `LOCATION_INCONSISTENT`, `UNVERIFIED_EMPLOYEE_ELIGIBILITY`, `ELIGIBILITY_TRANSITION_NEARBY`. Any flag except `LATE_DELIVERY` makes the status `FLAGGED`.
* **Existing `daily_attendance` model** (Dart + docs; server-write only, nothing writes it yet): `employeeUid, officeId, date, firstCheckIn?, lastCheckOut?, presenceSeconds, breakSeconds, checkInCount, checkOutCount, currentStatus (INSIDE|OUTSIDE|UNKNOWN), status (OPEN|INCOMPLETE|FINALIZED), updatedAt`. Rules: client read-only. Index: employeeUid+date.
* **Eligibility:** `employee_eligibility/{uid}` (+ `transitions`), effective **inclusive** from `effectiveAt`; provenance `PROVISIONED` (complete since creation) or `BASELINE` (verified only from the first transition).
* **No marker on an event says whether verified eligibility history existed when it was accepted.** An `ACCEPTED` event therefore does **not** prove eligibility. See "Historical eligibility".

## Contracts

`calculateDailyAttendance(input) → { calculationVersion, calculationAsOfMs, summaries[], intervals[], diagnostics }`.

Input: `employeeUid`, `officeId`, `timezone` (IANA, validated), `dates[]` (`YYYY-MM-DD`, unique, valid calendar dates), **`calculationAsOfMs`** (explicit; the engine never reads the clock), `events[]` (unordered, may include foreign/invalid/duplicate rows),
`eligibility` (trusted timeline, optional), `officeVersions` (geometry per `officeConfigVersion`, optional). Timestamps are integer ms, durations integer seconds (**floored per interval-per-date piece**, so a total can only be under-counted by sub-second remainders, never over-counted).
Input errors (`CalculationInputError`: `INVALID_AS_OF`, `INVALID_DATES`, `INVALID_TIMEZONE`, `INVALID_SCOPE`) are thrown; **event-level problems never throw**, they are excluded and reported in `diagnostics`.
Inputs are never mutated; the result is a pure function of the input (order-independent, retry-independent).

### Surrounding context Task 7.4.3 must load
For the requested dates, load **all of the employee's events from the most recent event before the earliest date's local start** (to know whether presence is carried over) **through the first event after the latest date's local end** (to close an overnight interval), and everything between; plus the employee's complete eligibility timeline and the office geometry for every `officeConfigVersion` appearing in those events. Without the prior event, a carried-over presence cannot be recognized; without the later one, an interval that ends the next morning appears open.

## Ordering, deduplication, as-of

* **Reconstruction uses `detectedAt`, never `receivedAt`.** Order: `(detectedAt, id)` — deterministic.
* **Duplicate UUIDs with identical content** are collapsed (the kept copy is chosen by a total order over its full content, so input order never matters) and counted (`duplicateEventCount`).
* **Same UUID, different content** (`EVENT_CONTENT_CONFLICT` territory): **every copy is excluded**, the id is listed in `diagnostics.conflictingEventIds`, and the day requires review.
* **Events after `calculationAsOf`** (`detectedAt > asOf`) are excluded and counted (`futureEventCount`, review). **Events received after `asOf`** (`receivedAt > asOf`) are excluded as "not yet received", so recalculating *as of* an earlier instant reproduces what was known then; recalculating later includes them. (`receivedAt` is used for nothing else.)
* **Equal timestamps.** Opposite types at the same instant are **ambiguous**: the true order cannot be inferred, so both are excluded from pairing, reported, and they **block pairing through them** (an open interval is abandoned as unmatched; no break may span them). Same type at the same instant: one deterministic representative (smallest id), the others are `repeated`.
* Invalid events (non-integer/≤0/NaN timestamps, unknown type, bad version, empty id) are excluded; events of another employee/office are ignored and counted — never mixed.

## Grading each event

`VERIFIED` = a real geofence boundary crossing (`GEOFENCE_TRANSITION` + `BOUNDARY_TRANSITION`), `ACCEPTED`, no undermining flag, location not `INCONSISTENT`/`UNRELIABLE`, eligibility `ACTIVE`.
`OBSERVED` = `INITIAL_PRESENCE` or `RECONCILIATION` (not a boundary crossing) otherwise clean. `UNVERIFIED` = anything else: flagged, an undermining flag, eligibility `UNKNOWN`, or an unknown source/classification/status (fail-safe). **Known-ineligible (`INACTIVE`) events are removed entirely** and contribute to nothing.

### Flag classification (not all flags are equal)
| Flag | Class | Meaning for attendance |
|---|---|---|
| `LATE_DELIVERY` | informational | offline delivery is normal; the event stays verified |
| `CLOCK_AHEAD` | undermining | the detection **time** is doubtful |
| `UNVERIFIED_OFFICE_VERSION`, `STALE_OFFICE_VERSION` | undermining | the office may not be the one that applied |
| `LOCATION_INCONSISTENT`, `LOW_ACCURACY` (and `locationCheck` INCONSISTENT/UNRELIABLE) | undermining | location evidence contradicts or cannot support it |
| `UNVERIFIED_EMPLOYEE_ELIGIBILITY`, `ELIGIBILITY_TRANSITION_NEARBY` | undermining | eligibility not established / uncertain near a transition |
| any unknown flag, or `FLAGGED` with no named flag | undermining | fail safe |

An undermining event is never bridged to make a confirmed interval: intervals touching it are `UNVERIFIED`.

## Historical employee eligibility (trusted input)

The engine takes `eligibility: { provenance, transitions[{effectiveAtMs, isActive}] }` — the employee's `employee_eligibility` chain converted by the aggregation layer. State at an instant `t`: the last transition with `effectiveAt ≤ t` (inclusive); before the first transition: `INACTIVE` if `PROVISIONED` (the account did not exist), **`UNKNOWN` if `BASELINE`**.
**This is how events accepted before history existed are recognized:** such an event was received before the baseline was recorded, so its `detectedAt` is earlier than the baseline's first `effectiveAt` → `UNKNOWN` → `UNVERIFIED` (never confirmed), whatever its `ACCEPTED` status says. If the timeline is absent or invalid, **every** event is `UNKNOWN`: nothing is ever confirmed (it is never fabricated; `diagnostics.eligibilityTimelineValid=false`).
Policy summary: `ACTIVE` → eligible; `INACTIVE` → excluded; `UNKNOWN` → unverified.

**Eligibility changes during presence.** Inactive time is never confirmed attendance and no check-out is invented:
* An interval's eligibility is split into segments. Time in `INACTIVE` segments → `ineligiblePresenceSeconds` (counted nowhere else); `UNKNOWN` segments → unverified; `ACTIVE` time **after** a gap → unverified too (no event inside that period establishes presence — reactivation does not imply the employee returned); only the contiguous `ACTIVE` part from the start can be confirmed. `eligibilityGapCount` + `ELIGIBILITY_GAP` review.
* An entry followed by a known-ineligible exit stays **open**, bounded by the eligibility boundary (`openPresence.endsAtEligibilityMs`), and presence is reported `UNKNOWN` afterwards.
* A break straddling any non-active segment is never confirmed.

## Presence and break pairing

A state machine over the ordered usable events, per employee+office:

* `CHECK_IN` (no open entry) starts an interval; if a matched `CHECK_OUT` precedes it, the outside time between them is a **break candidate**.
* `CHECK_OUT` closes the open entry if **compatible**; the interval's tier is the **minimum grade of its two ends** (`CONFIRMED` needs both `VERIFIED`).
* **Repeated CHECK_IN** (conservative policy, Case C): the earlier entry is **not bridged**; it is reported unmatched and the interval starts at the **later** entry, so no overlap and no unproven time. `firstCheckIn` is still the earliest verified arrival event.
* **CHECK_OUT without an entry**, or a second consecutive exit: unmatched; it starts **no** break (the outside time after an uncorroborated exit is not trusted) and resets the break start.
* A **break** counts only when both ends are `VERIFIED`, compatible, and the whole outside interval is `ACTIVE`; otherwise it is `unconfirmedOutsideSeconds`. Time before the first arrival, after the latest departure without a later arrival, and unknown/ambiguous time is never a break; per date, only the part inside that date's attendance window counts (next section). No assumption that an outside interval is a lunch break.
* **Compatibility:** events pair only if their `officeConfigVersion` is equal, or both versions are present in `officeVersions` with **identical geometry** (a version bump from a name edit is fine; a moved/resized office is never bridged). Unknown geometry ⇒ not bridged. Mismatched events become unmatched; nothing is invented.
* **Open intervals** (as of `calculationAsOf`): `openPresence` / `openOutside` report the elapsed time **separately**; they are never part of confirmed presence or breaks.

## Outside time per date: the attendance window (calculationVersion 2)

Outside time is **only** time between attendance of the same local date. Calculation version 1 clipped every completed outside interval to every date it touched, so a check-out at 17:36 followed by a check-in at 07:57 the next morning produced 23 028 s of "break" on the first date and 28 637 s on the second. Version 2 fixes this:

* For each date `D = [ds, de)` the **attendance window** `W(D)` runs from the earliest start to the latest end of the **presence** intervals (any tier, completed) that overlap `D`, clipped to `D`; an **open presence** extends to `min(calculationAsOf, de)`. Presence carried into `D` from the previous date starts the window at `00:00` (`ds`). No presence overlapping `D` and no open presence ⇒ `W(D)` is empty.
* `confirmedBreakSeconds` and `unconfirmedOutsideSeconds` of `D` are the overlap of each completed **outside** interval (check-out → next check-in) with `W(D)`. The existing tier rules are unchanged (a break needs `VERIFIED` ends and no eligibility gap, otherwise it is unconfirmed outside).
* Consequences: nothing before the first check-in of the date, nothing after the last check-out, never `24 h − office time`; right after the first check-in completed outside is `0`; a single visit has `0`; no attendance ⇒ `0`.
* `touches` (what makes a date "recorded") is set by presence only (completed or open), never by an outside-only overlap. A date that only has an outside gap is not a recorded day (`NO_RECORDED_EVENTS`); events dated on it still make it recorded as before.
* `openOutside` (since the last completed check-out) is unchanged: reported separately and provisional, never added to completed totals.
* Edge cases. (1) A break that **spans midnight** (e.g. out 22:00, in 01:00) lies after the window of the first date and before the window of the second: it counts on **neither** date (by rule). (2) A **legitimate overnight session** (in 22:00 → out 06:00 next day) is presence: split across both dates, the second date's window starts at 00:00, outside is `0`. (3) Night shift with a break inside one date (in 22:00, out 02:00, in 02:30, out 06:00): the break `02:00–02:30` lies inside the second date's window (00:00–06:00) ⇒ 1 800 s. (4) Unordered/duplicate input, repeated/missing transitions: the pairing (and review reasons such as `REPEATED_TRANSITIONS`) is untouched; only the per-date allocation changed.
* Affected dates need no change: a change at `t` only alters intervals between the previous considered event and the resynchronizing `CHECK_IN`; every date whose window or intervals can change overlaps that range (see `attendance_aggregation.md`).
* `CALCULATION_VERSION` was bumped `1 → 2`; stored v1 summaries are stale and are corrected by `functions/scripts/recalculate_daily_attendance.js` (see `attendance_aggregation.md`). The business-level spec is `attendance_business_rules.md`.

## INITIAL_PRESENCE and reconciliation

`INITIAL_PRESENCE` (initial location check) and `RECONCILIATION` (boot) are **not** verified physical crossings. They are `OBSERVED`: an interval that starts or ends with one is `observedPresenceSeconds`, **never** `confirmedPresenceSeconds`; they are not `firstCheckIn`/`latestCheckOut` (those require a verified boundary crossing) but do set `firstObservedPresenceMs`. Observed time is not a review reason by itself; confirmed attendance requires boundary evidence.

## Overnight and time zones

Local dates use the office IANA zone (`Asia/Kolkata` today; DST zones also work: 23/25-hour days are tested). Each completed interval is clipped to every local day it covers; durations never exceed the day's own length. **No synthetic midnight events.** For a date, presence that began earlier is shown as `carriedOverPresence` / `carriedOverConfirmedSeconds` and is **not** a new arrival (not in `firstCheckIn`/`checkInCount`). Month, year and leap-day boundaries are covered by tests. A single timezone applies per calculation (the zone in force for the date, supplied by the caller).

## Summary schema (`DailyAttendanceSummary`)

Identity (`employeeUid, officeId, date, timezone`), `calculationVersion` (=2), `calculationAsOfMs`, day bounds/length; `firstCheckInMs`, `latestCheckOutMs` (provisional while ongoing), `firstObservedPresenceMs`;
`confirmedPresenceSeconds`, `observedPresenceSeconds`, `unverifiedPresenceSeconds`, `ineligiblePresenceSeconds`, `carriedOverConfirmedSeconds`, `carriedOverPresence`; `confirmedBreakSeconds`, `unconfirmedOutsideSeconds`;
counts: `checkIn/checkOut` (usable events), `verifiedCheckIn/CheckOut`, `initialPresence`, `flagged`, `eligibilityUnverified`, `ineligible`, `ambiguous`, `repeatedCheckIn/CheckOut`, `unmatchedCheckIn/CheckOut`, `duplicate`, `conflicting`, `future`, `eligibilityGap`;
`presence { state INSIDE|OUTSIDE|UNKNOWN, basis, atMs }`, `openPresence`, `openOutside`, `dayClosed`, `status`, `reviewRequired`, `reviewReasons[]` (sorted codes), and `compat`.

**Compatibility with the existing `daily_attendance`.** `compat` carries exactly `firstCheckIn, lastCheckOut, presenceSeconds (=confirmed), breakSeconds (=confirmed), checkInCount, checkOutCount, currentStatus, status`. `status` is only `OPEN` or `INCOMPLETE`: **the engine never produces `FINALIZED`** (a closed day can still change with delayed events; finalization is a policy for 7.4.3).
**Proposed extensions (documented, nothing written):** add `observedPresenceSeconds, unverifiedPresenceSeconds, carriedOverConfirmedSeconds, unconfirmedOutsideSeconds, reviewReasons, reviewRequired, calculationVersion, calculationAsOf, openPresenceSince, summaryStatus` to the document; keep the existing fields as the compat mapping. Client reads stay read-only; no rules change needed beyond the existing ones; existing indexes suffice.

## Status semantics

`presence.state` (INSIDE / OUTSIDE / UNKNOWN, with `basis`) gives *currently inside / currently outside / unknown presence* (for the day containing `asOf`; for a closed day it is the state at the end of the day). `status`, by precedence:
1. `NO_RECORDED_EVENTS` — nothing touches the date (**never "absent"**; also nothing carried over). No shift/lateness/overtime/payroll/leave/holiday logic exists.
2. `REVIEW_REQUIRED` — any of: `FLAGGED_EVENTS`, `ELIGIBILITY_UNVERIFIED`, `KNOWN_INELIGIBLE_EVENTS`, `AMBIGUOUS_TIMESTAMPS`, `REPEATED_TRANSITIONS`, `CONFLICTING_EVENT_CONTENT`, `FUTURE_EVENTS`, `ELIGIBILITY_GAP`, `UNVERIFIED_PRESENCE`, `INELIGIBLE_PRESENCE_TIME`, `UNCONFIRMED_OUTSIDE_TIME`.
3. `INCOMPLETE` — the day is closed but an entry or exit is unmatched.
4. `PROVISIONAL` — the day is ongoing, or presence is still open.
5. `COMPLETED_OBSERVED` — closed, fully paired, nothing to review (still not "final").

## Examples (all covered by tests)
* **A** 09:00/11:00/11:20/13:00/14:00/16:00/16:10/18:00 → first 09:00, latest 18:00, presence **27 000 s**, breaks **5 400 s**, 4 in / 4 out, `COMPLETED_OBSERVED`.
* **B** 09:00 in, 12:00 out, 13:00 in, as of 15:00 → presence **10 800**, breaks **3 600**, open since 13:00 (**7 200 s** shown separately), INSIDE, `PROVISIONAL`.
* **C** 09:00 in, 09:05 in, 18:00 out → one interval 09:05–18:00 = **32 100 s**, repeated check-in reported, `REVIEW_REQUIRED`.
* **D** 23:00 (day 1) → 02:00 (day 2) → **3 600** and **7 200**, day 2 `carriedOverPresence`, no day-2 arrival, no synthetic events.
* **E** no events → `NO_RECORDED_EVENTS`, UNKNOWN presence, no absence.

## Limitations
One timezone per calculation; durations floored to seconds; the engine trusts the structure of `eligibility`/`officeVersions` it is given (invalid timelines are treated as absent); it does not read or write storage; a `RECONCILIATION` exit is only observed-grade; reactivated employees get no presence until a new verified event.

## Requirements for Task 7.4.3 (aggregation layer)
Load the context window above, the full eligibility timeline and office geometry; pass an explicit `calculationAsOf` (never let the engine read a clock); recalculate the affected local dates when an event arrives, an eligibility transition occurs, or an office version changes (a late event can change **earlier** dates); make writes idempotent keyed by `{uid}_{date}` and ordered by `calculationVersion`/`calculationAsOf` so an older recalculation cannot overwrite a newer one; decide finalization/reopen policy (the engine never emits `FINALIZED`); write only through trusted functions (clients stay read-only); add the proposed fields in one schema change; keep admin/employee read rules; test against the real emulators.
