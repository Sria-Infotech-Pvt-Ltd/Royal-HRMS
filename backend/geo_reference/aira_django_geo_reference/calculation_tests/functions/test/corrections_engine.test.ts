// Pure unit tests of the correction layer (Task 14): effective-event application, the ADMIN evidence tier in the engine, review lifecycle
// and the summary mapping. NO Firebase, NO emulator, NO clock.
import test from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { calculateDailyAttendance, type AttendanceEventInput, type EligibilityTimeline } from '../src/attendance/calc';
import { materialOf, summaryToDoc } from '../src/attendance/aggregation/logic';
import { computeWithCorrections } from '../src/corrections/compute';
import { applyCorrections, reviewDigest, reviewStateOf, safeCorrections } from '../src/corrections/effective';
import { parsePayload, type CorrectionRecord } from '../src/corrections/model';

const TZ = 'Asia/Kolkata';
const OFFSET = 330 * 60_000;
const at = (date: string, hhmm: string): number => {
  const [y, m, d] = date.split('-').map(Number);
  const [h, mi] = hhmm.split(':').map(Number);
  return Date.UTC(y, m - 1, d, h, mi) - OFFSET;
};
const D1 = '2026-03-10';
const D2 = '2026-03-11';
const EMP = 'emp-1';
const ACTIVE: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [{ effectiveAtMs: Date.UTC(2025, 0, 1), isActive: true }] };
const AFTER = at('2026-03-13', '12:00');
let n = 0;
const ev = (type: 'CHECK_IN' | 'CHECK_OUT', ms: number, over: Partial<AttendanceEventInput> = {}): AttendanceEventInput => ({
  id: `ev-${++n}`, employeeUid: EMP, officeId: 'main', officeConfigVersion: 1, type, detectedAtMs: ms, receivedAtMs: ms + 5_000,
  source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', validationStatus: 'ACCEPTED', validationFlags: [], locationCheck: 'CONSISTENT',
  latitude: 18.5, longitude: 73.8, accuracyMeters: 8, registrationGeneration: 1, ...over,
});
const IN = (d: string, t: string) => ev('CHECK_IN', at(d, t));
const OUT = (d: string, t: string) => ev('CHECK_OUT', at(d, t));

let cn = 0;
const rec = (action: CorrectionRecord['action'], over: Partial<CorrectionRecord> = {}): CorrectionRecord => ({
  id: `c${++cn}`, employeeUid: EMP, officeId: 'main', action, primaryDate: D1, dateKeys: [D1], reason: 'because', adminUid: 'adm', adminName: 'Admin',
  createdAtMs: 1_000 + cn, requestId: 'r', basisRevision: 'b', ...over,
});
const inputs = (events: AttendanceEventInput[], corrections: CorrectionRecord[] = []) => ({
  events, corrections, extraOriginals: new Map<string, AttendanceEventInput>(), pointers: new Map(), timeline: ACTIVE, officeVersions: {}, timezone: TZ,
});
const run = (events: AttendanceEventInput[], corrections: CorrectionRecord[], dates = [D1]) => computeWithCorrections(EMP, dates, AFTER, inputs(events, corrections));
const day = (c: ReturnType<typeof run>, d = D1) => c.result.summaries.find((s) => s.date === d)!;

test('no corrections: output is identical and carries no correction fields', () => {
  const events = [IN(D1, '09:00'), OUT(D1, '17:00')];
  const plain = calculateDailyAttendance({ employeeUid: EMP, officeId: 'main', timezone: TZ, dates: [D1], calculationAsOfMs: AFTER, events, eligibility: ACTIVE });
  const withLayer = run(events, []);
  assert.deepEqual(withLayer.result.summaries, plain.summaries);
  assert.deepEqual(withLayer.result.intervals, plain.intervals);
  const s = plain.summaries[0];
  assert.equal('adminCorrectedPresenceSeconds' in s, false);
  const doc = summaryToDoc(s, { epoch: 1, generation: 1 }, { calculationStatus: 'COMPLETE', correction: withLayer.extras.get(D1) });
  for (const k of ['correctionModel', 'correctionRevision', 'reviewState', 'reviewEvidenceDigest', 'corrections', 'adminCorrectedPresenceSeconds']) assert.equal(k in doc, false, k);
  assert.equal(s.confirmedPresenceSeconds, 8 * 3600);
});

