// DIRECT-INVOCATION tests of the attendance correction service (Task 14) against the REAL Firestore/Auth emulators, WITHOUT the Functions
// emulator (like aggregation_direct.spec.ts): deterministic, no trigger races. The callable layer (authorization, rules) is covered by
// corrections_callables.test.ts. An injected clock fixes "now" at 2026-03-12 12:00 Asia/Kolkata.
import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { enqueue, enqueueDates, processEmployee } from '../src/attendance/aggregation/service';
import { Timestamp } from 'firebase-admin/firestore';
import { acknowledgeReview, applyCorrection, previewCorrection, reverseCorrection, type ApplyResult } from '../src/corrections/service';
import { saveOffice } from '../src/office/office_service';
import { cleanupOwned, db, deps, makeUser, officeInput, requestId, resetOfficeState } from './support';
import { D1, D2, D3, addEvent, aggDeps, at, dailyDoc, workDoc } from './aggregation_support';

const JAN1 = new Date(Date.UTC(2026, 0, 1));
const NOW = at(D3, '12:00');
const D = () => aggDeps(NOW);
const uids: string[] = [];
const emp = async (over: Parameters<typeof makeUser>[1] = {}) => { const u = await makeUser('employee', { createdAt: JAN1, ...over }); uids.push(u.uid); return u; };
const adm = async () => makeUser('admin');

after(async () => {
  for (const uid of uids) {
    for (const c of ['attendance_corrections', 'attendance_reviews']) for (const s of (await db.collection(c).where('employeeUid', '==', uid).get()).docs) await s.ref.delete();
  }
  await cleanupOwned();
  await resetOfficeState();
});
beforeEach(async () => {
  for (const c of ['daily_attendance', 'aggregation_work', 'aggregation_runs', 'attendance_corrections', 'attendance_reviews', 'attendance_correction_requests', 'attendance_correction_reversals']) {
    await db.recursiveDelete(db.collection(c));
  }
  await resetOfficeState();
  await saveOffice(deps({ now: () => new Date(Date.UTC(2026, 0, 2)) }), 'adminA', officeInput());
});

const eventsOf = async (uid: string) => JSON.stringify((await db.collection('attendance_events').where('employeeUid', '==', uid).get()).docs.map((s) => [s.id, s.data()]).sort((a, b) => (a[0] as string < (b[0] as string) ? -1 : 1)));
const correctionsOf = async (uid: string) => (await db.collection('attendance_corrections').where('employeeUid', '==', uid).get()).docs.map((s) => ({ id: s.id, ...s.data() }) as any);
const calc = async (uid: string, times: number[]) => { await enqueue(D(), uid, times); await processEmployee(D(), uid); };
const reasonOf = async (p: Promise<unknown>): Promise<string> => {
  try { await p; } catch (e) { return `${(e as { code?: string }).code}/${(e as { reason?: string }).reason}`; }
  return 'NO_ERROR';
};

const addP = (uid: string, over: Record<string, unknown> = {}) => ({ employeeUid: uid, date: D1, action: 'ADD_EVENT', eventType: 'CHECK_OUT', effectiveAtMs: at(D1, '17:00'), reason: 'Employee forgot to scan out', ...over });
async function apply(admin: { uid: string }, payload: Record<string, any>): Promise<ApplyResult> {
  const pv = await previewCorrection(D(), payload);
  return applyCorrection(D(), admin.uid, { payload, basisRevision: pv.basisRevision, requestId: requestId() });
}
async function revBasis(c: string): Promise<string> {
  const snap = await db.collection('attendance_corrections').doc(c).get();
  const d = snap.data()!;
  const pv = await previewCorrection(D(), { employeeUid: d.employeeUid, date: d.primaryDate, action: 'REVERSE', targetCorrectionId: c, reason: 'reverse it' });
  return pv.basisRevision;
}
const reverse = async (admin: { uid: string }, c: string, reqId = requestId()) => reverseCorrection(D(), admin.uid, { correctionId: c, reason: 'Entered by mistake', basisRevision: await revBasis(c), requestId: reqId });

// ============================================================================================ add / correct / exclude

