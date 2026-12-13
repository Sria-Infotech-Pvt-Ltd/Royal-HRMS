// Pure unit tests of the daily attendance calculation engine. NO Firebase, NO emulator, NO clock.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CALCULATION_VERSION, CalculationInputError, calculateDailyAttendance, classifyFlag, dayBounds, isValidDate, localDateOf,
  type AttendanceEventInput, type CalculationInput, type EligibilityTimeline,
} from '../src/attendance/calc';

const TZ = 'Asia/Kolkata';
const OFFSET = 330 * 60_000;
/** Local Kolkata wall-clock → instant. `at('2026-03-10', '09:00')`. Hours may exceed 24 to reach the next day. */
const at = (date: string, hhmm: string, seconds = 0): number => {
  const [y, m, d] = date.split('-').map(Number);
  const [h, mi] = hhmm.split(':').map(Number);
  return Date.UTC(y, m - 1, d, h, mi, seconds) - OFFSET;
};
const D1 = '2026-03-10';
const D2 = '2026-03-11';

let n = 0;
const uid = () => `00000000-0000-4000-8000-${String(++n).padStart(12, '0')}`;
const EMP = 'emp-1';
type Over = Partial<AttendanceEventInput>;
const ev = (type: 'CHECK_IN' | 'CHECK_OUT', ms: number, over: Over = {}): AttendanceEventInput => ({
  id: uid(), employeeUid: EMP, officeId: 'main', officeConfigVersion: 1, type, detectedAtMs: ms, receivedAtMs: ms + 5_000,
  source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', validationStatus: 'ACCEPTED', validationFlags: [],
  locationCheck: 'CONSISTENT', latitude: 18.5204, longitude: 73.8567, accuracyMeters: 8, registrationGeneration: 1, ...over,
});
const IN = (date: string, t: string, o: Over = {}) => ev('CHECK_IN', at(date, t), o);
const OUT = (date: string, t: string, o: Over = {}) => ev('CHECK_OUT', at(date, t), o);
const initial = (date: string, t: string, o: Over = {}) => IN(date, t, { source: 'INITIAL_LOCATION_CHECK', classification: 'INITIAL_PRESENCE', ...o });

const ACTIVE_ALWAYS: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [{ effectiveAtMs: Date.UTC(2025, 0, 1), isActive: true }] };
const calc = (events: AttendanceEventInput[], asOf: number, over: Partial<CalculationInput> = {}) =>
  calculateDailyAttendance({
    employeeUid: EMP, officeId: 'main', timezone: TZ, dates: [D1], calculationAsOfMs: asOf, events, eligibility: ACTIVE_ALWAYS, ...over,
  });
const day = (r: ReturnType<typeof calc>, date = D1) => r.summaries.find((s) => s.date === date)!;
const AFTER_D1 = at(D2, '12:00');
const AFTER_D2 = at('2026-03-12', '12:00');

// ===================================================================== acceptance cases

test('case A: four visits — presence 27 000 s, breaks 5 400 s, 4 check-ins and 4 check-outs', () => {
  const events = [
    IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '11:20'), OUT(D1, '13:00'), IN(D1, '14:00'), OUT(D1, '16:00'), IN(D1, '16:10'), OUT(D1, '18:00'),
  ];
  const s = day(calc(events, AFTER_D1));
  assert.equal(s.firstCheckInMs, at(D1, '09:00'));
  assert.equal(s.latestCheckOutMs, at(D1, '18:00'));
  assert.equal(s.confirmedPresenceSeconds, 27_000);
  assert.equal(s.confirmedBreakSeconds, 5_400);
  assert.deepEqual([s.checkInCount, s.checkOutCount], [4, 4]);
  assert.equal(s.status, 'COMPLETED_OBSERVED');
  assert.equal(s.dayClosed, true);
  assert.equal(s.openPresence, null);
  assert.equal(s.compat.status, 'OPEN', 'never FINALIZED: late events may still arrive');
});

test('case B: open presence is reported separately and never added to confirmed presence', () => {
  const events = [IN(D1, '09:00'), OUT(D1, '12:00'), IN(D1, '13:00')];
  const s = day(calc(events, at(D1, '15:00')));
  assert.equal(s.confirmedPresenceSeconds, 10_800);
  assert.equal(s.confirmedBreakSeconds, 3_600);
  assert.equal(s.openPresence!.sinceMs, at(D1, '13:00'));
  assert.equal(s.openPresence!.elapsedSecondsInDate, 7_200);
  assert.equal(s.presence.state, 'INSIDE');
  assert.equal(s.status, 'PROVISIONAL');
  assert.equal(s.dayClosed, false);
});

test('case C: a repeated check-in is reported and the earlier entry is NOT bridged (conservative policy)', () => {
  const r = calc([IN(D1, '09:00'), IN(D1, '09:05'), OUT(D1, '18:00')], AFTER_D1);
  const s = day(r);
  assert.equal(s.confirmedPresenceSeconds, 32_100, '09:05–18:00 only: no overlapping interval, no unproven 09:00–09:05');
  assert.deepEqual([s.repeatedCheckInCount, s.unmatchedCheckInCount], [1, 1]);
  assert.equal(s.firstCheckInMs, at(D1, '09:00'), 'the earliest verified arrival is still the first check-in');
  assert.equal(s.status, 'REVIEW_REQUIRED');
  assert.ok(s.reviewReasons.includes('REPEATED_TRANSITIONS'));
  assert.equal(r.intervals.filter((i) => i.kind === 'PRESENCE').length, 1);
});

test('case D: overnight presence is allocated to both local dates with no synthetic midnight events', () => {
  const events = [IN(D1, '23:00'), OUT(D2, '02:00')];
  const r = calc(events, AFTER_D2, { dates: [D1, D2] });
  const a = day(r, D1);
  const b = day(r, D2);
  assert.equal(a.confirmedPresenceSeconds, 3_600);
  assert.equal(b.confirmedPresenceSeconds, 7_200);
  assert.equal(b.carriedOverConfirmedSeconds, 7_200);
  assert.equal(b.carriedOverPresence, true);
  assert.equal(b.firstCheckInMs, null, 'carried-over presence is not a new arrival');
  assert.equal(b.checkInCount, 0);
  assert.equal(b.latestCheckOutMs, at(D2, '02:00'));
  assert.deepEqual([a.checkInCount, a.checkOutCount, b.checkOutCount], [1, 0, 1]);
  assert.equal(r.intervals.length, 1, 'one real interval; nothing was invented at midnight');
});

test('case E: no events is "no recorded attendance" with UNKNOWN presence, never absence', () => {
  const s = day(calc([], AFTER_D1));
  assert.equal(s.status, 'NO_RECORDED_EVENTS');
  assert.equal(s.presence.state, 'UNKNOWN');
  assert.equal(s.presence.basis, 'NONE');
  assert.deepEqual([s.confirmedPresenceSeconds, s.confirmedBreakSeconds, s.checkInCount, s.checkOutCount], [0, 0, 0, 0]);
  assert.equal(s.firstCheckInMs, null);
  assert.ok(!JSON.stringify(s).toLowerCase().includes('absent'));
});