test('admin-added check-out closes an open interval as ADMIN presence and never adds verified presence', () => {
  const i = IN(D1, '09:00');
  const add = rec('ADD_EVENT', { eventType: 'CHECK_OUT', effectiveAtMs: at(D1, '17:00') });
  const c = run([i], [add]);
  const s = day(c);
  assert.equal(s.confirmedPresenceSeconds, 0, 'verified presence is untouched');
  assert.equal(s.adminCorrectedPresenceSeconds, 8 * 3600);
  assert.equal(s.unverifiedPresenceSeconds, 0);
  assert.equal(s.firstCheckInMs, at(D1, '09:00'));
  assert.equal(s.latestCheckOutMs, null, 'an admin-added exit is never presented as a verified geofence departure');
  assert.equal(s.verifiedCheckOutCount, 0);
  assert.equal(c.result.intervals[0].tier, 'ADMIN');
  assert.equal(c.extras.get(D1)!.correctionRevision, 1);
  assert.ok(!s.reviewReasons.includes('UNVERIFIED_PRESENCE'));
  assert.equal(c.effective.find((e) => e.id === `corr:${add.id}`)!.source, 'ADMIN_CORRECTION');
});

test('time correction: grade is ADMIN, duration follows the corrected time, original event object untouched', () => {
  const i = IN(D1, '09:00');
  const o = OUT(D1, '16:00');
  const snapshot = JSON.stringify([i, o]);
  const fix = rec('CORRECT_TIME', { targetEventId: o.id, effectiveAtMs: at(D1, '18:00'), original: { type: 'CHECK_OUT', detectedAtMs: o.detectedAtMs, grade: 'VERIFIED' } });
  const c = run([i, o], [fix]);
  assert.equal(day(c).adminCorrectedPresenceSeconds, 9 * 3600);
  assert.equal(day(c).confirmedPresenceSeconds, 0);
  assert.equal(JSON.stringify([i, o]), snapshot, 'inputs are never mutated');
});

test('exclusion removes the event: an unmatched exit disappears; reversal restores it', () => {
  const i = IN(D1, '09:00');
  const o = OUT(D1, '17:00');
  const stray = OUT(D1, '18:00');
  const ex = rec('EXCLUDE_EVENT', { targetEventId: stray.id });
  const c = run([i, o, stray], [ex]);
  assert.equal(day(c).unmatchedCheckOutCount, 0);
  assert.equal(day(c).confirmedPresenceSeconds, 8 * 3600);
  assert.equal(day(c).adminCorrectedPresenceSeconds, undefined);
  const back = run([i, o, stray], [ex, rec('REVERSE', { targetCorrectionId: ex.id })]);
  assert.equal(day(back).unmatchedCheckOutCount, 1);
  assert.equal(back.extras.get(D1)!.correctionRevision, 0);
  assert.equal(back.extras.get(D1)!.corrections[0].reversed, true);
});

test('admin break time is eligible break time, reported separately', () => {
  const ev1 = [IN(D1, '09:00'), OUT(D1, '11:00'), OUT(D1, '17:00')];
  const addIn = rec('ADD_EVENT', { eventType: 'CHECK_IN', effectiveAtMs: at(D1, '11:30') });
  const s = day(run([ev1[0], ev1[1], ev1[2]], [addIn]));
  assert.equal(s.confirmedBreakSeconds, 1800);
  assert.equal(s.adminCorrectedBreakSeconds, 1800);
  assert.equal(s.adminCorrectedPresenceSeconds, 5.5 * 3600);
  assert.equal(s.confirmedPresenceSeconds, 2 * 3600);
});

test('cross-midnight correction: both dates carry the ADMIN presence', () => {
  const i = IN(D1, '22:00');
  const add = rec('ADD_EVENT', { eventType: 'CHECK_OUT', effectiveAtMs: at(D2, '02:00'), dateKeys: [D1, D2] });
  const c = run([i], [add], [D1, D2]);
  assert.equal(day(c, D1).adminCorrectedPresenceSeconds, 2 * 3600);
  assert.equal(day(c, D2).adminCorrectedPresenceSeconds, 2 * 3600);
  assert.equal(day(c, D2).carriedOverPresence, true);
});

