// REAL integration tests: the Firestore triggers run inside the Functions emulator against the Firestore/Auth emulators. Events are
// committed to `attendance_events` (directly for most tests; through the REAL ingestAttendanceEvents callable for the end-to-end ones)
// and the tests wait for `daily_attendance` to appear. Nothing here calls the aggregation service directly or injects a failure.
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { localDateOf } from '../src/attendance/calc';
import { saveOffice } from '../src/office/office_service';
import { FUNCTIONS_HOST, PROJECT_ID, callFn, cleanupOwned, db, deps, eventPayload, idToken, makeUser, officeInput, resetOfficeState } from './support';
import { addEvent, at, dailyDoc, until, workDoc } from './aggregation_support';

const TZ = 'Asia/Kolkata';
const DAY = 86_400_000;
const date = (daysAgo: number) => localDateOf(Date.now() - daysAgo * DAY, TZ);
const YDAY = date(1);
const BEFORE = date(2);
const JAN1 = new Date(Date.UTC(2026, 0, 1));

after(async () => { await cleanupOwned(); await resetOfficeState(); });

const emp = () => makeUser('employee', { createdAt: JAN1 });
const waitDaily = async (uid: string, d: string, pred: (x: any) => boolean, what: string) => {
  let last: any;
  try {
    return await until(async () => { last = await dailyDoc(uid, d); return last && pred(last) ? last : undefined; }, what, 40_000);
  } catch (e) {
    const brief = last && { p: last.presenceSeconds, u: last.unverifiedPresenceSeconds, s: last.summaryStatus, r: last.reviewReasons, q: last.quality };
    throw new Error(`${(e as Error).message}; last summary: ${JSON.stringify(brief)}`);
  }
};

test('a committed attendance event automatically creates and updates the daily summary (real Firestore trigger)', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(YDAY, '09:00'));
  const first = await waitDaily(e.uid, YDAY, (x) => x.firstCheckIn !== null, 'the first summary');
  assert.equal(first.employeeUid, e.uid);
  assert.equal(first.officeId, 'main');
  assert.equal(first.presenceSeconds, 0, 'an open interval is not confirmed presence');
  assert.equal(first.openPresence.since.toMillis(), at(YDAY, '09:00'));

  await addEvent(e.uid, 'CHECK_OUT', at(YDAY, '11:00'));
  const done = await waitDaily(e.uid, YDAY, (x) => x.presenceSeconds === 7_200, 'the check-out to update confirmed presence');
  assert.deepEqual([done.checkInCount, done.checkOutCount, done.currentStatus, done.timezone, done.calculationVersion], [1, 1, 'OUTSIDE', TZ, 2]);
  assert.equal(done.openPresence, null);
  assert.ok(done.updatedAt instanceof Timestamp);
  assert.ok(done.calcEpoch >= 1);
  // The work document is bookkeeping only: nothing pending afterwards.
  const w = await until(async () => { const x = await workDoc(e.uid); return x && Object.keys(x.dirtyTimes).length + Object.keys(x.dirtyDates).length === 0 ? x : undefined; }, 'an idle work document');
  assert.equal(w.leaseOwner, null);
});

test('multiple visits through the real trigger give the exact presence and break totals', async () => {
  const e = await emp();
  const plan: Array<['CHECK_IN' | 'CHECK_OUT', string]> = [
    ['CHECK_IN', '09:00'], ['CHECK_OUT', '11:00'], ['CHECK_IN', '11:20'], ['CHECK_OUT', '13:00'],
    ['CHECK_IN', '14:00'], ['CHECK_OUT', '16:00'], ['CHECK_IN', '16:10'], ['CHECK_OUT', '18:00'],
  ];
  for (const [type, t] of plan) await addEvent(e.uid, type, at(YDAY, t));
  const doc = await waitDaily(e.uid, YDAY, (x) => x.presenceSeconds === 27_000 && x.breakSeconds === 5_400, 'the final totals');
  assert.deepEqual([doc.checkInCount, doc.checkOutCount, doc.summaryStatus], [4, 4, 'COMPLETED_OBSERVED']);
  assert.equal(doc.status, 'OPEN', 'never FINALIZED');
});

