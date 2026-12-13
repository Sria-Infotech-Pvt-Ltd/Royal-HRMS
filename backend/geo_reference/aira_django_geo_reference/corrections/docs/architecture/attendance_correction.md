# Attendance review and correction (Task 14)

Status: contract and design. Implementation: `functions/src/corrections/**` (backend) and
`lib/features/attendance/**` (Flutter). Nothing here is deployed until the owner approves.

## 1. Principles

- `attendance_events` stays immutable. Corrections are separate, append-only records.
- The backend engine is the only authoritative calculator. Flutter never computes corrected totals; it only displays
  engine output (summary fields and preview results).
- Every administrator action is a server-validated callable. Rules deny all client writes.
- An administrator-created or administrator-adjusted event is never presented as a geofence transition and never
  upgrades device evidence. It has its own evidence tier, `ADMIN`.
- Acknowledging a review never changes events or durations and never makes anything verified.

## 2. Data model

### 2.1 `attendance_corrections/{correctionId}` (append-only, admin-read, no client writes)

| Field | Notes |
|---|---|
| `employeeUid`, `officeId` ('main') | |
| `action` | `ADD_EVENT` \| `CORRECT_TIME` \| `EXCLUDE_EVENT` \| `ACKNOWLEDGE` \| `REVERSE` |
| `primaryDate` | `YYYY-MM-DD` office-timezone date the administrator reviewed |
| `dateKeys` | every date whose summary can change (old and new dates of a time correction) |
| `targetEventId` | `CORRECT_TIME` / `EXCLUDE_EVENT`: an original event id, or `corr:<correctionId>` for an admin-added event |
| `targetCorrectionId` | `REVERSE` only |
| `eventType` | `ADD_EVENT`: `CHECK_IN` \| `CHECK_OUT` |
| `effectiveAt` | Timestamp. `ADD_EVENT` / `CORRECT_TIME`: the explicitly provided time |
| `original` | `CORRECT_TIME` / `EXCLUDE_EVENT`: `{type, detectedAt, grade}` of the target as it was effective |
| `reason` | mandatory, 3-300 characters |
| `adminUid`, `adminName` | name is a snapshot |
| `createdAt` | server timestamp |
| `calculationVersion`, `correctionModel` (1), `basisRevision` | the revision the administrator confirmed |
| `requestId` | idempotency key (16-64 chars `[A-Za-z0-9_-]`) |

No passwords, tokens, keys or enrollment data are ever stored.

Supporting server-only documents (all client access denied):
- `attendance_correction_requests/{requestId}`: `{payloadHash, correctionId, createdAt}`. Same id + same payload returns
  the original result (`alreadyApplied: true`); same id + different payload is `REQUEST_ID_REUSED`.
- `attendance_correction_reversals/{targetCorrectionId}`: created inside the reversal transaction; its existence makes a
  second reversal impossible (`ALREADY_REVERSED`).
- `attendance_reviews/{uid}_{date}`: current review pointer `{acknowledgedDigest, acknowledgedBy, acknowledgedAt,
  acknowledgementId, lastReason}`. Mutable server state; the audit trail is the `ACKNOWLEDGE` records.

An admin-added event has the effective id `corr:<correctionId>`.

### 2.2 Additive `daily_attendance` fields (old documents remain valid; all optional)

- `correctionModel` (1) and `correctionRevision` (number of effective, unreversed time-affecting corrections applied to
  the date; 0 or absent when none).
- `adminCorrectedPresenceSeconds`, `adminCorrectedBreakSeconds`.
- `reviewState`: `NONE` \| `OPEN` \| `ACKNOWLEDGED` \| `RESOLVED` \| `REOPENED`.
- `reviewEvidenceDigest`: digest of the effective event ids and review reasons the state was computed against.
- `corrections`: up to 20 employee-safe entries `{id, action, effectiveAtMs, originalAtMs, reason, createdAtMs,
  reversed}` (no admin uid, no internal metadata). Employees already read their own summary, so the employee-visible
  correction information needs no new rule.

## 3. Effective event calculation

Applied before the existing engine runs, for one employee over the loaded context:

1. Start from the original events (unchanged).
2. Drop every event with an unreversed `EXCLUDE_EVENT`.
3. Replace `detectedAt` of every event with an unreversed `CORRECT_TIME` by the corrected time. If a corrected event is
   admin-added, the same rule applies to its effective time.
4. Add every unreversed `ADD_EVENT` as a synthetic event: source `ADMIN_CORRECTION`, classification
   `ADMIN_CORRECTION`, evidence grade `ADMIN`.
5. Sort and run the existing version 2 pairing, windowing and rounding, unchanged.