test('add a missing check-out: preview writes nothing; apply stores ADMIN time, keeps verified presence at zero, never touches events', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  const before = await eventsOf(e.uid);
  const pv = await previewCorrection(D(), addP(e.uid));
  assert.equal((await correctionsOf(e.uid)).length, 0, 'preview writes nothing');
  assert.equal(pv.original.byDate[D1].adminCorrectedPresenceSeconds, 0);
  assert.equal(pv.proposed.byDate[D1].adminCorrectedPresenceSeconds, 8 * 3600);
  assert.equal(pv.proposed.byDate[D1].presenceSeconds, 0);
  assert.deepEqual(pv.affectedDates, [D1, D2, D3], 'the open interval was carried onto later dates, which therefore change too');
  assert.ok(pv.proposedTimeline.some((t) => t.origin === 'ADMIN_ADDED' && t.grade === 'ADMIN' && t.state === 'EFFECTIVE'));
  assert.ok(pv.originalTimeline.every((t) => t.origin === 'AUTOMATIC'));
  assert.equal(await dailyDoc(e.uid, D1).then((d) => d?.correctionModel), undefined);

  const r = await apply(a, addP(e.uid));
  assert.equal(r.alreadyApplied, false);
  const c = (await correctionsOf(e.uid))[0];
  assert.deepEqual([c.action, c.eventType, c.adminUid, c.primaryDate, c.calculationVersion, c.correctionModel], ['ADD_EVENT', 'CHECK_OUT', a.uid, D1, 2, 1]);
  assert.equal(c.reason, 'Employee forgot to scan out');
  assert.equal(c.effectiveAt.toMillis(), at(D1, '17:00'));
  const d = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([d.correctionModel, d.correctionRevision, d.presenceSeconds, d.adminCorrectedPresenceSeconds], [1, 1, 0, 8 * 3600]);
  assert.equal(d.corrections.length, 1);
  assert.equal(d.corrections[0].adminUid, undefined, 'employee-safe entry');
  assert.deepEqual(Object.keys(d.corrections[0]).sort(), ['action', 'createdAtMs', 'effectiveAtMs', 'id', 'originalAtMs', 'reason', 'reversed']);
  assert.equal(await eventsOf(e.uid), before, 'original events are immutable');
  assert.equal(r.summaries[D1].adminCorrectedPresenceSeconds, 8 * 3600);
});

test('time correction: duration follows the corrected time; correction record keeps the original grade; events unchanged', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const out = await addEvent(e.uid, 'CHECK_OUT', at(D1, '16:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 7 * 3600);
  const before = await eventsOf(e.uid);
  await apply(a, { employeeUid: e.uid, date: D1, action: 'CORRECT_TIME', targetEventId: out, effectiveAtMs: at(D1, '18:00'), reason: 'Phone clock was wrong' });
  const c = (await correctionsOf(e.uid))[0];
  assert.deepEqual([c.original.type, c.original.grade, c.original.detectedAt.toMillis()], ['CHECK_OUT', 'VERIFIED', at(D1, '16:00')]);
  const d = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([d.presenceSeconds, d.adminCorrectedPresenceSeconds], [0, 9 * 3600]);
  assert.equal(d.corrections[0].originalAtMs, at(D1, '16:00'));
  assert.equal(await eventsOf(e.uid), before);
});

test('exclusion removes a stray event from the calculation; the stored event stays', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00'));
  const stray = await addEvent(e.uid, 'CHECK_OUT', at(D1, '18:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  assert.ok((await dailyDoc(e.uid, D1))!.reviewReasons.includes('REPEATED_TRANSITIONS'));
  const before = await eventsOf(e.uid);
  const r = await apply(a, { employeeUid: e.uid, date: D1, action: 'EXCLUDE_EVENT', targetEventId: stray, reason: 'Duplicate exit from the car park' });
  assert.deepEqual(r.summaries[D1].reviewReasons, []);
  const d = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([d.reviewRequired, d.presenceSeconds, d.correctionRevision, d.reviewState], [false, 8 * 3600, 1, 'RESOLVED']);
  assert.equal(d.adminCorrectedPresenceSeconds, 0);
  assert.equal(await eventsOf(e.uid), before);
});

test('cross-midnight: an added exit after midnight recalculates BOTH dates; a time correction across midnight too', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '22:00'));
  await calc(e.uid, [at(D1, '22:00')]);
  const r = await apply(a, addP(e.uid, { effectiveAtMs: at(D2, '02:00') }));
  assert.deepEqual(r.affectedDates, [D1, D2, D3]);
  assert.equal((await dailyDoc(e.uid, D1))!.adminCorrectedPresenceSeconds, 2 * 3600);
  const d2 = (await dailyDoc(e.uid, D2))!;
  assert.deepEqual([d2.adminCorrectedPresenceSeconds, d2.carriedOverPresence, d2.correctionRevision], [2 * 3600, true, 1]);

  const f = await emp();
  await addEvent(f.uid, 'CHECK_IN', at(D1, '21:00'));
  const o = await addEvent(f.uid, 'CHECK_OUT', at(D1, '23:00'));
  await calc(f.uid, [at(D1, '21:00')]);
  assert.equal((await dailyDoc(f.uid, D1))!.presenceSeconds, 2 * 3600);
  const r2 = await apply(a, { employeeUid: f.uid, date: D1, action: 'CORRECT_TIME', targetEventId: o, effectiveAtMs: at(D2, '01:00'), reason: 'Left after midnight' });
  assert.deepEqual(r2.affectedDates, [D1, D2]);
  assert.equal((await dailyDoc(f.uid, D1))!.adminCorrectedPresenceSeconds, 3 * 3600);
  assert.equal((await dailyDoc(f.uid, D2))!.adminCorrectedPresenceSeconds, 3600);
});