// ===================================================================== structure and contract

test('summary identity, version, as-of and day length', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1));
  assert.deepEqual([s.employeeUid, s.officeId, s.date, s.timezone, s.calculationVersion, s.calculationAsOfMs], [EMP, 'main', D1, TZ, CALCULATION_VERSION, AFTER_D1]);
  assert.equal(s.dayLengthSeconds, 86_400);
  assert.equal(s.dayStartMs, at(D1, '00:00'));
});

test('input errors are explicit: invalid as-of, dates, timezone and scope', () => {
  const base = { employeeUid: EMP, officeId: 'main', timezone: TZ, dates: [D1], calculationAsOfMs: AFTER_D1, events: [] };
  const code = (over: object) => { try { calculateDailyAttendance({ ...base, ...over } as CalculationInput); return 'none'; } catch (e) { return (e as CalculationInputError).code; } };
  assert.equal(code({ calculationAsOfMs: 0 }), 'INVALID_AS_OF');
  assert.equal(code({ calculationAsOfMs: 1.5 }), 'INVALID_AS_OF');
  assert.equal(code({ dates: [] }), 'INVALID_DATES');
  assert.equal(code({ dates: ['2026-02-30'] }), 'INVALID_DATES');
  assert.equal(code({ dates: [D1, D1] }), 'INVALID_DATES');
  assert.equal(code({ timezone: 'Mars/Phobos' }), 'INVALID_TIMEZONE');
  assert.equal(code({ employeeUid: '' }), 'INVALID_SCOPE');
});

test('open outside: time after the latest departure without an arrival is reported, never a break', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '12:00')], at(D1, '15:00')));
  assert.equal(s.confirmedPresenceSeconds, 10_800);
  assert.equal(s.confirmedBreakSeconds, 0);
  assert.equal(s.openOutside!.elapsedSecondsInDate, 10_800);
  assert.equal(s.presence.state, 'OUTSIDE');
});

test('missing check-out: the open interval is never closed or counted as completed', () => {
  const s = day(calc([IN(D1, '09:00')], AFTER_D1));
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.notEqual(s.openPresence, null);
  assert.equal(s.latestCheckOutMs, null, 'a missing exit is never fabricated');
  assert.equal(s.status, 'PROVISIONAL');
});

test('missing check-in: an orphan check-out is unmatched, counts nothing and starts no break', () => {
  const s = day(calc([OUT(D1, '12:00'), IN(D1, '13:00'), OUT(D1, '14:00')], AFTER_D1));
  assert.equal(s.unmatchedCheckOutCount, 1);
  assert.equal(s.confirmedPresenceSeconds, 3_600);
  assert.equal(s.confirmedBreakSeconds, 0, 'the outside time after an orphan exit is not corroborated');
  assert.equal(s.status, 'INCOMPLETE');
  assert.equal(s.compat.status, 'INCOMPLETE');
});

test('repeated check-out: the second is unmatched and no break is counted across the ambiguity', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), OUT(D1, '10:30'), IN(D1, '11:00'), OUT(D1, '12:00')], AFTER_D1));
  assert.equal(s.repeatedCheckOutCount, 1);
  assert.equal(s.unmatchedCheckOutCount, 1);
  assert.equal(s.confirmedPresenceSeconds, 7_200);
  assert.equal(s.confirmedBreakSeconds, 0);
  assert.equal(s.status, 'REVIEW_REQUIRED');
});

test('multiple breaks are summed and only outside time between a departure and the NEXT arrival counts', () => {
  const s = day(calc([IN(D1, '08:00'), OUT(D1, '10:00'), IN(D1, '10:30'), OUT(D1, '12:00'), IN(D1, '12:45'), OUT(D1, '17:00')], AFTER_D1));
  assert.equal(s.confirmedBreakSeconds, 30 * 60 + 45 * 60);
  assert.equal(s.confirmedPresenceSeconds, (2 * 60 + 90 + 255) * 60);
});

// ===================================================================== ordering, duplicates, ambiguity, time

test('unordered input gives the identical result; the input is not mutated', () => {
  const events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '11:20'), OUT(D1, '13:00')];
  const frozen = JSON.stringify(events);
  const a = calc(events, AFTER_D1);
  const b = calc([...events].reverse(), AFTER_D1);
  const c = calc([events[2], events[0], events[3], events[1]], AFTER_D1);
  assert.deepEqual(a, b);
  assert.deepEqual(a, c);
  assert.equal(JSON.stringify(events), frozen);
});

test('identical duplicate UUIDs are counted once; totals do not change', () => {
  const e = [IN(D1, '09:00'), OUT(D1, '11:00')];
  const once = calc(e, AFTER_D1);
  const twice = calc([...e, { ...e[0] }, { ...e[1] }, { ...e[1] }], AFTER_D1);
  assert.equal(day(twice).confirmedPresenceSeconds, day(once).confirmedPresenceSeconds);
  assert.deepEqual([day(twice).checkInCount, day(twice).checkOutCount], [1, 1]);
  assert.equal(day(twice).duplicateEventCount, 3);
  assert.equal(twice.diagnostics.duplicateEventIds.length, 2);
});

test('conflicting content for one UUID excludes every copy and requires review', () => {
  const a = IN(D1, '09:00');
  const conflicting = { ...a, detectedAtMs: at(D1, '09:30') };
  const r = calc([a, conflicting, OUT(D1, '11:00')], AFTER_D1);
  const s = day(r);
  assert.deepEqual(r.diagnostics.conflictingEventIds, [a.id]);
  assert.equal(s.confirmedPresenceSeconds, 0, 'a conflicted event never forms an interval');
  assert.equal(s.unmatchedCheckOutCount, 1);
  assert.equal(s.conflictingEventCount, 2);
  assert.equal(s.status, 'REVIEW_REQUIRED');
  assert.ok(s.reviewReasons.includes('CONFLICTING_EVENT_CONTENT'));
});

test('equal timestamps with opposite types are ambiguous: not paired, not guessed, and they block pairing through them', () => {
  const i = IN(D1, '09:00');
  const o = OUT(D1, '10:00');
  const a1 = IN(D1, '12:00');
  const a2 = OUT(D1, '12:00');
  const r = calc([i, o, a1, a2, IN(D1, '13:00'), OUT(D1, '14:00')], AFTER_D1);
  const s = day(r);
  assert.equal(s.ambiguousEventCount, 2);
  assert.deepEqual(r.diagnostics.ambiguousEventIds, [a1.id, a2.id].sort());
  assert.equal(s.confirmedPresenceSeconds, 3_600 + 3_600);
  assert.equal(s.confirmedBreakSeconds, 0, 'the ambiguous pair blocks the break');
  assert.ok(s.reviewReasons.includes('AMBIGUOUS_TIMESTAMPS'));
});