Evidence tiers: an interval with at least one admin-added or admin-time-corrected endpoint is tier `ADMIN`
(`min` of tiers never promotes it). Presence in tier `ADMIN` is reported in `adminCorrectedPresenceSeconds` and is NOT
added to the verified `presenceSeconds`; completed outside time with an `ADMIN` endpoint is eligible break time and is
reported in `adminCorrectedBreakSeconds` in addition to `confirmedBreakSeconds` accounting. The effective total office
time shown to users is verified + observed + admin-corrected, with the admin-corrected portion always labelled. A time
correction preserves the original grade information in the correction record (`original.grade`).

`CALCULATION_VERSION` stays 2: a date with no corrections produces byte-identical output, so no historical migration is
needed. Corrected dates carry `correctionModel: 1`.

Business rules preserved: no outside time before the first interval or after the last checkout, no overnight gap as a
break, nothing recorded is not 24 hours outside, historical timezone and office history, eligibility checks, nearest-minute
display rounding.

## 4. Review lifecycle (separate from evidence quality)

`reviewState` is computed during aggregation from the engine result and `attendance_reviews`:
- no review reasons and no earlier review: `NONE`; no review reasons after an earlier review or correction: `RESOLVED`;
- review reasons present and the acknowledgement digest equals the current `reviewEvidenceDigest`: `ACKNOWLEDGED`;
- review reasons present and an earlier acknowledgement digest differs (late event, correction): `REOPENED`;
- review reasons present, never acknowledged: `OPEN`.

`reviewRequired` and `reviewReasons` keep describing the evidence and never disappear on acknowledgement. A correction
resolves only the reasons that are actually gone; the remaining ones stay listed. A late-arriving or offline-uploaded
event changes the digest and reopens an acknowledged review through the normal aggregation trigger.

## 5. Callables (region asia-south1, admin only, `requireActiveAdmin` on the server)

All inputs use strict key validation. Errors are `HttpsError(code, message, {reason})`.

- `previewAttendanceCorrection(payload)` with
  `{employeeUid, date, action, eventType?, effectiveAtMs?, targetEventId?, targetCorrectionId?, reason}`
  (`action` may also be `ACKNOWLEDGE` or `REVERSE`). Returns
  `{basisRevision, affectedDates, original: {byDate}, proposed: {byDate}, originalTimeline, proposedTimeline,
  remainingReviewReasons: {date: [codes]}, warnings: [{code, message}]}`. It runs the real engine in memory and writes
  nothing. `byDate[date]` is the summary view
  `{status, reviewRequired, reviewReasons, reviewState, firstCheckInMs, latestCheckOutMs, presenceSeconds,
  observedPresenceSeconds, unverifiedPresenceSeconds, adminCorrectedPresenceSeconds, confirmedBreakSeconds,
  adminCorrectedBreakSeconds, unconfirmedOutsideSeconds}`. Timeline item:
  `{id, type, atMs, effectiveAtMs?, origin: AUTOMATIC|ADMIN_ADDED, state: EFFECTIVE|EXCLUDED|TIME_CORRECTED,
  grade: VERIFIED|OBSERVED|UNVERIFIED|ADMIN}`.
- `applyAttendanceCorrection({payload, basisRevision, requestId})` for `ADD_EVENT`, `CORRECT_TIME`, `EXCLUDE_EVENT`.
- `acknowledgeAttendanceReview({employeeUid, date, reason, basisRevision, requestId})`.
- `reverseAttendanceCorrection({correctionId, reason, basisRevision, requestId})`.
  Apply-style results: `{correctionId, affectedDates, alreadyApplied, summaries: {date: summaryView}}`.

`basisRevision` is a SHA-256 (first 32 hex characters) over the canonical list of the employee's event ids with their
detected times and validation state, plus the ids and statuses of all corrections touching the affected dates. The apply
path recomputes it inside the transaction; a mismatch is `failed-precondition` / `STALE_PREVIEW`. Because the payload is
sent again with the revision, the confirmation is bound to the reviewed payload and revision.

Reason codes: `NOT_ADMIN`, `INVALID_*`, `REASON_REQUIRED`, `STALE_PREVIEW`, `CONFLICTING_CORRECTION` (a second active
`CORRECT_TIME` / `EXCLUDE_EVENT` for the same target), `DEPENDENT_CORRECTION` (reversing an add that other corrections
target), `ALREADY_REVERSED`, `NOT_REVERSIBLE`, `FUTURE_TIME`, `TIME_TOO_OLD`, `INELIGIBLE_PERIOD`, `TARGET_NOT_FOUND`,
`EMPLOYEE_MISMATCH`, `REQUEST_ID_REUSED`, `NOT_REVIEWABLE`.

Validation: effective time not in the future (60 s tolerance) and not older than 366 days; target belongs to the same
employee and office; effective time not inside a known inactive eligibility period (unknown eligibility is a warning);
the administrator must provide every time.