test('admin-added check-in inside a break: eligible break time reported separately', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '11:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  await apply(a, addP(e.uid, { eventType: 'CHECK_IN', effectiveAtMs: at(D1, '11:30') }));
  const d = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([d.breakSeconds, d.adminCorrectedBreakSeconds, d.presenceSeconds], [1800, 1800, 2 * 3600]);
});

test('historical office configuration: an added event pairs only with a compatible office version', async () => {
  for (const sameGeometry of [false, true]) {
    await db.recursiveDelete(db.collection('attendance_corrections'));
    await resetOfficeState();
    await saveOffice(deps({ now: () => new Date(Date.UTC(2026, 0, 2)) }), 'adminA', officeInput());
    await saveOffice(deps({ now: () => new Date(at(D1, '12:00')) }), 'adminA', officeInput(sameGeometry ? { name: 'Renamed', expectedVersion: 1 } : { latitude: 19.0, expectedVersion: 1 }));
    const e = await emp(); const a = await adm();
    await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'), { officeConfigVersion: 1 });
    await calc(e.uid, [at(D1, '09:00')]);
    await apply(a, addP(e.uid)); // 17:00 falls in version 2
    const c = (await correctionsOf(e.uid))[0];
    assert.equal(c.officeConfigVersion, 2, 'the version in force at the effective time');
    const d = (await dailyDoc(e.uid, D1))!;
    assert.equal(d.adminCorrectedPresenceSeconds ?? 0, sameGeometry ? 8 * 3600 : 0, sameGeometry ? 'same geometry: bridged' : 'different geometry: never bridged');
  }
});

// ============================================================================================ acknowledge / reverse

test('acknowledgement does not change durations, status basis or verification; a late event reopens it', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'), { validationStatus: 'FLAGGED', validationFlags: ['CLOCK_SKEW'] });
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  const open = (await dailyDoc(e.uid, D1))!;
  assert.equal(open.reviewRequired, true);
  assert.equal(open.reviewState, 'OPEN');
  const before = await eventsOf(e.uid);
  const ackP = { employeeUid: e.uid, date: D1, reason: 'Checked with the employee, accepted' };
  const pv = await previewCorrection(D(), { ...ackP, action: 'ACKNOWLEDGE' });
  assert.equal(pv.proposed.byDate[D1].reviewState, 'ACKNOWLEDGED');
  assert.equal(pv.proposed.byDate[D1].unverifiedPresenceSeconds, pv.original.byDate[D1].unverifiedPresenceSeconds);
  const r = await acknowledgeReview(D(), a.uid, { ...ackP, basisRevision: pv.basisRevision, requestId: requestId() });
  assert.deepEqual(r.affectedDates, [D1]);
  const acked = (await dailyDoc(e.uid, D1))!;
  assert.equal(acked.reviewState, 'ACKNOWLEDGED');
  for (const k of ['presenceSeconds', 'unverifiedPresenceSeconds', 'observedPresenceSeconds', 'breakSeconds', 'summaryStatus', 'reviewRequired', 'reviewReasons', 'firstCheckIn', 'lastCheckOut']) {
    assert.deepEqual(acked[k], open[k], k);
  }
  assert.equal(acked.correctionModel, undefined, 'an acknowledgement is not a time correction');
  assert.equal(await eventsOf(e.uid), before);
  const ptr = (await db.doc(`attendance_reviews/${e.uid}_${D1}`).get()).data()!;
  assert.deepEqual([ptr.acknowledgedBy, ptr.lastReason, ptr.date], [a.uid, ackP.reason, D1]);
  assert.equal(await reasonOf(acknowledgeReview(D(), a.uid, { ...ackP, basisRevision: pv.basisRevision, requestId: requestId() })), 'failed-precondition/NOT_REVIEWABLE');

  // a late-arriving event reopens the acknowledged review through the normal aggregation
  await addEvent(e.uid, 'CHECK_IN', at(D1, '18:00'));
  await calc(e.uid, [at(D1, '18:00')]);
  const re = (await dailyDoc(e.uid, D1))!;
  assert.equal(re.reviewState, 'REOPENED');
  assert.equal(re.reviewRequired, true);
  assert.notEqual(re.reviewEvidenceDigest, acked.reviewEvidenceDigest);
});

test('acknowledging a date with nothing to review is refused', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  const clean = (await dailyDoc(e.uid, D1))!;
  for (const k of ['reviewState', 'correctionModel', 'corrections', 'adminCorrectedPresenceSeconds']) assert.equal(k in clean, false, `no-correction date has no ${k}`);
  const p = { employeeUid: e.uid, date: D1, reason: 'looks fine to me' };
  assert.equal(await reasonOf(previewCorrection(D(), { ...p, action: 'ACKNOWLEDGE' })), 'failed-precondition/NOT_REVIEWABLE');
  assert.equal(await reasonOf(acknowledgeReview(D(), a.uid, { ...p, basisRevision: 'a'.repeat(32), requestId: requestId() })), 'failed-precondition/NOT_REVIEWABLE');
});