test('equal timestamps of the same type are repeated transitions with a deterministic representative', () => {
  const a = IN(D1, '09:00', { id: '00000000-0000-4000-8000-0000000000aa' });
  const b = IN(D1, '09:00', { id: '00000000-0000-4000-8000-0000000000bb' });
  const o = OUT(D1, '10:00');
  const x = calc([a, b, o], AFTER_D1);
  const y = calc([b, o, a], AFTER_D1);
  assert.deepEqual(x, y);
  assert.equal(day(x).confirmedPresenceSeconds, 3_600);
  assert.equal(day(x).repeatedCheckInCount, 1);
});

test('future events (after calculationAsOf) are excluded and flagged; delayed delivery is honoured as-of', () => {
  const late = IN(D1, '09:00', { receivedAtMs: at(D2, '08:00') }); // detected on D1, received the next day
  const out = OUT(D1, '11:00');
  const future = IN(D1, '16:00');
  const early = calc([late, out, future], at(D1, '12:00'));
  assert.deepEqual(early.diagnostics.notYetReceivedEventIds, [late.id], 'not yet received at that moment');
  assert.deepEqual(early.diagnostics.futureEventIds, [future.id]);
  assert.equal(day(early).confirmedPresenceSeconds, 0);
  assert.equal(day(early).futureEventCount, 1);
  assert.ok(day(early).reviewReasons.includes('FUTURE_EVENTS'));
  const recalculated = calc([late, out], AFTER_D1);
  assert.equal(day(recalculated).confirmedPresenceSeconds, 7_200, 'a late event simply changes a later recalculation');
});

test('invalid events are excluded without throwing; foreign employee/office events are ignored', () => {
  const bad = [
    { ...IN(D1, '09:00'), detectedAtMs: -5 }, { ...IN(D1, '09:00'), detectedAtMs: Number.NaN }, { ...IN(D1, '09:00'), detectedAtMs: 1.5 },
    { ...IN(D1, '09:00'), type: 'CHECK_SIDEWAYS' }, { ...IN(D1, '09:00'), officeConfigVersion: 0 }, { ...IN(D1, '09:00'), id: '' },
  ];
  const foreign = [IN(D1, '09:00', { employeeUid: 'emp-2' }), IN(D1, '09:00', { officeId: 'branch' })];
  const r = calc([...bad, ...foreign, IN(D1, '10:00'), OUT(D1, '11:00')], AFTER_D1);
  assert.equal(r.diagnostics.invalidEventIds.length, 6);
  assert.equal(r.diagnostics.foreignEventCount, 2);
  assert.equal(day(r).confirmedPresenceSeconds, 3_600);
});

test('negative durations are impossible: a check-out before its check-in is unmatched, never subtracted', () => {
  const s = day(calc([OUT(D1, '09:00'), IN(D1, '10:00')], AFTER_D1));
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.ok(s.confirmedPresenceSeconds >= 0 && s.confirmedBreakSeconds >= 0);
});

// ===================================================================== initial presence and grading

test('initial presence is observed, not a verified arrival, and never confirmed attendance', () => {
  const s = day(calc([initial(D1, '09:00'), OUT(D1, '12:00')], AFTER_D1));
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.equal(s.observedPresenceSeconds, 10_800);
  assert.equal(s.firstCheckInMs, null, 'INITIAL_PRESENCE is not a verified physical arrival');
  assert.equal(s.firstObservedPresenceMs, at(D1, '09:00'));
  assert.equal(s.initialPresenceCount, 1);
  assert.equal(s.status, 'COMPLETED_OBSERVED');
  assert.equal(s.latestCheckOutMs, at(D1, '12:00'));
});

test('a boot reconciliation departure ends an interval as observed, not confirmed', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '12:00', { source: 'BOOT_RECONCILIATION', classification: 'RECONCILIATION' })], AFTER_D1));
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.equal(s.observedPresenceSeconds, 10_800);
  assert.equal(s.latestCheckOutMs, null, 'a reconciliation is not a verified departure');
});

test('flag classification: informational vs undermining vs unknown', () => {
  assert.equal(classifyFlag('LATE_DELIVERY'), 'INFORMATIONAL');
  for (const f of ['CLOCK_AHEAD', 'UNVERIFIED_OFFICE_VERSION', 'STALE_OFFICE_VERSION', 'LOCATION_INCONSISTENT', 'LOW_ACCURACY', 'UNVERIFIED_EMPLOYEE_ELIGIBILITY', 'ELIGIBILITY_TRANSITION_NEARBY', 'LATE_UPLOAD_AFTER_DEVICE_REVOCATION']) {
    assert.equal(classifyFlag(f), 'UNDERMINING', f);
  }
  assert.equal(classifyFlag('SOMETHING_NEW'), 'UNDERMINING', 'unknown flags fail safe');
});

test('LATE_DELIVERY is informational: the event stays confirmed', () => {
  const s = day(calc([IN(D1, '09:00', { validationFlags: ['LATE_DELIVERY'] }), OUT(D1, '10:00', { validationFlags: ['LATE_DELIVERY'] })], AFTER_D1));
  assert.equal(s.confirmedPresenceSeconds, 3_600);
  assert.equal(s.flaggedEventCount, 0);
});

test('every undermining flag keeps the interval OUT of confirmed totals, is counted, and requires review', () => {
  for (const flag of ['CLOCK_AHEAD', 'UNVERIFIED_OFFICE_VERSION', 'STALE_OFFICE_VERSION', 'LOCATION_INCONSISTENT', 'LOW_ACCURACY', 'UNVERIFIED_EMPLOYEE_ELIGIBILITY', 'ELIGIBILITY_TRANSITION_NEARBY', 'LATE_UPLOAD_AFTER_DEVICE_REVOCATION', 'BRAND_NEW_FLAG']) {
    const s = day(calc([
      IN(D1, '09:00', { validationStatus: 'FLAGGED', validationFlags: [flag] }), OUT(D1, '10:00'),
    ], AFTER_D1));
    assert.equal(s.confirmedPresenceSeconds, 0, flag);
    assert.equal(s.unverifiedPresenceSeconds, 3_600, flag);
    assert.equal(s.flaggedEventCount, 1, flag);
    assert.equal(s.status, 'REVIEW_REQUIRED', flag);
    assert.equal(s.firstCheckInMs, null, `${flag}: a flagged arrival is not a verified arrival`);
  }
});

test('a FLAGGED status or an unreliable/inconsistent location check also undermines, even without a named flag', () => {
  const flaggedNoFlags = day(calc([IN(D1, '09:00', { validationStatus: 'FLAGGED' }), OUT(D1, '10:00')], AFTER_D1));
  assert.equal(flaggedNoFlags.confirmedPresenceSeconds, 0);
  for (const lc of ['INCONSISTENT', 'UNRELIABLE']) {
    const s = day(calc([IN(D1, '09:00', { locationCheck: lc }), OUT(D1, '10:00')], AFTER_D1));
    assert.equal(s.confirmedPresenceSeconds, 0, lc);
  }
  const weird = day(calc([IN(D1, '09:00', { validationStatus: 'MAYBE' }), OUT(D1, '10:00')], AFTER_D1));
  assert.equal(weird.confirmedPresenceSeconds, 0);
});