## 6. Concurrency and idempotency

- Apply runs in a Firestore transaction: validate, recompute `basisRevision`, write the correction, the request marker
  (and reversal marker or review pointer where relevant) atomically.
- After the commit the callable enqueues dirty dates for every affected date and runs the existing fenced
  `processEmployee`; the existing `calcEpoch` fence refuses stale overwrites. A trigger on creation of
  `attendance_corrections` is the safety net if the process step fails; retries are idempotent.
- Only the affected employee and dates are recalculated; a time correction across midnight recalculates both dates.
- Two administrators: the second apply fails `STALE_PREVIEW` or `CONFLICTING_CORRECTION`.
- A new automatic event arriving during review changes `basisRevision`, so the stale preview is rejected.

## 7. Security

Only authenticated, active administrators can call the four functions. Rules: `attendance_corrections` and
`attendance_reviews` are readable by administrators only; all client writes denied everywhere. Employees see only the
employee-safe `corrections` entries embedded in their own `daily_attendance` document. Single-device enforcement and
session rules are unchanged. Physical presence and native monitoring are untouched by a historical correction.

## 8. Flutter

Implemented inside the attendance feature (domain: models and repository interface; data: callable client; presentation:
cubit and sheets). Display only: the preview, the summary and the correction records. The local provisional calculator
never overrides a summary with `correctionModel` set; with local-only events present it shows the corrected server totals
and a pending synchronization note.

## 9. Implementation notes, clarifications and limitations

Clarifications of the contract (the request and response shapes above are unchanged):

- Engine: `adminCorrectedPresenceSeconds` / `adminCorrectedBreakSeconds` are emitted only when the calculation contained an administrator-added or
  administrator-time-corrected event (otherwise the engine output is byte-identical to before). Admin break time is included in
  `confirmedBreakSeconds` and reported again, separately, in `adminCorrectedBreakSeconds` (the admin part is a subset). Admin presence is never part
  of `presenceSeconds` / `confirmedPresenceSeconds`; an interval with a corrected endpoint therefore moves out of the verified total.
- `firstCheckInMs` / `latestCheckOutMs` are verified-boundary values and are never taken from an administrator-added or corrected event.
- Timestamp-flag rule (see 9.2): a time-corrected EFFECTIVE event drops the flags caused by the wrong timestamp; every other flag stays. The tier stays `ADMIN`.
- Summary fields are written only where they apply: `correctionModel` / `correctionRevision` / admin seconds only while an unreversed time-affecting
  correction touches the date; `reviewState` / `reviewEvidenceDigest` only when the state is not `NONE` (absent = `NONE`; `OPEN` is written for every
  date that needs review); `corrections` lists time-affecting corrections only (ADD / CORRECT_TIME / EXCLUDE, reversed ones flagged `reversed`),
  newest 20, never ACKNOWLEDGE or REVERSE records. `correctionRevision` does not count acknowledgements.
- `affectedDates` / `dateKeys` are the explicit dates plus every date in the calculated range whose summary view really changes. An open interval is
  carried onto later dates, so closing it also changes those dates (range extends to today, at most 31 days).
- Extra stored fields (additive): `attendance_corrections.officeConfigVersion` (ADD_EVENT: the office version in force at the effective time, used for
  the pairing compatibility check) and `reviewEvidenceDigest` (ACKNOWLEDGE). A REVERSE record carries the dateKeys of its target.
- Extra reason codes: `RANGE_TOO_LARGE` (more than 31 days), `TOO_MANY_CORRECTIONS` (resource-exhausted: one calculation would have to read more than 200 correction documents; a per-calculation safety limit, not a lifetime cap), `INVALID_REQUEST`,
  `INVALID_ACTION`, `INVALID_EVENT_TYPE`, `INVALID_TIME`, `INVALID_DATE`, `INVALID_TARGET`, `INVALID_EMPLOYEE`, `INVALID_REQUEST_ID`,
  `INVALID_BASIS_REVISION`. A reason outside 3-300 characters (or missing) is `REASON_REQUIRED`. Non-administrators get `permission-denied/NOT_ADMIN`.
  Errors about the state of the data (`STALE_PREVIEW`, `CONFLICTING_CORRECTION`, `ALREADY_REVERSED`, ...) are `failed-precondition`.
- `reverseAttendanceCorrection` loads the target to learn employee and date. Previewing a reversal uses `previewAttendanceCorrection` with
  `action: 'REVERSE'`, `targetCorrectionId`, the employee and a date from the target's `dateKeys`.
- Effective-event lookup: only the corrections relevant to the calculation are loaded (9.1); moved/excluded originals are not used as
  resynchronization points, administrator-added check-ins can be.