test('reversal restores the calculation; a second reversal is refused; a dependent reversal is refused; records are never deleted', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  const before = await eventsOf(e.uid);
  const add = await apply(a, addP(e.uid));
  const rev = await reverse(a, add.correctionId);
  assert.deepEqual(rev.affectedDates, [D1, D2, D3]);
  const d = (await dailyDoc(e.uid, D1))!;
  assert.equal(d.correctionModel, undefined);
  assert.equal(d.adminCorrectedPresenceSeconds, undefined);
  assert.equal(d.corrections[0].reversed, true, 'history stays visible, flagged reversed');
  assert.equal(d.openPresence.since.toMillis(), at(D1, '09:00'));
  const recs = await correctionsOf(e.uid);
  assert.deepEqual(recs.map((r) => r.action).sort(), ['ADD_EVENT', 'REVERSE']);
  assert.equal(recs.find((r) => r.action === 'REVERSE').targetCorrectionId, add.correctionId);
  assert.equal(await eventsOf(e.uid), before);
  // duplicate reversal (new request id) and a stale-looking retry
  assert.equal(await reasonOf(reverseCorrection(D(), a.uid, { correctionId: add.correctionId, reason: 'again', basisRevision: 'f'.repeat(32), requestId: requestId() })), 'failed-precondition/ALREADY_REVERSED');
  assert.equal((await db.doc(`attendance_correction_reversals/${add.correctionId}`).get()).exists, true);
  // the REVERSE record itself cannot be reversed
  const rvId = recs.find((r) => r.action === 'REVERSE').id;
  assert.equal(await reasonOf(reverseCorrection(D(), a.uid, { correctionId: rvId, reason: 'again', basisRevision: 'f'.repeat(32), requestId: requestId() })), 'failed-precondition/NOT_REVERSIBLE');

  // dependent: another correction targets the admin-added event
  const e2 = await emp();
  await addEvent(e2.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e2.uid, [at(D1, '09:00')]);
  const base = await apply(a, addP(e2.uid));
  const dep = await apply(a, { employeeUid: e2.uid, date: D1, action: 'CORRECT_TIME', targetEventId: `corr:${base.correctionId}`, effectiveAtMs: at(D1, '18:00'), reason: 'Left at six' });
  assert.equal((await dailyDoc(e2.uid, D1))!.adminCorrectedPresenceSeconds, 9 * 3600);
  assert.equal(await reasonOf(reverseCorrection(D(), a.uid, { correctionId: base.correctionId, reason: 'undo', basisRevision: await revBasis(dep.correctionId), requestId: requestId() })), 'failed-precondition/DEPENDENT_CORRECTION');
  await reverse(a, dep.correctionId);
  await reverse(a, base.correctionId);
  assert.equal((await dailyDoc(e2.uid, D1))!.correctionModel, undefined);
});

// ============================================================================================ validation

test('mandatory reason and strict payload', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  for (const reason of ['', '  ', 'ab', 'x'.repeat(301), undefined]) {
    assert.equal(await reasonOf(previewCorrection(D(), addP(e.uid, { reason }))), 'invalid-argument/REASON_REQUIRED');
    assert.equal(await reasonOf(applyCorrection(D(), a.uid, { payload: addP(e.uid, { reason }), basisRevision: 'a'.repeat(32), requestId: requestId() })), 'invalid-argument/REASON_REQUIRED');
  }
  assert.equal(await reasonOf(previewCorrection(D(), addP(e.uid, { extra: 1 }))), 'invalid-argument/INVALID_REQUEST');
  assert.equal(await reasonOf(applyCorrection(D(), a.uid, { payload: addP(e.uid), basisRevision: 'bad', requestId: requestId() })), 'invalid-argument/INVALID_BASIS_REVISION');
  assert.equal(await reasonOf(applyCorrection(D(), a.uid, { payload: addP(e.uid), basisRevision: 'a'.repeat(32), requestId: 'short' })), 'invalid-argument/INVALID_REQUEST_ID');
  assert.equal((await correctionsOf(e.uid)).length, 0);
});