test('a flagged event is never silently bridged: a flagged check-out cannot confirm a verified check-in', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00', { validationStatus: 'FLAGGED', validationFlags: ['LOW_ACCURACY'] })], AFTER_D1));
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.equal(s.unverifiedPresenceSeconds, 3_600);
});

test('unverified ends never produce a confirmed break', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), IN(D1, '11:00', { validationStatus: 'FLAGGED', validationFlags: ['STALE_OFFICE_VERSION'] }), OUT(D1, '12:00')], AFTER_D1));
  assert.equal(s.confirmedBreakSeconds, 0);
  assert.equal(s.unconfirmedOutsideSeconds, 3_600);
});

test('unknown combinations of source/classification are never verified', () => {
  const s = day(calc([IN(D1, '09:00', { classification: 'TELEPORT' }), OUT(D1, '10:00')], AFTER_D1));
  assert.equal(s.confirmedPresenceSeconds, 0);
});

test('stale and unverified office configurations: incompatible versions are never bridged, equal geometry is', () => {
  const geo = (lat: number) => ({ latitude: lat, longitude: 73.85, radiusMeters: 150 });
  const evs = () => [IN(D1, '09:00', { officeConfigVersion: 1 }), OUT(D1, '10:00', { officeConfigVersion: 2 })];
  const none = day(calc(evs(), AFTER_D1));
  assert.equal(none.confirmedPresenceSeconds, 0, 'no geometry context: never bridged');
  assert.equal(none.unmatchedCheckInCount + none.unmatchedCheckOutCount, 2);
  const moved = day(calc(evs(), AFTER_D1, { officeVersions: { 1: geo(18.5), 2: geo(18.6) } }));
  assert.equal(moved.confirmedPresenceSeconds, 0, 'the office moved: never bridged');
  const same = day(calc(evs(), AFTER_D1, { officeVersions: { 1: geo(18.5), 2: geo(18.5) } }));
  assert.equal(same.confirmedPresenceSeconds, 3_600, 'a version bump with identical geometry is compatible');
});

// ===================================================================== historical employee eligibility

test('without an eligibility timeline nothing is ever confirmed (eligibility is never fabricated)', () => {
  const events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '12:00'), OUT(D1, '13:00')];
  for (const eligibility of [undefined, null, { provenance: 'BASELINE', transitions: [] } as unknown as EligibilityTimeline]) {
    const r = calc(events, AFTER_D1, { eligibility });
    const s = day(r);
    assert.equal(s.confirmedPresenceSeconds, 0);
    assert.equal(s.confirmedBreakSeconds, 0);
    assert.equal(s.unverifiedPresenceSeconds, 10_800);
    assert.equal(s.status, 'REVIEW_REQUIRED');
    assert.equal(r.diagnostics.eligibilityTimelineValid, false);
  }
});

test('events accepted BEFORE verified history began (BASELINE) are unverified: ACCEPTED does not imply verified eligibility', () => {
  const baselineLater: EligibilityTimeline = { provenance: 'BASELINE', transitions: [{ effectiveAtMs: at(D2, '00:00'), isActive: true }] };
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D2, { eligibility: baselineLater }));
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.equal(s.unverifiedPresenceSeconds, 3_600);
  assert.equal(s.eligibilityUnverifiedEventCount, 2);
  assert.ok(s.reviewReasons.includes('ELIGIBILITY_UNVERIFIED'));
});

test('a PROVISIONED employee before account creation is ineligible (not unknown)', () => {
  const created: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [{ effectiveAtMs: at(D1, '12:00'), isActive: true }] };
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1, { eligibility: created }));
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.equal(s.ineligibleEventCount, 2);
});

test('known inactive period: events there are known-ineligible and contribute nothing', () => {
  const tl: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [
    { effectiveAtMs: Date.UTC(2025, 0, 1), isActive: true }, { effectiveAtMs: at(D1, '08:00'), isActive: false }, { effectiveAtMs: at(D1, '20:00'), isActive: true },
  ] };
  const r = calc([IN(D1, '09:00'), OUT(D1, '11:00')], AFTER_D1, { eligibility: tl });
  const s = day(r);
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.equal(s.ineligibleEventCount, 2);
  assert.equal(r.diagnostics.ineligibleEventIds.length, 2);
  assert.equal(s.status, 'REVIEW_REQUIRED');
  assert.ok(s.reviewReasons.includes('KNOWN_INELIGIBLE_EVENTS'));
});

test('an event ingestion flagged as NEAR a transition is kept as unverified, never dropped as known-ineligible', () => {
  const created: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [{ effectiveAtMs: at(D1, '12:00'), isActive: true }] };
  // Detected 30 s "before" the account existed (device clock slightly behind): ingestion accepted it WITH the nearby flag.
  const near = IN(D1, '11:59', { validationStatus: 'FLAGGED', validationFlags: ['ELIGIBILITY_TRANSITION_NEARBY'] });
  const r = calc([near, OUT(D1, '13:00')], AFTER_D1, { eligibility: created });
  const s = day(r);
  assert.equal(r.diagnostics.ineligibleEventIds.length, 0, 'not dropped');
  assert.equal(s.ineligibleEventCount, 0);
  assert.equal(s.eligibilityUnverifiedEventCount, 1);
  assert.equal(s.confirmedPresenceSeconds, 0, 'and it never becomes confirmed');
  assert.ok(s.reviewReasons.includes('ELIGIBILITY_UNVERIFIED'));
  assert.ok(!s.reviewReasons.includes('KNOWN_INELIGIBLE_EVENTS'), 'no misleading "known ineligible" reason');
  // Without the flag the same detection IS known-ineligible (unchanged behaviour).
  const plain = calc([IN(D1, '11:59'), OUT(D1, '13:00')], AFTER_D1, { eligibility: created });
  assert.equal(day(plain).ineligibleEventCount, 1);
});

test('eligibility transition during presence: known-inactive time is not counted and no check-out is invented', () => {
  const tl: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [
    { effectiveAtMs: Date.UTC(2025, 0, 1), isActive: true }, { effectiveAtMs: at(D1, '12:00'), isActive: false }, { effectiveAtMs: at(D1, '18:00'), isActive: true },
  ] };
  // In while active; the exit happens while inactive (known-ineligible event, excluded). The interval stays OPEN and ends at the eligibility boundary.
  const open = day(calc([IN(D1, '10:00'), OUT(D1, '13:00')], at(D1, '19:00'), { eligibility: tl }));
  assert.equal(open.confirmedPresenceSeconds, 0);
  assert.equal(open.latestCheckOutMs, null);
  assert.equal(open.openPresence!.elapsedSecondsInDate, 2 * 3600, '10:00–12:00 only: bounded by the eligibility change');
  assert.equal(open.openPresence!.endsAtEligibilityMs, at(D1, '12:00'));
  assert.equal(open.presence.state, 'UNKNOWN', 'reactivation does not assume the employee came back');
  // Both ends active but an inactive gap in between: only the part up to the gap is confirmed; later time is unverified; nothing inactive is counted.
  const spanning = day(calc([IN(D1, '10:00'), OUT(D1, '19:00')], AFTER_D1, { eligibility: tl }));
  assert.equal(spanning.confirmedPresenceSeconds, 2 * 3600);
  assert.equal(spanning.ineligiblePresenceSeconds, 6 * 3600);
  assert.equal(spanning.unverifiedPresenceSeconds, 3600, '18:00–19:00 is after the gap: presence there is not established');
  assert.equal(spanning.eligibilityGapCount, 1);
  assert.ok(spanning.reviewReasons.includes('ELIGIBILITY_GAP'));
});