Deployment surface: new callables `previewAttendanceCorrection`, `applyAttendanceCorrection`, `acknowledgeAttendanceReview`,
`reverseAttendanceCorrection`; trigger `aggregateOnAttendanceCorrection`; rules for four collections; four composite indexes on
`attendance_corrections`; no calculation version bump and no historical migration. Nothing is deployed until the owner approves.

### 9.1 Correction loading (replaces "all corrections of the employee, capped at 500")

The earlier cap was a LIFETIME cap (every aggregation chunk and every preview/apply read all of an employee's corrections and failed with
`CONTEXT_LIMIT` / `TOO_MANY_CORRECTIONS` beyond 500, blocking legitimate corrections). It is gone. `functions/src/corrections/loader.ts` loads by relevance:

1. by date: `dateKeys array-contains-any` the calculated dates (chunks of 30);
2. by walk: while the back/forward event walks look for a resynchronization point, the corrections targeting the page's check-ins (`targetEventId in`);
3. administrator-added resync candidates: `effectiveAt` in (last original check-in, window start), scanned downwards, stopping as soon as nothing older can matter;
4. by instant: `effectiveAt` or `original.detectedAt` inside the loaded event window;
5. dependency closure: reversals of every loaded record (`targetCorrectionId in`), the ADD_EVENT a loaded record targets (`corr:<id>`), records that target a loaded ADD_EVENT.
Preview/apply additionally load the target event/correction and its closure (conflict, reversal and dependency checks).

Safety limit: `MAX_CORRECTION_DOCS_PER_CALC = 200` documents per calculation. It bounds one calculation, not lifetime growth (reversed records on other dates
are never read). Exceeding it fails closed: aggregation marks the dates `INCOMPLETE_CONTEXT` (reason `AGGREGATION_CONTEXT_LIMIT`, work/run error code
`CORRECTION_LIMIT`, retried with backoff); preview/apply return `resource-exhausted` / `TOO_MANY_CORRECTIONS`. Nothing is truncated silently.
`ProcessReport.correctionsRead` and `Context.correctionsRead` expose the number of correction documents read (a 7-date chunk of an employee with 600
historical corrections reads at most 10). No new stored field; two additive composite indexes in `firestore.indexes.json` (`employeeUid+effectiveAt`,
`employeeUid+original.detectedAt`; not deployed).

### 9.2 Timestamp flags after a time correction

Original flags stay forever in the stored event and in the correction record (`original.grade`). The EFFECTIVE event of a `CORRECT_TIME` drops only the
timestamp-caused flags `CLOCK_AHEAD`, `ELIGIBILITY_TRANSITION_NEARBY`, `UNVERIFIED_EMPLOYEE_ELIGIBILITY` (the engine re-derives the eligibility at the corrected
time itself); a `FLAGGED` status whose remaining flags are only `LATE_DELIVERY` becomes `ACCEPTED`. Kept: `LOCATION_INCONSISTENT`, `LOW_ACCURACY`,
`UNVERIFIED_OFFICE_VERSION`, `STALE_OFFICE_VERSION` (office history is not re-evaluated), `LATE_UPLOAD_AFTER_DEVICE_REVOCATION`, `LATE_DELIVERY`, unknown flags,
and `locationCheck`. Future, ambiguous and repeated conditions are derived by the engine from the effective times. The tier is always `ADMIN`; verified presence is
never increased. Quality counts (`flaggedEventCount`, ...) are computed on the effective set. Additive optional summary field `resolvedReviewReasons`: the
reasons the date would show without corrections that are gone now (the remaining ones are `reviewReasons`). Because presence moves from the unverified bucket to
the labelled ADMIN bucket, `UNVERIFIED_PRESENCE` is typically resolved together with `FLAGGED_EVENTS`.

### 9.3 Review lifecycle notes

A new late/offline event that changes the digest reopens an `ACKNOWLEDGED` review (`REOPENED`), also after a correction had made it `RESOLVED` and the reasons
reappear. A never-acknowledged date whose reasons reappear is `OPEN`. A duplicate delivery of the same event id (or duplicate copies the engine collapses)
does not change the digest (the digest uses the set of event ids) and does not reopen. Acknowledgement digest semantics are unchanged.

Known limitations: each aggregation chunk reads the corrections relevant to it (typically 0 for employees without corrections, a handful otherwise) and one
review pointer per date; an administrator-added event takes its office version from the history in force at its time (falls back to the current office
version when no history entry covers it). The administrator-check-in scan reads every record (also reversed ones) with an effective time between the last
original check-in and the calculated window; a date with no earlier real check-in and a very large pile of reversed records before it would fail closed rather
than be wrong. `STALE_OFFICE_VERSION` is conservatively kept after a time correction.