test('time, eligibility, target and employee validation', async () => {
  const e = await emp(); const f = await emp(); const a = await adm();
  const other = await addEvent(f.uid, 'CHECK_IN', at(D1, '09:00'));
  const mine = await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  assert.equal(await reasonOf(previewCorrection(D(), addP(e.uid, { effectiveAtMs: NOW + 120_000, date: D3 }))), 'failed-precondition/FUTURE_TIME');
  assert.equal((await previewCorrection(D(), addP(e.uid, { effectiveAtMs: NOW + 30_000, date: D3 }))).affectedDates.length, 1, '60 s tolerance');
  assert.equal(await reasonOf(previewCorrection(D(), addP(e.uid, { effectiveAtMs: NOW - 367 * 86_400_000, date: D1 }))), 'failed-precondition/TIME_TOO_OLD');
  assert.equal(await reasonOf(previewCorrection(D(), addP(e.uid, { date: '2027-01-01' }))), 'invalid-argument/INVALID_DATE');
  assert.equal(await reasonOf(previewCorrection(D(), { employeeUid: e.uid, date: D1, action: 'EXCLUDE_EVENT', targetEventId: other, reason: 'wrong person' })), 'failed-precondition/EMPLOYEE_MISMATCH');
  assert.equal(await reasonOf(previewCorrection(D(), { employeeUid: e.uid, date: D1, action: 'EXCLUDE_EVENT', targetEventId: 'does-not-exist', reason: 'missing' })), 'failed-precondition/TARGET_NOT_FOUND');
  assert.equal(await reasonOf(previewCorrection(D(), { employeeUid: a.uid, date: D1, action: 'ADD_EVENT', eventType: 'CHECK_IN', effectiveAtMs: at(D1, '09:00'), reason: 'admin is no employee' })), 'failed-precondition/EMPLOYEE_MISMATCH');
  assert.equal(await reasonOf(previewCorrection(D(), { employeeUid: e.uid, date: D1, action: 'CORRECT_TIME', targetEventId: mine, effectiveAtMs: at(D1, '09:00'), reason: 'same time' })), 'invalid-argument/INVALID_TIME');
  // another employee's correction cannot be reversed through this employee
  const r = await apply(a, addP(f.uid));
  assert.equal(await reasonOf(previewCorrection(D(), { employeeUid: e.uid, date: D1, action: 'REVERSE', targetCorrectionId: r.correctionId, reason: 'not yours' })), 'failed-precondition/EMPLOYEE_MISMATCH');
  // known inactive eligibility period
  const gone = await emp({ isActive: false });
  assert.equal(await reasonOf(previewCorrection(D(), addP(gone.uid))), 'failed-precondition/INELIGIBLE_PERIOD');
  // unknown eligibility is only a warning
  const baseline = await emp({ history: 'baseline', historyAt: new Date(at(D2, '00:00')) });
  const w = await previewCorrection(D(), addP(baseline.uid));
  assert.ok(w.warnings.some((x) => x.code === 'ELIGIBILITY_UNKNOWN'));
});

test('conflicting corrections: a second active correction of the same target is refused until the first is reversed', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const out = await addEvent(e.uid, 'CHECK_OUT', at(D1, '16:00'));
  const first = await apply(a, { employeeUid: e.uid, date: D1, action: 'CORRECT_TIME', targetEventId: out, effectiveAtMs: at(D1, '17:00'), reason: 'First fix' });
  for (const p of [
    { action: 'CORRECT_TIME', effectiveAtMs: at(D1, '18:00') }, { action: 'EXCLUDE_EVENT' },
  ]) assert.equal(await reasonOf(previewCorrection(D(), { employeeUid: e.uid, date: D1, targetEventId: out, reason: 'Second fix', ...p })), 'failed-precondition/CONFLICTING_CORRECTION');
  await reverse(a, first.correctionId);
  assert.ok((await previewCorrection(D(), { employeeUid: e.uid, date: D1, action: 'EXCLUDE_EVENT', targetEventId: out, reason: 'Now allowed' })).basisRevision);
});

// ============================================================================================ idempotency and concurrency

test('idempotency: the same request id and payload replays the original result; a different payload is refused', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  const p = addP(e.uid);
  const pv = await previewCorrection(D(), p);
  const req = requestId();
  const first = await applyCorrection(D(), a.uid, { payload: p, basisRevision: pv.basisRevision, requestId: req });
  const second = await applyCorrection(D(), a.uid, { payload: p, basisRevision: pv.basisRevision, requestId: req });
  assert.deepEqual([second.alreadyApplied, second.correctionId, second.affectedDates], [true, first.correctionId, first.affectedDates]);
  assert.equal(second.summaries[D1].adminCorrectedPresenceSeconds, 8 * 3600);
  assert.equal((await correctionsOf(e.uid)).length, 1);
  assert.equal(await reasonOf(applyCorrection(D(), a.uid, { payload: addP(e.uid, { effectiveAtMs: at(D1, '18:00') }), basisRevision: pv.basisRevision, requestId: req })), 'failed-precondition/REQUEST_ID_REUSED');
  const other = await adm();
  assert.equal(await reasonOf(applyCorrection(D(), other.uid, { payload: p, basisRevision: pv.basisRevision, requestId: req })), 'failed-precondition/REQUEST_ID_REUSED', 'another administrator cannot reuse the id');
  const marker = (await db.doc(`attendance_correction_requests/${req}`).get()).data()!;
  assert.equal(marker.payloadHash, createHash('sha256').update(JSON.stringify([a.uid, JSON.stringify(Object.keys(p).sort().map((k) => [k, (p as any)[k]]))])).digest('hex'));
});