test('a break straddling an eligibility change is never confirmed', () => {
  const tl: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [
    { effectiveAtMs: Date.UTC(2025, 0, 1), isActive: true }, { effectiveAtMs: at(D1, '10:30'), isActive: false }, { effectiveAtMs: at(D1, '10:45'), isActive: true },
  ] };
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), IN(D1, '11:00'), OUT(D1, '12:00')], AFTER_D1, { eligibility: tl }));
  assert.equal(s.confirmedBreakSeconds, 0);
  assert.ok(s.unconfirmedOutsideSeconds > 0);
});

test('detection before, at and after an eligibility transition (exact boundaries, inclusive effective time)', () => {
  const cut = at(D1, '12:00');
  const tl: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [{ effectiveAtMs: Date.UTC(2025, 0, 1), isActive: true }, { effectiveAtMs: cut, isActive: false }] };
  const run = (ms: number) => calc([ev('CHECK_IN', ms)], AFTER_D1, { eligibility: tl }).diagnostics.ineligibleEventIds.length;
  assert.equal(run(cut - 1), 0);
  assert.equal(run(cut), 1, 'effective from the transition instant, inclusive');
  assert.equal(run(cut + 1), 1);
});

// ===================================================================== time zones

test('an outside interval that spans midnight is counted on NEITHER local date (it lies outside both attendance windows)', () => {
  // Changed expectation (was 7200 / 3600): the 22:00 -> 01:00 gap is after the last attendance of D1 and before the first attendance of D2.
  const r = calc([IN(D1, '20:00'), OUT(D1, '22:00'), IN(D2, '01:00'), OUT(D2, '03:00')], AFTER_D2, { dates: [D1, D2] });
  assert.equal(day(r, D1).confirmedBreakSeconds, 0);
  assert.equal(day(r, D2).confirmedBreakSeconds, 0);
  assert.equal(day(r, D1).confirmedPresenceSeconds, 2 * 3600);
  assert.equal(day(r, D2).confirmedPresenceSeconds, 2 * 3600);
});

test('local midnight boundaries: an event at 00:00 belongs to the new date; one second earlier to the old', () => {
  const justBefore = at(D1, '23:59', 59);
  const midnight = at(D2, '00:00');
  const r = calc([ev('CHECK_IN', justBefore), ev('CHECK_OUT', midnight)], AFTER_D2, { dates: [D1, D2] });
  assert.equal(localDateOf(justBefore, TZ), D1);
  assert.equal(localDateOf(midnight, TZ), D2);
  assert.equal(day(r, D1).confirmedPresenceSeconds, 1);
  assert.equal(day(r, D2).confirmedPresenceSeconds, 0);
  assert.deepEqual([day(r, D1).checkInCount, day(r, D2).checkOutCount], [1, 1]);
});

test('UTC and local dates differ: 19:00 UTC on the 10th is 00:30 local on the 11th', () => {
  assert.equal(localDateOf(Date.UTC(2026, 2, 10, 19, 0), TZ), D2);
  assert.equal(localDateOf(Date.UTC(2026, 2, 10, 18, 29), TZ), D1);
});

test('month, year and leap-day boundaries', () => {
  assert.deepEqual(['2028-02-29', '2027-02-29', '2026-13-01', '2026-00-10'].map(isValidDate), [true, false, false, false]);
  const cases: Array<[string, string]> = [['2026-01-31', '2026-02-01'], ['2025-12-31', '2026-01-01'], ['2028-02-28', '2028-02-29'], ['2028-02-29', '2028-03-01']];
  for (const [a, b] of cases) {
    const r = calc([IN(a, '22:00'), OUT(b, '01:00')], at(b, '12:00') + 86_400_000, { dates: [a, b] });
    assert.equal(day(r, a).confirmedPresenceSeconds, 7_200, a);
    assert.equal(day(r, b).confirmedPresenceSeconds, 3_600, b);
    assert.equal(day(r, a).dayLengthSeconds, 86_400);
  }
  assert.equal(dayBounds('2028-02-29', TZ).endMs - dayBounds('2028-02-29', TZ).startMs, 86_400_000);
});

test('a DST zone: the day lengths are 23 and 25 hours and durations never exceed them', () => {
  const ny = 'America/New_York';
  assert.equal((dayBounds('2026-03-08', ny).endMs - dayBounds('2026-03-08', ny).startMs) / 3_600_000, 23);
  assert.equal((dayBounds('2026-11-01', ny).endMs - dayBounds('2026-11-01', ny).startMs) / 3_600_000, 25);
  const s = day(calc([ev('CHECK_IN', dayBounds('2026-03-08', ny).startMs), ev('CHECK_OUT', dayBounds('2026-03-09', ny).startMs)], dayBounds('2026-03-10', ny).startMs, { timezone: ny, dates: ['2026-03-08'] }), '2026-03-08');
  assert.equal(s.dayLengthSeconds, 23 * 3600);
  assert.equal(s.confirmedPresenceSeconds, 23 * 3600);
});

// ===================================================================== determinism, scale, invariants

test('large collections: 20 000 events calculate deterministically and quickly', () => {
  const events: AttendanceEventInput[] = [];
  const base = at(D1, '00:00');
  for (let i = 0; i < 10_000; i++) {
    events.push(ev('CHECK_IN', base + i * 8_000));
    events.push(ev('CHECK_OUT', base + i * 8_000 + 4_000));
  }
  const started = Date.now();
  const r = calc(events, base + 100 * 86_400_000, { dates: [D1, D2] });
  assert.ok(Date.now() - started < 5_000, 'completes in a bounded time');
  assert.equal(r.intervals.filter((i) => i.kind === 'PRESENCE').length, 10_000);
  assert.equal(day(r, D1).confirmedPresenceSeconds + day(r, D2).confirmedPresenceSeconds, 40_000);
  assert.deepEqual(r, calc([...events].reverse(), base + 100 * 86_400_000, { dates: [D1, D2] }));
});

test('recalculating the same input is identical (deterministic)', () => {
  const events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '12:00')];
  assert.deepEqual(calc(events, AFTER_D1), calc(events, AFTER_D1));
});