test('admin events inside a known inactive period never count', () => {
  const inactive: EligibilityTimeline = { provenance: 'PROVISIONED', transitions: [{ effectiveAtMs: Date.UTC(2025, 0, 1), isActive: true }, { effectiveAtMs: at(D1, '12:00'), isActive: false }] };
  const add = rec('ADD_EVENT', { eventType: 'CHECK_OUT', effectiveAtMs: at(D1, '14:00') });
  const c = computeWithCorrections(EMP, [D1], AFTER, { ...inputs([IN(D1, '09:00')], [add]), timeline: inactive });
  assert.equal(day(c).ineligibleEventCount, 1);
  assert.equal(day(c).adminCorrectedPresenceSeconds ?? 0, 0);
});

test('bounds drop administrator-affected events outside the loaded window', () => {
  const add = rec('ADD_EVENT', { eventType: 'CHECK_OUT', effectiveAtMs: at(D2, '10:00') });
  assert.equal(applyCorrections([], [add], { bounds: { fromMs: 0, toMs: at(D1, '23:00') } }).length, 0);
  assert.equal(applyCorrections([], [add], { bounds: { fromMs: 0, toMs: at(D2, '23:00') } }).length, 1);
});

test('review lifecycle: OPEN, ACKNOWLEDGED, REOPENED by a late event, RESOLVED', () => {
  const base = { reasons: ['UNMATCHED'], digest: 'd1', acknowledgedDigest: null as string | null, pointerExists: false, hasCorrections: false };
  assert.equal(reviewStateOf(base), 'OPEN');
  assert.equal(reviewStateOf({ ...base, acknowledgedDigest: 'd1', pointerExists: true }), 'ACKNOWLEDGED');
  assert.equal(reviewStateOf({ ...base, digest: 'd2', acknowledgedDigest: 'd1', pointerExists: true }), 'REOPENED');
  assert.equal(reviewStateOf({ ...base, reasons: [], hasCorrections: true }), 'RESOLVED');
  assert.equal(reviewStateOf({ ...base, reasons: [] }), 'NONE');
  const e1 = IN(D1, '09:00');
  const late = OUT(D1, '17:00');
  assert.notEqual(reviewDigest(D1, TZ, [e1], ['X']), reviewDigest(D1, TZ, [e1, late], ['X']), 'a late event changes the digest');
  assert.equal(reviewDigest(D1, TZ, [e1, late], ['X']), reviewDigest(D1, TZ, [late, e1], ['X']));
});

test('summary mapping: correction fields appear only with corrections, are employee-safe and make the material content change', () => {
  const i = IN(D1, '09:00');
  const add = rec('ADD_EVENT', { eventType: 'CHECK_OUT', effectiveAtMs: at(D1, '17:00') });
  const none = run([i], []);
  const some = run([i], [add]);
  const docNone = summaryToDoc(day(none), { epoch: 1, generation: 1 }, { calculationStatus: 'COMPLETE', correction: none.extras.get(D1) });
  const docSome = summaryToDoc(day(some), { epoch: 1, generation: 1 }, { calculationStatus: 'COMPLETE', correction: some.extras.get(D1) });
  assert.equal(docSome.correctionModel, 1);
  assert.equal(docSome.correctionRevision, 1);
  assert.equal(docSome.adminCorrectedPresenceSeconds, 8 * 3600);
  assert.equal(docSome.presenceSeconds, 0);
  const entries = docSome.corrections as Array<Record<string, unknown>>;
  assert.deepEqual(Object.keys(entries[0]).sort(), ['action', 'createdAtMs', 'effectiveAtMs', 'id', 'originalAtMs', 'reason', 'reversed']);
  assert.notEqual(materialOf(docNone), materialOf(docSome));
  // a reviewState-only change is material too
  const a = { ...docSome, reviewState: 'OPEN' };
  const b = { ...docSome, reviewState: 'ACKNOWLEDGED', updatedAt: Timestamp.now() };
  assert.notEqual(materialOf(a), materialOf(b));
  assert.equal(safeCorrections([add], D2).length, 0);
});