test('concurrent corrections: exactly one wins; the other is rejected as stale or conflicting; nothing is half-written', async () => {
  const e = await emp(); const a = await adm(); const b = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const out = await addEvent(e.uid, 'CHECK_OUT', at(D1, '16:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  const p1 = { employeeUid: e.uid, date: D1, action: 'CORRECT_TIME', targetEventId: out, effectiveAtMs: at(D1, '17:00'), reason: 'Admin A fix' };
  const p2 = { ...p1, effectiveAtMs: at(D1, '18:00'), reason: 'Admin B fix' };
  const [pv1, pv2] = [await previewCorrection(D(), p1), await previewCorrection(D(), p2)];
  assert.equal(pv1.basisRevision, pv2.basisRevision);
  const results = await Promise.allSettled([
    applyCorrection(D(), a.uid, { payload: p1, basisRevision: pv1.basisRevision, requestId: requestId() }),
    applyCorrection(D(), b.uid, { payload: p2, basisRevision: pv2.basisRevision, requestId: requestId() }),
  ]);
  assert.equal(results.filter((r) => r.status === 'fulfilled').length, 1);
  const lost = results.find((r) => r.status === 'rejected') as PromiseRejectedResult;
  assert.ok(['STALE_PREVIEW', 'CONFLICTING_CORRECTION'].includes(lost.reason.reason), lost.reason.reason);
  assert.equal((await correctionsOf(e.uid)).length, 1);
  assert.equal((await db.collection('attendance_correction_requests').get()).size, 1);
});

test('concurrent duplicate reversal: only one REVERSE record is ever created', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  const add = await apply(a, addP(e.uid));
  const basis = await revBasis(add.correctionId);
  const go = () => reverseCorrection(D(), a.uid, { correctionId: add.correctionId, reason: 'Undo please', basisRevision: basis, requestId: requestId() });
  const results = await Promise.allSettled([go(), go()]);
  assert.equal(results.filter((r) => r.status === 'fulfilled').length, 1);
  assert.equal((await correctionsOf(e.uid)).filter((r) => r.action === 'REVERSE').length, 1);
});

test('stale preview: a late-arriving event after the preview is rejected and nothing is written', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  const p = addP(e.uid);
  const pv = await previewCorrection(D(), p);
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '15:00')); // an automatic (offline) event arrives during the review
  assert.equal(await reasonOf(applyCorrection(D(), a.uid, { payload: p, basisRevision: pv.basisRevision, requestId: requestId() })), 'failed-precondition/STALE_PREVIEW');
  assert.equal((await correctionsOf(e.uid)).length, 0);
  assert.equal((await db.collection('attendance_correction_requests').get()).size, 0, 'a failed apply leaves no idempotency marker');
  const fresh = await previewCorrection(D(), p);
  assert.notEqual(fresh.basisRevision, pv.basisRevision);
  await applyCorrection(D(), a.uid, { payload: p, basisRevision: fresh.basisRevision, requestId: requestId() });
  assert.equal((await correctionsOf(e.uid)).length, 1);
});

// ============================================================================================ isolation and fencing

test('employee data isolation: a correction appears only in the summary of its own employee and exposes no administrator data', async () => {
  const e = await emp(); const f = await emp(); const a = await adm();
  for (const u of [e, f]) await addEvent(u.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e.uid, [at(D1, '09:00')]); await calc(f.uid, [at(D1, '09:00')]);
  await apply(a, addP(e.uid));
  const mine = (await dailyDoc(e.uid, D1))!;
  const theirs = (await dailyDoc(f.uid, D1))!;
  assert.equal(theirs.correctionModel, undefined);
  assert.equal(theirs.corrections, undefined);
  assert.equal(theirs.adminCorrectedPresenceSeconds, undefined);
  const text = JSON.stringify(mine.corrections);
  assert.ok(!text.includes(a.uid) && !text.includes('adminName') && !text.includes('requestId') && !text.includes('basisRevision'));
});

test('a newer summary is never overwritten by an older calculation (fencing)', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  await apply(a, addP(e.uid));
  const ref = db.doc(`daily_attendance/${e.uid}_${D1}`);
  await ref.update({ calcEpoch: 999 });
  await calc(e.uid, [at(D1, '09:00')]); // a worker with an older epoch recomputes
  assert.equal((await ref.get()).data()!.calcEpoch, 999, 'untouched');
});

test('a calculation after the apply is idempotent: the corrected summary is not rewritten', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await calc(e.uid, [at(D1, '09:00')]);
  await apply(a, addP(e.uid));
  const first = (await dailyDoc(e.uid, D1))!;
  await enqueue(D(), e.uid, [at(D1, '17:00')]);
  const r = await processEmployee(D(), e.uid);
  assert.equal(r.datesWritten, 0);
  assert.equal((await dailyDoc(e.uid, D1))!.updatedAt.toMillis(), first.updatedAt.toMillis());
});