/** A small seeded PRNG so the property tests are reproducible. */
function prng(seed: number) {
  let s = seed >>> 0;
  return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 2 ** 32; };
}
function randomScenario(seed: number) {
  const rnd = prng(seed);
  const base = at('2026-03-09', '00:00');
  const events: AttendanceEventInput[] = [];
  const count = Math.floor(rnd() * 24);
  const flags = ['LATE_DELIVERY', 'CLOCK_AHEAD', 'STALE_OFFICE_VERSION', 'LOW_ACCURACY', 'UNVERIFIED_EMPLOYEE_ELIGIBILITY'];
  for (let i = 0; i < count; i++) {
    const t = base + Math.floor(rnd() * 3 * 86_400_000);
    const flagged = rnd() < 0.2;
    events.push(ev(rnd() < 0.5 ? 'CHECK_IN' : 'CHECK_OUT', rnd() < 0.15 ? Math.floor(t / 60_000) * 60_000 : t, {
      source: rnd() < 0.15 ? 'INITIAL_LOCATION_CHECK' : 'GEOFENCE_TRANSITION',
      classification: rnd() < 0.15 ? 'INITIAL_PRESENCE' : 'BOUNDARY_TRANSITION',
      validationStatus: flagged ? 'FLAGGED' : 'ACCEPTED', validationFlags: flagged ? [flags[Math.floor(rnd() * flags.length)]] : [],
      officeConfigVersion: rnd() < 0.2 ? 2 : 1,
    }));
  }
  const transitions: { effectiveAtMs: number; isActive: boolean }[] = [{ effectiveAtMs: base - 86_400_000, isActive: true }];
  let state = true;
  for (let i = 0; i < Math.floor(rnd() * 4); i++) { state = !state; transitions.push({ effectiveAtMs: base + Math.floor(rnd() * 3 * 86_400_000), isActive: state }); }
  return { events, transitions, asOf: base + Math.floor((1 + rnd() * 3) * 86_400_000) };
}
const DATES = ['2026-03-09', '2026-03-10', '2026-03-11', '2026-03-12'];

test('property: durations are non-negative, intervals never overlap, and a day never exceeds its own length', () => {
  for (let seed = 1; seed <= 300; seed++) {
    const { events, transitions, asOf } = randomScenario(seed);
    const r = calc(events, asOf, { dates: DATES, eligibility: { provenance: 'PROVISIONED', transitions } });
    const sorted = [...r.intervals].sort((a, b) => a.startMs - b.startMs);
    for (let i = 0; i < sorted.length; i++) {
      assert.ok(sorted[i].endMs > sorted[i].startMs, `seed ${seed}: interval has a positive length`);
      if (i > 0) assert.ok(sorted[i].startMs >= sorted[i - 1].endMs, `seed ${seed}: intervals overlap`);
      assert.ok(sorted[i].endMs <= asOf, `seed ${seed}: an interval extends beyond calculationAsOf`);
    }
    for (const s of r.summaries) {
      const parts = [s.confirmedPresenceSeconds, s.observedPresenceSeconds, s.unverifiedPresenceSeconds, s.ineligiblePresenceSeconds, s.confirmedBreakSeconds, s.unconfirmedOutsideSeconds];
      for (const p of parts) assert.ok(p >= 0, `seed ${seed}: negative duration`);
      assert.ok(parts.reduce((a, b) => a + b, 0) <= s.dayLengthSeconds, `seed ${seed} ${s.date}: more time than the day contains`);
      assert.ok(s.carriedOverConfirmedSeconds <= s.confirmedPresenceSeconds);
      if (s.openPresence) assert.ok(s.openPresence.elapsedSecondsInDate >= 0 && s.openPresence.elapsedSecondsInDate <= s.dayLengthSeconds);
      assert.notEqual(s.status === 'NO_RECORDED_EVENTS' && s.confirmedPresenceSeconds > 0, true);
    }
  }
});

test('property: input order never changes the result; identical retries never change totals', () => {
  for (let seed = 1; seed <= 150; seed++) {
    const { events, transitions, asOf } = randomScenario(seed);
    const opts = { dates: DATES, eligibility: { provenance: 'PROVISIONED' as const, transitions } };
    const base = calc(events, asOf, opts);
    const rnd = prng(seed * 7919);
    const shuffled = [...events].sort(() => rnd() - 0.5);
    assert.deepEqual(calc(shuffled, asOf, opts), base, `seed ${seed}: order changed the result`);
    const withRetries = calc([...events, ...events.filter((_, i) => i % 3 === 0).map((e) => ({ ...e }))], asOf, opts);
    const strip = (r: ReturnType<typeof calc>) => r.summaries.map((s) => ({ ...s, duplicateEventCount: 0 }));
    assert.deepEqual(strip(withRetries), strip(base), `seed ${seed}: retries changed the totals`);
  }
});

test('property: unknown eligibility can never silently become confirmed presence or a confirmed break', () => {
  for (let seed = 1; seed <= 150; seed++) {
    const { events, asOf } = randomScenario(seed);
    for (const eligibility of [undefined, { provenance: 'BASELINE' as const, transitions: [{ effectiveAtMs: asOf + 86_400_000, isActive: true }] }]) {
      const r = calc(events, asOf, { dates: DATES, eligibility });
      for (const s of r.summaries) {
        assert.equal(s.confirmedPresenceSeconds, 0, `seed ${seed}`);
        assert.equal(s.confirmedBreakSeconds, 0, `seed ${seed}`);
        assert.equal(s.firstCheckInMs, null, `seed ${seed}: an arrival with unknown eligibility is not verified`);
      }
    }
  }
});

test('property: a flagged event never contributes to confirmed totals', () => {
  for (let seed = 1; seed <= 150; seed++) {
    const { events, transitions, asOf } = randomScenario(seed);
    const allFlagged = events.map((e) => ({ ...e, validationStatus: 'FLAGGED', validationFlags: ['LOCATION_INCONSISTENT'] }));
    const r = calc(allFlagged, asOf, { dates: DATES, eligibility: { provenance: 'PROVISIONED', transitions } });
    for (const s of r.summaries) {
      assert.equal(s.confirmedPresenceSeconds, 0);
      assert.equal(s.confirmedBreakSeconds, 0);
      assert.equal(s.observedPresenceSeconds, 0);
    }
  }
});

test('employee and office isolation: another employee or office never changes this result', () => {
  const mine = [IN(D1, '09:00'), OUT(D1, '11:00')];
  const noise = [
    IN(D1, '09:30', { employeeUid: 'emp-2' }), OUT(D1, '09:40', { employeeUid: 'emp-2' }),
    IN(D1, '09:10', { officeId: 'branch' }), OUT(D1, '09:20', { officeId: 'branch' }),
  ];
  assert.deepEqual(calc([...mine, ...noise], AFTER_D1).summaries, calc(mine, AFTER_D1).summaries);
});

test('Task 13: late uploads from a revoked device are excluded from verified totals and send the day to review', () => {
  const late = { validationStatus: 'FLAGGED', validationFlags: ['LATE_UPLOAD_AFTER_DEVICE_REVOCATION'] };
  const s = day(calc([
    IN(D1, '09:00'), OUT(D1, '10:00'), // verified hour from the authorized device
    IN(D1, '11:00', late), OUT(D1, '13:00', late), // late flush from the revoked device
  ], AFTER_D1));
  assert.equal(s.confirmedPresenceSeconds, 3_600, 'only the authorized device counts as confirmed');
  assert.equal(s.unverifiedPresenceSeconds, 7_200);
  assert.equal(s.flaggedEventCount, 2);
  assert.equal(s.status, 'REVIEW_REQUIRED');
});