test('payload validation: mandatory reason, strict keys, per-action fields', () => {
  const ok = { employeeUid: 'u1', date: D1, action: 'ADD_EVENT', eventType: 'CHECK_IN', effectiveAtMs: 1_700_000_000_000, reason: 'forgot to scan' };
  assert.equal(parsePayload(ok).reason, 'forgot to scan');
  const bad = (o: Record<string, unknown>, reason: string) => assert.throws(() => parsePayload({ ...ok, ...o }), (e: { reason?: string }) => e.reason === reason);
  bad({ reason: 'ab' }, 'REASON_REQUIRED');
  bad({ reason: '   ' }, 'REASON_REQUIRED');
  bad({ reason: 'x'.repeat(301) }, 'REASON_REQUIRED');
  bad({ reason: undefined }, 'REASON_REQUIRED');
  bad({ role: 'admin' }, 'INVALID_REQUEST');
  bad({ targetEventId: 'x' }, 'INVALID_REQUEST');
  bad({ action: 'DELETE_EVENT' }, 'INVALID_ACTION');
  bad({ eventType: 'OOPS' }, 'INVALID_EVENT_TYPE');
  bad({ effectiveAtMs: 1.5 }, 'INVALID_TIME');
  bad({ date: '2026-02-30' }, 'INVALID_DATE');
});

// ============================================================================================ Task 14 refinement: timestamp flags

const FLAGGED_BY_CLOCK = { validationStatus: 'FLAGGED', validationFlags: ['CLOCK_AHEAD'] };
const timeFix = (o: AttendanceEventInput, toMs: number) => rec('CORRECT_TIME', { targetEventId: o.id, effectiveAtMs: toMs, original: { type: o.type as 'CHECK_IN' | 'CHECK_OUT', detectedAtMs: o.detectedAtMs, grade: 'UNVERIFIED' } });

test('timestamp-flagged event, time corrected: the timestamp anomaly is gone, the tier stays ADMIN, original untouched, resolution listed', () => {
  const i = IN(D1, '09:00');
  const o = ev('CHECK_OUT', at(D1, '16:00'), FLAGGED_BY_CLOCK);
  const stored = JSON.stringify(o);
  assert.ok(day(run([i, o], [])).reviewReasons.includes('FLAGGED_EVENTS'), 'without the correction the event is flagged');
  const c = run([i, o], [timeFix(o, at(D1, '17:00'))]);
  const s = day(c);
  assert.ok(!s.reviewReasons.includes('FLAGGED_EVENTS'));
  assert.equal(s.flaggedEventCount, 0, 'counts are computed on the effective set');
  assert.equal(s.confirmedPresenceSeconds, 0, 'never upgraded to verified');
  assert.equal(s.adminCorrectedPresenceSeconds, 8 * 3600);
  assert.equal(c.result.intervals[0].tier, 'ADMIN');
  assert.equal(JSON.stringify(o), stored, 'the original event keeps its flags');
  const eff = c.effective.find((e) => e.id === o.id)!;
  assert.deepEqual([eff.validationStatus, eff.validationFlags, eff.adminOrigin], ['ACCEPTED', [], 'TIME_CORRECTED']);
  assert.deepEqual(c.extras.get(D1)!.resolvedReviewReasons, ['FLAGGED_EVENTS', 'UNVERIFIED_PRESENCE'], 'presence moved from the unverified bucket to the labelled ADMIN bucket');
  const doc = summaryToDoc(s, { epoch: 1, generation: 1 }, { calculationStatus: 'COMPLETE', correction: c.extras.get(D1) });
  assert.deepEqual(doc.resolvedReviewReasons, ['FLAGGED_EVENTS', 'UNVERIFIED_PRESENCE']);
});