// ============================================================================================ Task 14 refinement

/** Fabricates historical corrections directly (privileged setup): `pairs` ADD_EVENTs, each already reversed by a REVERSE record. */
async function fabricateHistory(uid: string, pairs: number, dates: string[]): Promise<void> {
  let batch = db.batch(); let n = 0;
  const flush = async () => { await batch.commit(); batch = db.batch(); n = 0; };
  for (let i = 0; i < pairs; i++) {
    const date = dates[i % dates.length];
    const addRef = db.collection('attendance_corrections').doc(`hist-add-${uid}-${i}`);
    batch.set(addRef, {
      employeeUid: uid, officeId: 'main', action: 'ADD_EVENT', primaryDate: date, dateKeys: [date], eventType: i % 2 ? 'CHECK_OUT' : 'CHECK_IN',
      effectiveAt: Timestamp.fromMillis(at(date, '10:00') + i * 60_000), officeConfigVersion: 1, reason: 'historic', adminUid: 'adminA', adminName: 'A',
      createdAt: Timestamp.fromMillis(1_000 + i), calculationVersion: 2, correctionModel: 1, basisRevision: 'b', requestId: `hist-${i}`,
    });
    batch.set(db.collection('attendance_corrections').doc(`hist-rev-${uid}-${i}`), {
      employeeUid: uid, officeId: 'main', action: 'REVERSE', primaryDate: date, dateKeys: [date], targetCorrectionId: addRef.id, reason: 'historic reversal',
      adminUid: 'adminA', adminName: 'A', createdAt: Timestamp.fromMillis(2_000 + i), calculationVersion: 2, correctionModel: 1, basisRevision: 'b', requestId: `histr-${i}`,
    });
    n += 2;
    if (n >= 400) await flush();
  }
  if (n > 0) await flush();
}

