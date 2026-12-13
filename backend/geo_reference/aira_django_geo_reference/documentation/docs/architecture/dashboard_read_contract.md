# Dashboard read contract (for Task 8 and Task 9)

> Task 8 (employee dashboard) implements this contract: see `employee_dashboard.md`. Task 9 (administrator dashboard) is implemented too: see `admin_dashboard.md` (query shapes, metric definitions and denominators, current-roster vs historical-attendance semantics, read costs).

What a screen may read, what each value means, and — above all — **which of three different statuses it is looking at**. No dashboard is built here.

## Three statuses that must never be conflated

| Status | Where it lives | Authoritative for | Source |
|---|---|---|---|
| **Local monitoring** | the device (native SQLite + status channel) | "is this phone watching the office, and what did it detect?" | `getStatus`, `getEmployeeEvents` |
| **Upload / delivery** | the device queue | "has what the phone detected reached the server?" | `getSyncStatus` (`pending`, `retryWait`, `blockedAuth`, `rejected`, `synced`, `lastSyncedAtMs`, `sessionCode`) |
| **Server aggregation** | Firestore `daily_attendance` | "what has the server calculated?" | the summary document |

**A locally detected event is never "server-confirmed".** It becomes part of attendance only after (1) delivery is acknowledged (`SYNCED`), (2) the real trigger has aggregated it. Between those moments the UI must show the *local* pending state separately ("2 records waiting to upload"), not fold them into the server totals. `SYNCED` means *delivered*, never *confirmed physical presence*.

## Reading a day: `daily_attendance/{uid}_{YYYY-MM-DD}` (office-local date)

* **By id (`get`):** allowed for the owner even before it exists (a missing summary answers *not found*; rules fixed in Task 7.5 — previously a missing own document produced `permission-denied`). An administrator may read any. Another employee's id is denied.
* **By query:** `where employeeUid == uid orderBy date desc` (employee history), `where date == D orderBy employeeUid` (admin day overview). Both indexes exist. Paginate.
* **Missing document** ≠ zero attendance and ≠ absence. It means *nothing has been aggregated for that date as of now*. Combine with the local pending count: "no summary yet" + "2 records waiting to upload" is the honest message when the phone has unsent events.
* **`calculationStatus == INCOMPLETE_CONTEXT`**: the server could not load enough history; **every total is zero and meaningless**. Show "Attendance is being recalculated" / "needs review", **never "0 h present"**. (Dart: `DailyAttendance.isIncompleteCalculation`.)

## Fields

| Need | Field | Semantics |
|---|---|---|
| First verified check-in | `firstCheckIn` | earliest **verified boundary** arrival that day; `null` when presence began with *initial presence* or was carried over. Not a new arrival when `carriedOverPresence`. |
| Latest verified checkout | `lastCheckOut` | latest verified boundary departure; **provisional** while `dayClosed == false`. |
| Confirmed completed presence | `presenceSeconds` | sum of completed intervals between two **verified**, eligible, compatible boundary events. Integer seconds. |
| Observed presence | `observedPresenceSeconds` | completed presence that starts/ends with an *initial presence* or *reconciliation* event (not a verified crossing). Show separately, labelled "observed". |
| Unverified presence | `unverifiedPresenceSeconds` | completed presence involving flagged events, unknown eligibility or an eligibility gap. **Not attendance.** |
| Completed breaks | `breakSeconds` | outside time between a verified departure and the next verified arrival. `unconfirmedOutsideSeconds` is the unconfirmed remainder. |
| Current known presence | `currentStatus` (`INSIDE`/`OUTSIDE`/`UNKNOWN`), `presenceBasis` | as of `calculationAsOf` (end of day for a closed day). `UNKNOWN` is a valid answer, not an error. |
| Open interval start | `openPresence.since` (+ `carriedOver`, `basis`, `endsAtEligibility`) | where an interval is still open. **Elapsed time is not kept current.** |
| Provisional elapsed | *computed by the client* | `now − openPresence.since`, capped at `endsAtEligibility` if set, and at the end of the day for that date's share. Label it **"provisional, since HH:MM"**; never add it to `presenceSeconds`. `openPresence.elapsedSecondsAsOf` is only the snapshot at `calculationAsOf`. |
| Daily status | `summaryStatus` | `NO_RECORDED_EVENTS`, `REVIEW_REQUIRED`, `INCOMPLETE`, `PROVISIONAL`, `COMPLETED_OBSERVED`. `status` (`OPEN`/`INCOMPLETE`) is the legacy mapping; **`FINALIZED` is never produced**. |
| Review reasons | `reviewRequired`, `reviewReasons[]` | stable codes (`FLAGGED_EVENTS`, `ELIGIBILITY_UNVERIFIED`, `REPEATED_TRANSITIONS`, `AMBIGUOUS_TIMESTAMPS`, `KNOWN_INELIGIBLE_EVENTS`, `ELIGIBILITY_GAP`, `UNVERIFIED_PRESENCE`, `AGGREGATION_CONTEXT_LIMIT` …). Map to plain-language text in the UI; show nothing technical to employees. |
| Counts | `checkInCount`, `checkOutCount`, `quality.*` | usable events; `quality` holds flagged / unmatched / repeated / ambiguous / ineligible counts. |
| Freshness | `calculationAsOf`, `calculationVersion`, `updatedAt`, `dayClosed` | "as of" instant; `dayClosed` is relative to `calculationAsOf`. A closed day may still change when delayed events arrive. |
| Timezone | `timezone` | the office zone used for the date (today `Asia/Kolkata`). |