test('a late-arriving event (earlier detection time) corrects an existing summary through the real trigger', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(YDAY, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(YDAY, '18:00'));
  await waitDaily(e.uid, YDAY, (x) => x.presenceSeconds === 9 * 3600, 'the nine-hour summary');
  await addEvent(e.uid, 'CHECK_OUT', at(YDAY, '12:00'), { receivedAtMs: Date.now() });
  await addEvent(e.uid, 'CHECK_IN', at(YDAY, '13:00'), { receivedAtMs: Date.now() });
  const fixed = await waitDaily(e.uid, YDAY, (x) => x.presenceSeconds === 8 * 3600 && x.breakSeconds === 3600, 'the corrected totals');
  assert.equal(fixed.checkInCount, 2);
});

test('overnight attendance updates both dates automatically', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(BEFORE, '23:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(YDAY, '02:00'));
  const a = await waitDaily(e.uid, BEFORE, (x) => x.presenceSeconds === 3600, 'the first date');
  const b = await waitDaily(e.uid, YDAY, (x) => x.presenceSeconds === 7200, 'the second date');
  assert.equal(a.openPresence, null);
  assert.equal(b.carriedOverPresence, true);
  assert.equal(b.firstCheckIn, null);
});

test('flagged events and missing eligibility never inflate confirmed totals (real trigger)', async () => {
  const flagged = await emp();
  await addEvent(flagged.uid, 'CHECK_IN', at(YDAY, '09:00'), { validationStatus: 'FLAGGED', validationFlags: ['LOCATION_INCONSISTENT'] });
  await addEvent(flagged.uid, 'CHECK_OUT', at(YDAY, '10:00'));
  const noHistory = await makeUser('employee', { createdAt: JAN1, history: 'none' });
  await addEvent(noHistory.uid, 'CHECK_IN', at(YDAY, '09:00'));
  await addEvent(noHistory.uid, 'CHECK_OUT', at(YDAY, '10:00'));
  const f = await waitDaily(flagged.uid, YDAY, (x) => x.unverifiedPresenceSeconds === 3600, 'the flagged summary');
  const n = await waitDaily(noHistory.uid, YDAY, (x) => x.unverifiedPresenceSeconds === 3600, 'the no-history summary');
  for (const doc of [f, n]) assert.deepEqual([doc.presenceSeconds, doc.reviewRequired, doc.summaryStatus], [0, true, 'REVIEW_REQUIRED']);
});

