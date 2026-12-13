# Attendance business rules (office time and outside time)

Single source of truth for the server engine (`functions/src/attendance/calc/engine.ts`, calculationVersion 2) and for every local/provisional calculation in the Flutter app. Both must produce the same numbers for the same events.

## 1. Definitions

* **Event**: immutable `CHECK_IN` / `CHECK_OUT` with `detectedAt` (device detection time; never `receivedAt`). Local dates use the office zone (`Asia/Kolkata`); a date is `[00:00:00, next 00:00:00)` local.
* **Order**: sort by `(detectedAt, id)`. Input order, upload order and duplicates (same id, same content) never matter. Events at the same instant with opposite types are ambiguous and pair with nothing.
* **Pairing state machine** (unchanged):
  * `CHECK_IN` with no open entry starts an interval; if the previous event closed a presence interval (a "last check-out"), the time since it is an **OUTSIDE interval** `[lastOut, thisIn)`.
  * `CHECK_IN` while an entry is open: repeated; the earlier entry is unmatched (not bridged), the interval restarts at the later entry (review reason `REPEATED_TRANSITIONS`).
  * `CHECK_OUT` with an open entry closes a **PRESENCE interval** `[in, out)`. `CHECK_OUT` without an open entry is unmatched, starts no outside interval and clears the pending one.
  * Interval tier = the weaker of its two events: `VERIFIED` -> CONFIRMED, observed (initial presence / reconciliation) -> OBSERVED, otherwise UNVERIFIED. An outside interval is a confirmed break only if both ends are VERIFIED and it contains no eligibility gap; otherwise it is `unconfirmedOutside`.
* **Open presence**: an unmatched last `CHECK_IN`. Provisional elapsed time `min(now, dayEnd) - max(in, dayStart)` is reported separately (`openPresence`) and never added to completed totals.
* **Open outside**: time since the last completed `CHECK_OUT` with no later `CHECK_IN`. Reported separately (`openOutside`, provisional); never added to completed totals; does not make a date "recorded".

## 2. Office time

Office time of a date = sum of the PRESENCE intervals (CHECK_IN -> CHECK_OUT) clipped to that date, split by tier (confirmed / observed / unverified). An overnight session is split across the dates it covers (carried-over presence; no synthetic midnight events). `presenceSeconds` (compat) = confirmed office time.

## 3. Outside time (completed breaks)

For a date `D = [ds, de)`:

1. **Attendance window** `W(D)`: from `max(ds, earliest start)` to `min(de, latest end)` over all PRESENCE intervals (any tier) overlapping `D`; an open presence ends at `min(asOf, de)`. If no presence overlaps `D` (and none is open), `W(D)` is empty. Presence carried in from the previous date starts the window at `00:00`.
2. **Outside time of `D`** = sum over completed OUTSIDE intervals of `overlap(interval, W(D))`, in whole seconds, floored per interval. CONFIRMED intervals -> `breakSeconds`; others -> `unconfirmedOutsideSeconds`.

Therefore: never time before the first check-in of the date, never time after the last check-out, never `24 h - office time`, never calendar elapsed minus office time. Right after the first check-in completed outside is 0 (unless earlier presence exists that date). A gap spanning midnight counts on neither date. No attendance -> 0 and the date is not recorded (`NO_RECORDED_EVENTS`). `touches`/recorded is driven by presence, never by an outside-only overlap.

## 4. Precision and display

Keep full-second integers internally (floor each interval's seconds on the server; never accumulate rounded minutes). **Display rule (decided by the main agent, applied identically in every Flutter screen): round the total to the NEAREST minute once at display** (`(seconds + 30) ~/ 60`; a non-zero value that rounds to zero reads `<1m`). So 2 939 s = 49m (12:50 to 13:39 as the timeline shows it) and 32 102 s = 8h 55m. Do not derive outside time from rounded values; the seconds value is authoritative.

## 5. Local (Flutter) provisional calculation

Must follow sections 1-4 exactly: sort by `(detectedAt, id)`, dedupe by id, pair with the same state machine, build presence and outside intervals, compute `W(D)` per displayed date, clip outside to `W(D)`. For the ongoing day: completed totals from completed intervals only; `openPresence` elapsed shown separately and labelled provisional; `openOutside` shown separately; never `now - firstCheckIn - office`, never `now - dayStart - office`. When a stored server summary exists with `calculationVersion >= 2` it takes precedence; a summary with `calculationVersion < 2` (or missing) has wrong outside time and must be treated as stale (do not display its break figure as verified) until the server recalculates it.

## 6. Before / after for the two production screenshots (employee EM03, IST)

Events: 2026-12-08 07:52:11 IN, 12:50:43 OUT, 13:39:42 IN, 17:36:12 OUT; 2026-12-09 07:57:17 IN (open). An older check-out on 2026-12-04 preceded the 8 Dec check-in.

| Date | Field | Before (v1, stored) | After (v2) |
| --- | --- | --- | --- |
| 08 Dec | office (presence) | 32 101 s (8h55m) | 32 101 s (8h55m), unchanged |
| 08 Dec | outside (break) | 54 296 s (15h04m) = 2 939 gap + 23 028 (17:36 -> 24:00) + ~28 331 (00:00 -> 07:52 from the 4 Dec check-out) | **2 939 s** (48m59s; 12:50:43 -> 13:39:42) |
| 09 Dec | outside (break) | 28 637 s (00:00 -> 07:57:17) | **0 s** |
| 09 Dec | office | 0 completed | 0 completed; open presence since 07:57:17 shown separately (about 25 min at 08:22:30 = 1 513 s) |
| 09 Dec | open outside | none | none |

(The 54 296 vs 2 939 + 23 028 + 28 331 = 54 298 difference is sub-second flooring of the real millisecond timestamps.)

Regression tests: `functions/test/daily_attendance_calc.test.ts` (fixtures at second precision, minute-aligned = 32 100 s office / 2 940 s outside, and the 9 Dec case) and `functions/test/recalculate_daily_attendance.test.ts` (old wrong summaries corrected end to end on the emulator).

## 7. Tests the Dart side should mirror

Single visit -> 0 outside; several visits -> sum of inner gaps; late first check-in; no attendance; ongoing inside; ongoing outside (openOutside only); final check-out then hours outside -> not a completed break; previous-day check-out -> today's first check-in counts on neither date; overnight 22:00 -> 06:00 (presence split, outside 0); night shift with a break inside one date (00:00-02:00 carried, 02:00-02:30 break, 02:30-06:00); out-of-order/duplicate input gives identical results; day boundary at 00:00 Asia/Kolkata.