## Staleness and freshness rules

* A summary is a **snapshot**, rewritten only when its *material* content changes (not as time passes). `calculationAsOf` can therefore be old while the summary is still current; do not show it as "last updated" without context.
* After the last event of a day the summary may show `PROVISIONAL`/`dayClosed:false` until the reconciliation day-closure sweep re-evaluates it (every ~5 minutes in production once deployed). Dashboards may treat `now > dayEnd` as "day ended" locally while still trusting `summaryStatus` for review.
* Never hide `reviewRequired`; never present `COMPLETED_OBSERVED` as "approved/final".

## Reading the local layer

`getSyncStatus(uid)` returns counts for the **current authorized identity only** (`applicable:false` for anyone else), the last session check code (`sessionCode`, e.g. `AUTHORIZED`, `NO_USER`, `NETWORK_UNAVAILABLE`, `EMPLOYEE_INACTIVE`), `transportAvailable` and the last success time (`lastSyncedAtMs`, set only by a valid acknowledgement). `getEmployeeEvents(uid)` returns that employee's events only while the SDK's native user matches. Use these for the *pending* and *upload* lines; the monitoring card (`MonitoringStatusCard`) already renders them.

## What the dashboards must not do

Recompute attendance on the client; present local events as confirmed; show `0` for a missing or incomplete summary; add provisional elapsed time to confirmed presence; treat `NO_RECORDED_EVENTS` as absence; show raw error codes to employees.


## Administrator reads (Task 9)

An active administrator may list `daily_attendance where date == D orderBy employeeUid` (index `(date, employeeUid)`), read `users` (roster: `where role == employee`), and read `attendance_events` of any employee (`employeeUid` + `detectedAt` range, index `(employeeUid, detectedAt)`). An employee may not list a date's summaries, the roster or another employee's day/events. A missing summary is shown as **No attendance summary** (never absence); only the single-employee detail, which also queries that employee's events, can say that records exist without a summary. "Last recorded inside/outside" is `currentStatus` as of `calculationAsOf`, not live location. Counts over partial pages are lower bounds.

### Live administrator summaries (real-time)

`AdminAttendanceRepository.watchSummaries(date, pages)` is ONE snapshot listener on the existing query (`daily_attendance where date == D orderBy employeeUid`, same `(date, employeeUid)` index) with `limit = pages * 50 + 1` (`pages` starts at 1 and grows by one per "Load more", capped at `maxLiveSummaryPages = 4`, i.e. at most 201 documents; it is never unbounded). It uses `includeMetadataChanges`, so `fromCache` flips to `false` when the server confirms and cached data is never shown as server-confirmed. The roster stays a one-shot read.

`AdminOverviewCubit` keeps at most one subscription and uses it only for today and yesterday (office-local); older dates are one-shot reads because their summaries rarely change. The listener is cancelled on a date change, refresh/Retry (which re-subscribes), app pause (`onAppPaused`, called by the screen's lifecycle observer), midnight rollover (re-subscribed for the new day), an error, and cubit close (sign-out/session change creates a new cubit). Resume re-reads the roster and re-subscribes (still one listener). On a listener error the cubit shows the stale banner and falls back to one one-shot read; refresh or resume re-subscribes. Beyond 4 pages the list stays a one-shot snapshot until refresh. There is no polling.

Expected read cost (estimate, not measured). Reads = documents in the initial snapshot + one per changed document delivered. For N employees (N <= 50, one page) and an admin watching one work day: about N reads to subscribe, plus one read per summary change. If each employee's summary changes about C times a day (each check-in/out or recalculation), that is roughly `N + N*C`, e.g. N=50, C=10 gives about 550 reads per open dashboard-day. The previous one-shot design cost N reads per refresh/resume/date change: an admin who refreshed every 15 minutes over 8 hours (32 refreshes) paid about `32*N` = 1,600 reads. Live is cheaper for frequent refreshing and costlier if the admin would otherwise never refresh while many summaries churn. Each pause/resume or refresh re-subscribes; Firestore resumes from its local cache and normally bills only changed documents (otherwise up to N reads again; assume N per re-subscribe for budgeting). Load-more widens the listener (re-subscribe) to `pages*50` documents. Roster reads (<= 200) are unchanged, one per refresh/resume.
