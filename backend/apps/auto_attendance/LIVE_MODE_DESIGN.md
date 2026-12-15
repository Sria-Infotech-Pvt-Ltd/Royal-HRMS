# Smart Geo Attendance: LIVE mode design

Status: **design only. Nothing in this document is built.** SHADOW mode stays the only mode until the owner approves the decisions in section 10.
Audience: the owner (decisions) and the backend developers who will build it.

## 1. What LIVE mode means

Today the automatic summary is kept beside the official attendance and never changes it. LIVE mode means: for employees the owner has switched to live, a
**confirmed** automatic presence becomes official attendance (punches, then the daily record that payroll reads), through the same engine and policies as a manual punch.

## 2. What exists today (checked in the code)

- Official attendance is raw `AttendancePunch` rows (immutable, one per In or Out) turned into one `AttendanceRecord` per employee per day by `AttendanceProcessorService.process_day`.
  The late mark, short hours, overtime, weekly off, holiday and LOP rules all live in that processor and in the policies it reads.
- `PunchService.record_punch` is the only normal way to create a punch. It checks employment stage, consecutive In/Out (the last punch of the day decides), the daily punch cap
  (`PunchRulesPolicy.max_punch_count`; "single" mode forces 1 In + 1 Out), the geofence (office mode), and **a face match on every punch**.