// ===================================================================== business rules: outside time lies BETWEEN attendance of the same date
const E1 = '2026-12-08';
const E2 = '2026-12-09';
const E0 = '2026-12-04';
const calc2 = (events: AttendanceEventInput[], asOf: number, dates = [E1, E2]) => calc(events, asOf, { dates });

test('8 Dec production fixture (second precision): office 32 101 s, outside 2 939 s, nothing from the nights', () => {
  const events = [
    OUT(E0, '17:30'), // an older check-out: the gap to the 8 Dec check-in must not leak onto 8 Dec
    IN(E1, '07:52', { detectedAtMs: at(E1, '07:52', 11) + 600 }), OUT(E1, '12:50', { detectedAtMs: at(E1, '12:50', 43) }),
    IN(E1, '13:39', { detectedAtMs: at(E1, '13:39', 42) }), OUT(E1, '17:36', { detectedAtMs: at(E1, '17:36', 12) }),
    IN(E2, '07:57', { detectedAtMs: at(E2, '07:57', 17) }),
  ];
  const r = calc2(events, at(E2, '08:22', 30));
  const a = day(r, E1);
  assert.equal(a.confirmedPresenceSeconds, 32_101); // 4:58:31.4 -> 17 911 s (sub-second part floored) + 3:56:30 -> 14 190 s; 8h55m
  assert.equal(a.confirmedBreakSeconds, 2_939); // 12:50:43 -> 13:39:42 = 48:59 -> 49m
  assert.equal(a.unconfirmedOutsideSeconds, 0);
  assert.equal(a.openOutside, null);
  assert.equal(a.dayClosed, true);
  assert.equal(a.status, 'COMPLETED_OBSERVED');
  assert.deepEqual(r.intervals.filter((i) => i.kind === 'PRESENCE').map((i) => [i.startMs, i.endMs]), [
    [at(E1, '07:52', 11) + 600, at(E1, '12:50', 43)], [at(E1, '13:39', 42), at(E1, '17:36', 12)],
  ]);
});

test('8 Dec production fixture (minute aligned): office 8h55m = 32 100 s, outside 49 min = 2 940 s', () => {
  const r = calc2([IN(E1, '07:52'), OUT(E1, '12:50'), IN(E1, '13:39'), OUT(E1, '17:36')], at(E2, '09:00'));
  assert.equal(day(r, E1).confirmedPresenceSeconds, 4 * 3600 + 58 * 60 + 3 * 3600 + 57 * 60); // 17 880 + 14 220
  assert.equal(day(r, E1).confirmedPresenceSeconds, 32_100);
  assert.equal(day(r, E1).confirmedBreakSeconds, 2_940);
});

test('9 Dec production fixture: first check-in 07:57:17 -> completed outside 0, open presence about 25 min, no open outside', () => {
  const events = [
    IN(E1, '07:52'), OUT(E1, '17:36'),
    IN(E2, '07:57', { detectedAtMs: at(E2, '07:57', 17) }),
  ];
  const s = day(calc2(events, at(E2, '08:22', 30)), E2);
  assert.equal(s.confirmedBreakSeconds, 0, 'was 28 637 (00:00 -> 07:57:17)');
  assert.equal(s.unconfirmedOutsideSeconds, 0);
  assert.equal(s.confirmedPresenceSeconds, 0);
  assert.equal(s.openPresence!.elapsedSecondsInDate, 25 * 60 + 13);
  assert.equal(s.openOutside, null);
  assert.equal(s.presence.state, 'INSIDE');
  assert.equal(s.status, 'PROVISIONAL');
  assert.equal(s.firstCheckInMs, at(E2, '07:57', 17));
});

test('previous-day check-out to today first check-in: the gap is counted on neither date', () => {
  const r = calc2([IN(E1, '09:00'), OUT(E1, '17:00'), IN(E2, '09:00'), OUT(E2, '12:00')], at('2026-12-10', '12:00'));
  assert.equal(day(r, E1).confirmedBreakSeconds, 0);
  assert.equal(day(r, E2).confirmedBreakSeconds, 0);
  assert.equal(day(r, E1).confirmedPresenceSeconds, 8 * 3600);
  assert.equal(day(r, E2).confirmedPresenceSeconds, 3 * 3600);
});

test('a single completed visit has zero outside time', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '17:00')], AFTER_D1));
  assert.deepEqual([s.confirmedPresenceSeconds, s.confirmedBreakSeconds, s.unconfirmedOutsideSeconds], [28_800, 0, 0]);
});

test('multiple visits: outside is the sum of the gaps between them only', () => {
  const s = day(calc([IN(D1, '08:00'), OUT(D1, '10:00'), IN(D1, '10:30'), OUT(D1, '12:00'), IN(D1, '13:15'), OUT(D1, '15:00')], AFTER_D1));
  assert.equal(s.confirmedBreakSeconds, (30 + 75) * 60);
  assert.equal(s.confirmedPresenceSeconds, (120 + 90 + 105) * 60);
});

test('first check-in late in the day: nothing before it counts', () => {
  const s = day(calc([IN(D1, '15:30'), OUT(D1, '16:00'), IN(D1, '16:20'), OUT(D1, '17:00')], AFTER_D1));
  assert.equal(s.confirmedBreakSeconds, 20 * 60);
  const only = day(calc([IN(D1, '15:30')], at(D1, '15:31')));
  assert.equal(only.confirmedBreakSeconds, 0);
});

test('no attendance at all: zero outside and not a touched date, even when a previous day ended outside', () => {
  const r = calc2([IN(E0, '09:00'), OUT(E0, '17:00')], at('2026-12-10', '12:00'));
  for (const d of [E1, E2]) {
    const s = day(r, d);
    assert.deepEqual([s.confirmedBreakSeconds, s.unconfirmedOutsideSeconds, s.confirmedPresenceSeconds], [0, 0, 0]);
    assert.equal(s.status, 'NO_RECORDED_EVENTS');
  }
  assert.equal(day(r, E1).openOutside!.sinceMs, at(E0, '17:00'), 'being outside is still reported, provisionally');
  assert.equal(day(calc([], AFTER_D1)).confirmedBreakSeconds, 0);
});

test('ongoing inside session: elapsed time stays in openPresence, completed totals are untouched', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '11:30')], at(D1, '14:00')));
  assert.equal(s.confirmedPresenceSeconds, 7_200);
  assert.equal(s.confirmedBreakSeconds, 1_800);
  assert.equal(s.openPresence!.elapsedSecondsInDate, 9_000);
  assert.equal(s.openOutside, null);
});