test('end to end: the REAL ingestion callable acknowledges, and the summary then appears automatically', async () => {
  await resetOfficeState();
  await saveOffice(deps({ now: () => new Date(Date.now() - 20 * DAY) }), 'adminA', officeInput());
  const e = await emp();
  const token = await idToken(e.email);
  const base = { source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', officeConfigVersion: 1 };
  const inEv = eventPayload(e.uid, { ...base, type: 'CHECK_IN', detectedAtMs: at(YDAY, '09:00') });
  // An exit is reported near/outside the boundary (at the centre ingestion would, correctly, FLAG it as location-inconsistent).
  const outEv = eventPayload(e.uid, { ...base, type: 'CHECK_OUT', detectedAtMs: at(YDAY, '11:30'), latitude: 18.5214, longitude: 73.8567 });
  const ack = await callFn('ingestAttendanceEvents', { schemaVersion: 1, events: [inEv, outEv] }, token);
  assert.equal(ack.status, 200, ack.raw);
  assert.deepEqual(ack.data.results.map((r: any) => r.outcome), ['accepted', 'accepted'], 'acknowledged by the ingestion function itself');
  const doc = await waitDaily(e.uid, YDAY, (x) => x.presenceSeconds === 9_000, 'the summary produced from ingested events');
  assert.deepEqual([doc.firstCheckIn.toMillis(), doc.lastCheckOut.toMillis()], [at(YDAY, '09:00'), at(YDAY, '11:30')]);
});

test('a REAL aggregation failure never touches ingestion; the event is kept and reconciliation recovers it', async () => {
  await resetOfficeState();
  await saveOffice(deps({ now: () => new Date(Date.now() - 20 * DAY) }), 'adminA', officeInput());
  const e = await emp();
  // A genuine, operator-visible failure condition: the employee's work record is flagged as overflowed, so aggregation fails with
  // DIRTY_OVERFLOW. (No code path is mocked: this is how the real service reacts to that stored state.)
  await db.doc(`aggregation_work/${e.uid}`).set({
    uid: e.uid, generation: 0, epoch: 0, dirtyTimes: {}, dirtyDates: {}, overflow: true, leaseOwner: null, leaseUntil: null,
    nextAttemptAt: null, attempts: 0, lastErrorCode: null, lastSuccessAt: null,
  });
  const token = await idToken(e.email);
  const ev = eventPayload(e.uid, { source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', officeConfigVersion: 1, type: 'CHECK_IN', detectedAtMs: at(YDAY, '09:00') });
  const ack = await callFn('ingestAttendanceEvents', { schemaVersion: 1, events: [ev] }, token);
  assert.equal(ack.data.results[0].outcome, 'accepted', 'ingestion is acknowledged although aggregation cannot run');
  assert.equal((await db.doc(`attendance_events/${ev.id}`).get()).exists, true, 'the original event is stored');
  const failed = await until(async () => { const w = await workDoc(e.uid); return w?.lastErrorCode === 'DIRTY_OVERFLOW' ? w : undefined; }, 'the recorded failure');
  assert.equal(failed.leaseOwner, null);
  assert.equal(await dailyDoc(e.uid, YDAY), undefined, 'no summary was published from a failed run');
  // The operator resolves the condition; reconciliation (the emulator-only entry point) completes the pending work.
  await db.doc(`aggregation_work/${e.uid}`).update({ overflow: false, nextAttemptAt: Timestamp.fromMillis(Date.now() - 1000) });
  const res = await fetch(`http://${FUNCTIONS_HOST}/${PROJECT_ID}/asia-south1/reconcileAggregationEmulator`, { method: 'POST' });
  assert.equal(res.status, 200);
  const report = (await res.json()) as { status: string };
  assert.ok(['ok', 'skipped'].includes(report.status));
  const doc = await waitDaily(e.uid, YDAY, (x) => x.firstCheckIn !== null, 'the summary recovered by reconciliation');
  assert.equal(doc.employeeUid, e.uid);
});

test('an eligibility change made by the REAL setEmployeeActive function re-evaluates the open interval through the transition trigger', async () => {
  const admin = await makeUser('admin');
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(YDAY, '10:00'));
  const open = await waitDaily(e.uid, YDAY, (x) => x.openPresence !== null, 'the open interval');
  assert.equal(open.openPresence.endsAtEligibility, null);
  const r = await callFn('setEmployeeActive', { uid: e.uid, isActive: false }, await idToken(admin.email));
  assert.equal(r.status, 200, r.raw);
  const bounded = await waitDaily(e.uid, YDAY, (x) => x.openPresence?.endsAtEligibility != null, 'the eligibility-bounded interval');
  assert.ok(bounded.openPresence.endsAtEligibility.toMillis() > at(YDAY, '10:00'));
  assert.equal(bounded.presenceSeconds, 0, 'nothing became confirmed, and no check-out was invented');
});

test('the emulator-only reconciliation entry point answers, and refuses anything but POST', async () => {
  const url = `http://${FUNCTIONS_HOST}/${PROJECT_ID}/asia-south1/reconcileAggregationEmulator`;
  assert.equal((await fetch(url, { method: 'GET' })).status, 404);
  const ok = await fetch(url, { method: 'POST' });
  assert.equal(ok.status, 200);
  assert.ok(['ok', 'skipped'].includes(((await ok.json()) as { status: string }).status));
});