- Payroll reads `AttendanceRecord` (LOP and working days) and has its own per-cycle manager attendance approval step (`ManagerAttendanceApproval`).
- Scheduled jobs that look only at punches: missing clock-out (every 5 minutes, after shift end + grace), clock-in reminder (about 10:00), absence alerts, and the daily finalize job
  (yesterday's missing records).
- `AttendancePunch.source` allows web, mobile, biometric, manual, system, voice. `attendance_mode` allows office, wfh, field, client_location, remote_office.
- Smart Geo (SHADOW) already produces, per employee-day: first observed arrival, first verified-in time, last confirmed exit, confirmed/observed/outside seconds, a review flag, and
  a per-day face-verified authorization with the device and branch.

## 3. Guardrails (non-negotiable)

1. **Manual attendance is never weakened or removed.** An employee can always punch manually.
2. **Automatic never overwrites human input.** It never edits, deletes or races a manual punch, an HR correction, an approved leave/WFH day or an HR-regularised day.
3. **No face bypass.** Automatic punches rest on the day's real face verification, nothing else (no source-based exemption).
4. **Official numbers come from the official engine.** The bridge writes punches and calls `process_day`; it never writes `AttendanceRecord` directly and never recalculates history.
5. **Idempotent and auditable.** Running the bridge twice changes nothing; every automatic punch can be traced back to the evidence behind it.
6. **Fail safe.** Any doubt (review flag, missing evidence, closed payroll period) means no automatic write and a visible item for HR.
7. **Kill switch.** One global switch and one per-employee mode; turning live off stops new writes immediately.

## 4. Recommended design: a bridge that writes punches

### 4.1 Options considered

| Option | How | Verdict |
|---|---|---|
| **A. Bridge writes `AttendancePunch`, then `process_day` (recommended)** | A dedicated bridge service creates punches with a new source `geo`, then the normal processor builds the record | Reuses every policy, so there is **one calculation engine** (the "my rules vs your rules" parity problem disappears). Audit stays at punch level. Payroll code unchanged. |
| B. Bridge writes `AttendanceRecord` directly | Skip punches | Two engines would have to agree forever; no punch-level audit; processor re-runs would overwrite it. Rejected. |
| C. Read both at display time | Merge shadow and official in the UI/reports | Payroll would not see it. Not LIVE. Rejected. |

The bridge does **not** go through `PunchService.record_punch` (that path demands a live face capture and geofence reading from the request). It has its own narrow service that
re-applies only the checks that still make sense for an automatic punch (section 5).

### 4.2 What becomes a punch

For one employee-day, only when the day is **verified** (a face-verified daily authorization exists) and **not flagged for review**:

- **IN punch:** one. Time rule is decision D1.
- **OUT punch:** one, at the **last confirmed exit** of the day, written at **day close** (see 4.3), not at every exit.
- Mid-day exits and returns: if the official cap allows more pairs, each confirmed outside interval becomes an OUT/IN pair; if the cap is "single" (1 In + 1 Out), they are collapsed to
  first IN and last OUT and the time outside is **not** deducted (same as Smart Geo today). Decision D2.
- Punch fields: `source='geo'`, `attendance_mode='office'`, branch = the day's branch, latitude/longitude = the event's, `is_inside_geofence=True`, `face_verified=True` on the IN that
  carries the daily verification, `device_id` = the registered device, `device_time` = the event's detected time, `punched_at` = the chosen official time, `is_regularized=False`.
  Face fields on the OUT depend on decision D3.

### 4.3 When the bridge runs

- **After daily verification:** write the IN punch right away so the employee shows as present on dashboards. The day is then "clocked in" for the official consecutive-punch rule.
- **Day close (OUT):** a close-out task runs at **shift end**, *before* the missing-clock-out job's grace period ends, so a normal day never becomes "incomplete". It writes the OUT
  for the last confirmed exit. If the employee has no exit at all, **no OUT is written** and the existing missing clock-out flow raises it exactly as it does today.
- **Why not write OUT at every exit:** punches are immutable. If the employee returns after a written OUT and the cap is "single", the system could not take it back. Writing the final
  OUT once, at close, avoids that. (Cost: the OUT shows up late on dashboards. Alternative in D2.)

### 4.2a Mid-day exits: pairs mode (built)

Rule `live_break_mode` (default `collapse`, which is the behaviour above). With `pairs`, each **confirmed** outside interval of a closed day (after the face check, inside the working day, at least `live_break_min_minutes` long, between the first IN and the final OUT) is written as an official OUT (exit) and IN (return), together with the closing OUT, in one transaction at day close. Nothing is written mid-day, so punches are never edited. If the daily punch cap cannot hold every pair, **all** breaks are collapsed (never a partial set) and the result says `BREAKS_COLLAPSED_PUNCH_CAP`. If the stored summary no longer matches a fresh calculation, nothing is written and the next pass tries again (`SUMMARY_NOT_CURRENT`).
Consequence for the owner: the official processor counts only time inside, **and still subtracts the company's configured break**, exactly as it does for an employee who punches out and in by hand. With pairs mode on, a day with a lunch exit can lose both the real outside time and the configured break. Decide whether that is wanted before switching it on. Links carry a `sequence` (OUT n = exit of break n, IN n+1 = its return). Drift for break punches is flagged when the day's summary changes after they were written. The parity report deducts the confirmed outside time in this mode (approximation: it uses all confirmed outside time, including exits shorter than the minimum).

### 4.2b Overnight, field and client modes: decisions (2026-12-14)

- **Overnight:** not supported for official attendance. The official processor groups punches by calendar date and stores clock times only, so a night shift cannot be recorded correctly without changing core attendance code. Smart Geo keeps its own summary and the day stays flagged for HR review. The bridge writes nothing when the company's working hours cross midnight, when the day's presence carried over from the day before, or when the last exit is after midnight (reason `OVERNIGHT_NOT_SUPPORTED`). If official overnight support is ever wanted, it is a separate change to the core attendance processor and needs its own approval and review.
- **Field:** Smart Geo does nothing. Field staff keep tapping Punch In and Punch Out in field mode as today (the official system records their location without testing it).
- **Client sites:** Smart Geo does nothing. Client-location staff keep manual punching. Automatic client-site tracking would need client-site fences and employee-to-site assignments, which do not exist yet.

## 5. Manual versus automatic (the main conflict) and how it is resolved

Per employee-day, the bridge checks these in order and **stops at the first that applies**:

1. Employee not live, feature or live switch off, or employment stage blocks punching (`ACTION_PUNCH` rule) → do nothing.
2. Day not applicable: approved leave, approved WFH, holiday, weekly off → do nothing.
3. **Any manual-side punch exists for the day** (source other than `geo`), or an approved attendance correction exists → **manual wins; the bridge writes nothing further** for that day.
   Smart Geo keeps its shadow summary for comparison and flags real disagreements for HR.
4. Day flagged for review by Smart Geo, or no face-verified authorization → do nothing (HR sees it in the review list).
5. Official period for that date is closed or locked for payroll → do nothing and flag for HR (see 7).
6. Otherwise write (idempotently, section 6).

Consequences, all deliberate:
- An automatic IN already written + the employee punches In manually → refused by the existing "already clocked in" rule. Nothing special needed.
- An automatic IN written + the employee punches Out manually → the manual OUT is recorded; from then on rule 3 applies, so the bridge never adds a second OUT.
- If the employee manually punched In first, the bridge stays out of that day entirely.

## 6. Data model and safety mechanics

New in `apps/auto_attendance` (needs migrations there):
- `AutoOfficialLink`: one row per (employee, working date, punch type) pointing to the official punch id, the Smart Geo summary revision hash used, the bridge version and the time written.
  A unique constraint on (employee, date, punch type) makes the bridge idempotent and safe under concurrent workers (row lock plus unique constraint).
- Eligibility mode gets a second value, `live` (today only `shadow` exists), plus a global `live_enabled` switch separate from `is_enabled`.
- Bridge runs inside one database transaction: lock the employee-day, re-check rules 1-5, create the punch(es) and the link rows, call `process_day`, write an audit row.

**Drift (the summary changes after punches were written, for example a late event or an approved recovery):** punches are immutable and are **never silently rewritten**.
The bridge records `DRIFT` on the link and lists it for HR; HR fixes official attendance with the normal correction flow. Recovery and direct corrections in Smart Geo keep adjusting the
shadow summary only, and show a banner "official attendance differs".

## 7. Payroll safety

- Payroll sees nothing new: it reads `AttendanceRecord` exactly as today, and its manager attendance approval step still applies.
- The bridge must **not write into a payroll period that is closed or locked**. Verified in phase 0: payroll locks by `PayrollCycle.status`. The bridge treats `attendance_approved`, `processing`, `payslips_generated`, `query_window_open`, `paid` and `closed` as locked (stricter than the existing recalculation job, which locks only paid/closed). Implemented as `services/live_guards.payroll_period_locked`; no live path calls it yet.
- Day-boundary and time zone: working day and shift times are local (IST); overnight shifts are **not supported in LIVE v1** (they stay flagged for review, no punches written; see 4.2b).

## 8. Face policy

Official rule today: a face match on every punch. An automatic exit cannot show a face. The design therefore needs an explicit, auditable policy switch (decision D3) rather than any
silent exemption: a new face-rules flag "daily verification covers automatic punches", **off by default**, enabled per organisation by the owner. When on, automatic punches carry the day's verification
(IN is `face_verified=True`; OUT is recorded under source `geo` so reports can show it is covered by the daily verification, not a fresh match). When off, LIVE cannot be enabled for anyone.
How long a verification stays valid is **not decided here** (default in this design: the same working day only).

## 9. Official jobs after LIVE

- Clock-in reminder (about 10:00): fires for live employees who arrived but have not verified. That is correct (nothing official exists yet) and the Smart Geo reminders already nudge them.
- Missing clock-out: unchanged. The close-out task runs first so ordinary days are complete.
- Absence finalize (yesterday): must run **after** the close-out. Ordering is set by a day-close pipeline in this app and a check that the close-out finished; no change to the existing job code is required
  if the close-out runs earlier in the day. If it cannot be guaranteed, a one-line guard in the existing job is the only existing-code change.
- Absence alerts: unchanged.

## 10. Decisions needed from the owner (with recommendations)

| # | Decision | Recommendation |
|---|---|---|
| D1 | Official IN time: arrival time or verification time? | **Decided by the owner (2026-12-14): the day counts from the arrival at the premises.** The face check is still required that day. The rule `live_in_time_mode` can go back to `arrival_within_window` (arrival only if the face check follows within `live_arrival_window_minutes`, else the verification time). |
| D2 | Mid-day exits and returns, and when OUT appears | Write one IN and one OUT at day close; collapse breaks; outside time is not deducted. If HR wants outside time deducted, it needs a separate policy and the pair-writing mode (cap must allow). | **Built (2026-12-14): rule `live_break_mode` = `collapse` (default) or `pairs`; pairs are written at day close, see section 4.2a.** 
| D3 | May a daily verification cover automatic punches? | **Decided by the owner (2026-12-14): yes, one face check a day covers the day's automatic punches.** The switch stays off until an administrator turns it on; turning it on needs a recorded reason (`faceCoversAutoReason`), saved in the audit log with who and when. Without a face check that day there is still no official punch. |
| D4 | Manual versus automatic on the same day | **Manual wins** (section 5). |
| D5 | Face validity period | **Decided by the owner (2026-12-15): same working day only.** Each day needs a new face check. This is how the code already behaves; no change was needed. |
| D6 | Who handles drift and review days? | HR queue in the existing HR attendance area, resolved through normal corrections; no silent rewrites. |
| D7 | Rollout | Pilot one branch, 10-20 employees, 4 weeks in SHADOW first, then LIVE for the same group. |
| D8 | Token-in-body exception and security sign-off | A real security test and sign-off are required **before** any live employee data depends on this. |

## 11. Rollout and exit criteria

1. **Parity period (SHADOW, pilot group, 4 weeks):** a report compares each day's automatic summary with the employee's actual manual record: present/absent agreement, IN/OUT time differences, late-mark agreement.
   Go only if, for example, status agrees on at least 98% of days and every difference is explained.
2. **Pilot LIVE:** same group, daily HR review of drift and flagged days for the first two weeks, payroll dry run on that group.
3. **Widen** branch by branch. **Rollback:** switch the employee or the whole feature back to shadow; stops new writes immediately. Punches already written stay (immutable) and are corrected through the normal HR flow.

## 12. What building it touches

**Existing files (small, additive, each needs the owner's OK when built):**
- `apps/attendance/models.py`: add `SOURCE_GEO = 'geo'` to the punch source choices (a migration on an existing model; no table change). Reports that group by source need to know the new value.
- Face rules model (and its serializer/settings screen): the new "daily verification covers automatic punches" flag (D3).
- Possibly one guard line in the absence-finalize job (section 9), only if ordering cannot be guaranteed otherwise.
- Settings/beat entries for the close-out task.

**New code (all in `apps/auto_attendance`):** `AutoOfficialLink` model and migration, `live_bridge` service, close-out and drift tasks, live eligibility mode and global switch, admin endpoints (switch, pilot list, drift/review queue, parity report), management command for the parity report, tests.

## 13. Test plan

- Unit: every rule in section 5, in order, including each stop condition; idempotent re-runs; concurrent workers; cap "single" vs larger cap; day close with and without an exit.
- Integration: manual punch before, during and after an automatic IN; HR correction on a live day; approved leave/WFH day; closed payroll period; feature and live switches off mid-day.
- Safety: official `AttendanceRecord` equals what the same punches would produce if typed by hand (golden comparison); no punch ever written without a face-verified authorization; no rewrite after drift.
- Regression: the whole `apps.attendance` suite and the payroll attendance tests stay green.

## 14. Build phases (each ends with a stop for review)

0. Confirm payroll period locking; add the face flag and the `geo` source; no behaviour change.
1. `AutoOfficialLink`, live mode value and global switch; bridge service for IN only, behind the switches, tested.
2. Day-close OUT and drift handling.
3. HR queue and parity report endpoints.
4. Pilot in SHADOW comparison, then pilot LIVE.

## 15. Main risks

- **Fairness of the IN time** (D1) and **loss of break deduction** (D2) change people's recorded hours. Both are HR policy, not technical choices.
- **Face policy exception** (D3) is the largest compliance question. It must be an explicit, recorded owner decision.
- **Silent divergence** between automatic and manual data if rule 3 is ever bypassed; the unique link constraint and the "manual wins" check protect this, and tests must cover it.
- **Payroll locks** (section 7) are unverified.

### Decision (owner, 2026-12-15): mid-day breaks stay collapsed

The day is written as one official IN and one official OUT, and the company's configured break is deducted once by the normal processor. Rule `live_break_mode` stays `collapse`. Pairs mode remains available but is **not approved**: the official processor subtracts the configured break from the paired time, so a real lunch exit would be deducted twice. Do not switch it on without a payroll-reviewed change to the processor. The punch cap of one in and one out a day needs no change in collapse mode.

### Decision (owner, 2026-12-15): unmarked days stay `present` for now

Payroll's `unmarked_day_rule` (a payroll setting an administrator changes) stays `present`: a working day with no attendance record at all is not a loss of pay. Reason: automatic attendance is new and phone failures (battery, signal, app closed) should not cut pay. **Revisit after the pilot**, when the share of unmarked days is known. A per-mode rule (absent only for live employees) is not built; it would change shared payroll code and needs payroll review. No code change.