test('ongoing outside after a check-out: reported as openOutside, never as a completed break', () => {
  const s = day(calc([IN(D1, '09:00'), OUT(D1, '12:00')], at(D1, '15:00')));
  assert.equal(s.confirmedBreakSeconds, 0);
  assert.equal(s.openOutside!.elapsedSecondsInDate, 3 * 3600);
  assert.equal(s.presence.state, 'OUTSIDE');
  const t = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), IN(D1, '10:30'), OUT(D1, '12:00')], at(D1, '15:00')));
  assert.equal(t.confirmedBreakSeconds, 1_800, 'only the closed gap');
  assert.equal(t.openOutside!.elapsedSecondsInDate, 3 * 3600);
});

test('final check-out followed by hours outside: not a completed break, on that day or the next', () => {
  const r = calc2([IN(E1, '09:00'), OUT(E1, '12:00'), IN(E1, '13:00'), OUT(E1, '15:00')], at(E2, '20:00'));
  assert.equal(day(r, E1).confirmedBreakSeconds, 3_600);
  assert.equal(day(r, E2).confirmedBreakSeconds, 0);
  assert.equal(day(r, E2).openOutside!.sinceMs, at(E1, '15:00'));
});

test('initial observed presence starts the window; outside after it is between attendance', () => {
  const r = calc([initial(D1, '09:00'), OUT(D1, '10:00'), IN(D1, '11:00'), OUT(D1, '12:00')], AFTER_D1);
  const s = day(r);
  assert.equal(s.observedPresenceSeconds, 3_600, 'the initial-presence interval is observed, not confirmed');
  assert.equal(s.confirmedPresenceSeconds, 3_600);
  // the gap is bounded by an observed event, so its tier is OBSERVED -> not a confirmed break, and it lies inside the window
  assert.equal(s.confirmedBreakSeconds + s.unconfirmedOutsideSeconds, 3_600);
});

test('missing and repeated transitions keep their review behaviour and never create outside time before/after attendance', () => {
  const missingOut = day(calc([IN(D1, '09:00'), IN(D1, '13:00'), OUT(D1, '17:00')], AFTER_D1));
  assert.equal(missingOut.confirmedBreakSeconds, 0);
  assert.ok(missingOut.reviewReasons.includes('REPEATED_TRANSITIONS'));
  const strayOut = day(calc([OUT(D1, '08:00'), IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1));
  assert.equal(strayOut.confirmedBreakSeconds, 0);
  assert.equal(strayOut.unmatchedCheckOutCount, 1);
});

test('offline / delayed / out-of-order delivery gives an identical result for any input order', () => {
  const events = [IN(E1, '07:52'), OUT(E1, '12:50'), IN(E1, '13:39'), OUT(E1, '17:36'), IN(E2, '07:57')];
  const base = calc2(events, at(E2, '08:22'));
  const shuffled = calc2([events[3], events[0], events[4], events[2], events[1]], at(E2, '08:22'));
  assert.deepEqual(shuffled.summaries, base.summaries);
  assert.equal(day(shuffled, E1).confirmedBreakSeconds, 2_940);
  const withoutLate = calc2([events[0], events[1], events[3]], at(E2, '08:22'));
  assert.equal(day(withoutLate, E1).confirmedBreakSeconds, 0, 'the late check-in arrives later: before it the day has no completed gap');
});

test('legitimate overnight session: presence is split across the dates and outside stays zero', () => {
  const r = calc2([IN(E1, '22:00'), OUT(E2, '06:00')], at('2026-12-10', '12:00'));
  assert.equal(day(r, E1).confirmedPresenceSeconds, 2 * 3600);
  assert.equal(day(r, E2).confirmedPresenceSeconds, 6 * 3600);
  assert.equal(day(r, E2).carriedOverPresence, true);
  assert.deepEqual([day(r, E1).confirmedBreakSeconds, day(r, E2).confirmedBreakSeconds], [0, 0]);
});

test('night shift with a break inside one date: the window starts at 00:00 when presence is carried in', () => {
  const r = calc2([IN(E1, '22:00'), OUT(E2, '02:00'), IN(E2, '02:30'), OUT(E2, '06:00')], at('2026-12-10', '12:00'));
  assert.equal(day(r, E1).confirmedBreakSeconds, 0);
  assert.equal(day(r, E2).confirmedBreakSeconds, 1_800);
  assert.equal(day(r, E2).confirmedPresenceSeconds, 2 * 3600 + 3.5 * 3600);
  // open overnight session carried into today: no outside at all
  const open = day(calc2([IN(E1, '22:00')], at(E2, '03:00')), E2);
  assert.equal(open.confirmedBreakSeconds, 0);
  assert.equal(open.openPresence!.carriedOver, true);
});

test('idempotency: duplicate events and repeated calculation do not change the result', () => {
  const events = [IN(E1, '09:00'), OUT(E1, '12:00'), IN(E1, '13:00'), OUT(E1, '17:00')];
  const a = calc2(events, at(E2, '12:00'));
  const b = calc2([...events, { ...events[1] }, { ...events[2] }], at(E2, '12:00'));
  assert.equal(day(b, E1).confirmedBreakSeconds, 3_600);
  assert.equal(day(b, E1).confirmedPresenceSeconds, day(a, E1).confirmedPresenceSeconds);
  assert.deepEqual(calc2(events, at(E2, '12:00')).summaries, a.summaries);
});

test('Asia/Kolkata day boundary: 23:59:59 and 00:00 local fall on different dates; a gap across them is not counted', () => {
  const r = calc2([ev('CHECK_IN', at(E1, '23:00')), ev('CHECK_OUT', at(E1, '23:59', 59)), ev('CHECK_IN', at(E2, '00:00')), ev('CHECK_OUT', at(E2, '01:00'))], at(E2, '12:00'));
  assert.equal(day(r, E1).confirmedBreakSeconds, 0);
  assert.equal(day(r, E2).confirmedBreakSeconds, 0);
  assert.equal(day(r, E1).confirmedPresenceSeconds, 3_599);
  assert.equal(day(r, E2).confirmedPresenceSeconds, 3_600);
});

test('unconfirmed outside (eligibility gap) obeys the same window rule', () => {
  const eligibility: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [
    { effectiveAtMs: Date.UTC(2025, 0, 1), isActive: true }, { effectiveAtMs: at(E1, '13:00') - 30 * 60_000, isActive: false }, { effectiveAtMs: at(E1, '13:00') - 20 * 60_000, isActive: true },
  ] };
  const r = calc2([OUT(E0, '17:00'), IN(E1, '09:00'), OUT(E1, '12:00'), IN(E1, '14:00'), OUT(E1, '17:00')], at(E2, '12:00'), [E1]);
  void r;
  const g = calc([OUT(E0, '17:00'), IN(E1, '09:00'), OUT(E1, '12:00'), IN(E1, '14:00'), OUT(E1, '17:00')], at(E2, '12:00'), { dates: [E1], eligibility });
  assert.equal(day(g, E1).confirmedBreakSeconds, 0);
  assert.equal(day(g, E1).unconfirmedOutsideSeconds, 2 * 3600, 'only the 12:00-14:00 gap, not the days since 04 Dec');
});