test('A: an employee with 600 historical corrections (reversed / other dates) can still preview, apply, reverse and aggregate; reads stay bounded', async () => {
  const e = await emp(); const a = await adm();
  const winter = Array.from({ length: 20 }, (_, i) => `2026-02-${String(i + 1).padStart(2, '0')}`);
  await addEvent(e.uid, 'CHECK_IN', at('2026-02-25', '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at('2026-02-25', '17:00'));
  await fabricateHistory(e.uid, 300, winter); // 600 documents, all older than the last real check-in
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const metrics = { reads: 0, writes: 0 };
  const seven = ['2026-03-06', '2026-03-07', '2026-03-08', '2026-03-09', D1, D2, D3];
  await enqueueDates(aggDeps(NOW, { metrics }), e.uid, seven);
  const rep = await processEmployee(aggDeps(NOW, { metrics }), e.uid);
  assert.equal(rep.status, 'ok');
  assert.ok((rep.correctionsRead ?? 0) <= 10, `a 7-date chunk read ${rep.correctionsRead} correction documents (600 stored)`);
  assert.equal((await dailyDoc(e.uid, D1))!.openPresence.since.toMillis(), at(D1, '09:00'));

  const before = await eventsOf(e.uid);
  const r = await apply(a, addP(e.uid));
  assert.equal(r.alreadyApplied, false);
  assert.equal((await dailyDoc(e.uid, D1))!.adminCorrectedPresenceSeconds, 8 * 3600);
  const rev = await reverse(a, r.correctionId);
  assert.ok(rev.affectedDates.includes(D1));
  assert.equal((await dailyDoc(e.uid, D1))!.correctionModel, undefined);
  assert.equal(await eventsOf(e.uid), before);
  assert.equal((await correctionsOf(e.uid)).length, 602, 'history is never deleted');

  const m2 = { reads: 0, writes: 0 };
  await enqueueDates(aggDeps(NOW, { metrics: m2 }), e.uid, ['2026-02-26']);
  const rep2 = await processEmployee(aggDeps(NOW, { metrics: m2 }), e.uid);
  assert.equal(rep2.status, 'ok');
  assert.ok((rep2.correctionsRead ?? 0) <= 60, `a date after the last real check-in read ${rep2.correctionsRead}`);
});

test('A: the per-calculation safety limit fails closed visibly (never truncates) and ordinary history does not reach it', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  let batch = db.batch();
  for (let i = 0; i < 250; i++) {
    batch.set(db.collection('attendance_corrections').doc(`flood-${i}`), {
      employeeUid: e.uid, officeId: 'main', action: 'ADD_EVENT', primaryDate: D1, dateKeys: [D1], eventType: 'CHECK_IN', effectiveAt: Timestamp.fromMillis(at(D1, '10:00') + i * 1000),
      officeConfigVersion: 1, reason: 'flood', adminUid: 'adminA', adminName: 'A', createdAt: Timestamp.fromMillis(1000 + i), calculationVersion: 2, correctionModel: 1, basisRevision: 'b', requestId: `fl-${i}`,
    });
    if (i % 200 === 199) { await batch.commit(); batch = db.batch(); }
  }
  await batch.commit();
  await enqueue(D(), e.uid, [at(D1, '09:00')]);
  const rep = await processEmployee(D(), e.uid);
  assert.deepEqual([rep.status, rep.errorCode], ['failed', 'CORRECTION_LIMIT']);
  const d = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([d.calculationStatus, d.reviewRequired], ['INCOMPLETE_CONTEXT', true], 'explicitly incomplete, never wrong totals');
  assert.equal((await workDoc(e.uid))!.lastErrorCode, 'CORRECTION_LIMIT');
  assert.equal(await reasonOf(previewCorrection(D(), addP(e.uid))), 'resource-exhausted/TOO_MANY_CORRECTIONS');
});

test('B: time correction of a timestamp-flagged event removes that anomaly in the real aggregation; location flags stay; original untouched', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const clock = await addEvent(e.uid, 'CHECK_OUT', at(D1, '16:00'), { validationStatus: 'FLAGGED', validationFlags: ['CLOCK_AHEAD'] });
  await calc(e.uid, [at(D1, '09:00')]);
  assert.ok((await dailyDoc(e.uid, D1))!.reviewReasons.includes('FLAGGED_EVENTS'));
  const before = await eventsOf(e.uid);
  await apply(a, { employeeUid: e.uid, date: D1, action: 'CORRECT_TIME', targetEventId: clock, effectiveAtMs: at(D1, '17:00'), reason: 'Clock was ahead' });
  const d = (await dailyDoc(e.uid, D1))!;
  assert.ok(!d.reviewReasons.includes('FLAGGED_EVENTS'));
  assert.ok(d.resolvedReviewReasons.includes('FLAGGED_EVENTS'));
  assert.equal(d.presenceSeconds, 0, 'never upgraded to verified');
  assert.equal(d.adminCorrectedPresenceSeconds, 8 * 3600);
  assert.equal((await correctionsOf(e.uid))[0].original.grade, 'UNVERIFIED', 'the original grade stays in the record');
  assert.equal(await eventsOf(e.uid), before, 'the stored event keeps its flags');

  const e2 = await emp();
  await addEvent(e2.uid, 'CHECK_IN', at(D1, '09:00'));
  const loc = await addEvent(e2.uid, 'CHECK_OUT', at(D1, '16:00'), { validationStatus: 'FLAGGED', validationFlags: ['LOCATION_INCONSISTENT'], locationCheck: 'INCONSISTENT' });
  await calc(e2.uid, [at(D1, '09:00')]);
  await apply(a, { employeeUid: e2.uid, date: D1, action: 'CORRECT_TIME', targetEventId: loc, effectiveAtMs: at(D1, '17:00'), reason: 'Wrong time' });
  const d2 = (await dailyDoc(e2.uid, D1))!;
  assert.ok(d2.reviewReasons.includes('FLAGGED_EVENTS'));
  assert.equal(d2.reviewState, 'OPEN');
});

test('C: acknowledged -> resolved by a correction -> reasons reappear through a late event = REOPENED; an identical re-delivery changes nothing', async () => {
  const e = await emp(); const a = await adm();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00'));
  const stray = await addEvent(e.uid, 'CHECK_OUT', at(D1, '18:00'), { id: 'stray-out-1' });
  await calc(e.uid, [at(D1, '09:00')]);
  const ackP = { employeeUid: e.uid, date: D1, reason: 'Seen, will be fixed later' };
  const pv = await previewCorrection(D(), { ...ackP, action: 'ACKNOWLEDGE' });
  await acknowledgeReview(D(), a.uid, { ...ackP, basisRevision: pv.basisRevision, requestId: requestId() });
  const acked = (await dailyDoc(e.uid, D1))!;
  assert.equal(acked.reviewState, 'ACKNOWLEDGED');

  await addEvent(e.uid, 'CHECK_OUT', at(D1, '18:00'), { id: stray });
  await calc(e.uid, [at(D1, '18:00')]);
  const again = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([again.reviewState, again.reviewEvidenceDigest], ['ACKNOWLEDGED', acked.reviewEvidenceDigest]);

  await apply(a, { employeeUid: e.uid, date: D1, action: 'EXCLUDE_EVENT', targetEventId: stray, reason: 'Duplicate exit' });
  const resolved = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([resolved.reviewRequired, resolved.reviewState], [false, 'RESOLVED']);

  await addEvent(e.uid, 'CHECK_OUT', at(D1, '18:30'));
  await calc(e.uid, [at(D1, '18:30')]);
  const re = (await dailyDoc(e.uid, D1))!;
  assert.equal(re.reviewRequired, true);
  assert.equal(re.reviewState, 'REOPENED');
  assert.notEqual(re.reviewEvidenceDigest, acked.reviewEvidenceDigest);
});