test('location-flagged / office / device-flagged event, time corrected: FLAGGED_EVENTS remains', () => {
  for (const over of [
    { validationStatus: 'FLAGGED', validationFlags: ['LOCATION_INCONSISTENT'], locationCheck: 'INCONSISTENT' },
    { validationStatus: 'FLAGGED', validationFlags: ['CLOCK_AHEAD', 'LOCATION_INCONSISTENT'], locationCheck: 'INCONSISTENT' },
    { validationStatus: 'FLAGGED', validationFlags: ['LOW_ACCURACY'] },
    { validationStatus: 'FLAGGED', validationFlags: ['STALE_OFFICE_VERSION'] },
    { validationStatus: 'FLAGGED', validationFlags: ['LATE_UPLOAD_AFTER_DEVICE_REVOCATION'] },
    { validationStatus: 'FLAGGED', validationFlags: ['SOME_FUTURE_FLAG'] },
  ] as Array<Partial<AttendanceEventInput>>) {
    const i = IN(D1, '09:00');
    const o = ev('CHECK_OUT', at(D1, '16:00'), over);
    const c = run([i, o], [timeFix(o, at(D1, '17:00'))]);
    assert.ok(day(c).reviewReasons.includes('FLAGGED_EVENTS'), JSON.stringify(over.validationFlags));
    assert.equal(day(c).flaggedEventCount, 1);
    assert.ok(!c.extras.get(D1)!.resolvedReviewReasons.includes('FLAGGED_EVENTS'));
    assert.equal(c.result.intervals[0].tier, 'ADMIN');
    const eff = c.effective.find((e) => e.id === o.id)!;
    assert.equal(eff.validationStatus, 'FLAGGED');
    assert.ok(!(eff.validationFlags ?? []).includes('CLOCK_AHEAD'), 'the timestamp flag itself is dropped from the effective event');
  }
});

test('unrelated anomalies stay when a timestamp-flagged event is corrected; LATE_DELIVERY is informational and kept', () => {
  const i = ev('CHECK_IN', at(D1, '09:00'), { validationStatus: 'FLAGGED', validationFlags: ['CLOCK_AHEAD', 'LATE_DELIVERY'] });
  const o = OUT(D1, '17:00');
  const stray = OUT(D1, '18:00');
  const c = run([i, o, stray], [timeFix(i, at(D1, '09:05'))]);
  assert.ok(day(c).reviewReasons.includes('REPEATED_TRANSITIONS'), 'a different anomaly is not resolved');
  assert.ok(!day(c).reviewReasons.includes('FLAGGED_EVENTS'));
  assert.deepEqual(c.effective.find((e) => e.id === i.id)!.validationFlags, ['LATE_DELIVERY']);
  assert.ok(c.extras.get(D1)!.resolvedReviewReasons.includes('FLAGGED_EVENTS'));
  // ambiguity is derived from the effective times: moving an event onto an opposite event's instant CREATES the anomaly, never hides it
  const x = IN(D1, '10:00');
  const y = OUT(D1, '11:00');
  assert.ok(day(run([x, y], [timeFix(y, at(D1, '10:00'))])).reviewReasons.includes('AMBIGUOUS_TIMESTAMPS'));
});

test('review digest: a duplicate copy of an event id does not change it', () => {
  const e1 = IN(D1, '09:00');
  assert.equal(reviewDigest(D1, TZ, [e1], ['X']), reviewDigest(D1, TZ, [e1, { ...e1 }], ['X']));
});

test('an exact duplicate delivery changes neither the effective result nor the review digest/state', () => {
  const i = ev('CHECK_IN', at(D1, '09:00'), { validationStatus: 'FLAGGED', validationFlags: ['LOCATION_INCONSISTENT'], locationCheck: 'INCONSISTENT' });
  const o = OUT(D1, '17:00');
  const once = run([i, o], []);
  const digest = once.extras.get(D1)!.reviewEvidenceDigest;
  const twice = computeWithCorrections(EMP, [D1], AFTER, { ...inputs([i, o, { ...i }, { ...o }], []), pointers: new Map([[D1, { acknowledgedDigest: digest }]]) });
  assert.equal(twice.extras.get(D1)!.reviewEvidenceDigest, digest);
  assert.equal(twice.extras.get(D1)!.reviewState, 'ACKNOWLEDGED', 'not reopened by a duplicate');
  assert.deepEqual(day(twice).reviewReasons, day(once).reviewReasons);
});
