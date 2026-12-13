// Reliability audit of the aggregation boundaries, against the REAL Firestore emulator, WITHOUT the Functions emulator (deterministic
// interleavings). Seams, all labelled: an injected clock; a failpoint that throws at a named step; a MOCK db whose transaction fails
// (the only way to exercise "enqueue could not be recorded"); seeded work records standing for a terminated worker.
import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { backfillEvents, enqueue, processEmployee, reconcile, rescanEmployee } from '../src/attendance/aggregation/service';
import { handleCommitted } from '../src/attendance/aggregation/triggers';
import { saveOffice } from '../src/office/office_service';
import { cleanupOwned, db, deps, makeUser, officeInput, resetOfficeState } from './support';
import { D1, D2, addEvent, aggDeps, at, dailyDoc, workDoc } from './aggregation_support';

const JAN1 = new Date(Date.UTC(2026, 0, 1));
const emp = (over: Parameters<typeof makeUser>[1] = {}) => makeUser('employee', { createdAt: JAN1, ...over });
const NOW = at(D2, '12:00');

after(async () => { await cleanupOwned(); await resetOfficeState(); });
beforeEach(async () => {
  for (const c of ['daily_attendance', 'aggregation_work', 'aggregation_runs']) await db.recursiveDelete(db.collection(c));
  await resetOfficeState();
  await saveOffice(deps({ now: () => new Date(Date.UTC(2026, 0, 2)) }), 'adminA', officeInput());
});

const pair = async (uid: string) => { await addEvent(uid, 'CHECK_IN', at(D1, '09:00')); await addEvent(uid, 'CHECK_OUT', at(D1, '11:00')); };

// ---------------------------------------------------------------------------- failure BEFORE the durable enqueue

test('a failure to record the pending work is NOT swallowed: the delivery is retried and the retry recovers the event (MOCK db for the failure)', async () => {
  const e = await emp();
  await pair(e.uid);
  const failing = async () => { throw Object.assign(new Error('unavailable'), { code: 14 }); };
  const broken = { db: { collection: () => ({ doc: () => ({ set: failing }) }), runTransaction: failing } } as never;
  await assert.rejects(handleCommitted(broken, e.uid, [at(D1, '11:00')], 'attendance_event'), /unavailable/, 'rethrown so the platform retries (retry: true)');
  assert.equal(await workDoc(e.uid), undefined, 'nothing durable was recorded by the failed attempt');
  // The platform's retry of the SAME delivery, with a healthy database:
  await handleCommitted(aggDeps(NOW), e.uid, [at(D1, '11:00')], 'attendance_event');
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 7200);
});

// ---------------------------------------------------------------------------- failure AFTER the enqueue, before processing

test('an enqueue that is never processed stays durable and is completed by reconciliation', async () => {
  const e = await emp();
  await pair(e.uid);
  await enqueue(aggDeps(NOW), e.uid, [at(D1, '11:00')]); // the process dies right here
  const w = (await workDoc(e.uid))!;
  assert.equal(Object.keys(w.dirtyTimes).length, 1);
  assert.ok(w.nextAttemptAt, 'visible to reconciliation');
  assert.equal(await dailyDoc(e.uid, D1), undefined);
  const r = await reconcile(aggDeps(NOW + 1000));
  assert.ok(r.employeesProcessed >= 1);
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 7200);
});

// ---------------------------------------------------------------------------- failure DURING summary persistence

test('a failure just before the summary commit publishes nothing, keeps every marker, and reconciliation completes it (INJECTED failpoint)', async () => {
  const e = await emp();
  await pair(e.uid);
  let clock = NOW;
  const now = () => new Date(clock);
  await enqueue({ db, now }, e.uid, [at(D1, '11:00')]);
  const r = await processEmployee({ db, now, failpoint: (s) => { if (s === 'before_commit') throw new Error('injected'); } }, e.uid);
  assert.equal(r.status, 'failed');
  assert.equal(await dailyDoc(e.uid, D1), undefined, 'the commit is atomic: no partial summary');
  const w = (await workDoc(e.uid))!;
  assert.ok(Object.keys(w.dirtyDates).length >= 1, 'the expanded dates are durable');
  clock += 5 * 60_000;
  await reconcile({ db, now });
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 7200);
});

// ---------------------------------------------------------------------------- lost trigger delivery + pre-existing events (backfill)

test('events whose trigger never fired (lost delivery) or that predate aggregation are summarized by the backfill, idempotently', async () => {
  const a = await emp();
  const b = await emp();
  await pair(a.uid);
  await addEvent(b.uid, 'CHECK_IN', at(D1, '08:00'));
  await addEvent(b.uid, 'CHECK_OUT', at(D1, '17:00'));
  assert.equal(await workDoc(a.uid), undefined, 'no trigger ever ran: no work record exists');
  const r = await backfillEvents(aggDeps(NOW), { limit: 100 });
  assert.deepEqual([r.status, r.done], ['ok', true]);
  assert.equal((await dailyDoc(a.uid, D1))!.presenceSeconds, 7200);
  assert.equal((await dailyDoc(b.uid, D1))!.presenceSeconds, 9 * 3600);
  assert.equal((await db.collection('daily_attendance').where('employeeUid', '==', a.uid).get()).size, 1, 'no duplicate summaries');
  // A full second pass changes nothing (idempotent): no rewrite.
  const before = (await dailyDoc(a.uid, D1))!.updatedAt.toMillis();
  await backfillEvents(aggDeps(NOW + 1000), { restart: true, limit: 100 });
  assert.equal((await dailyDoc(a.uid, D1))!.updatedAt.toMillis(), before);
});

test('the backfill is bounded and resumable from a durable cursor, and an overlapping run is refused', async () => {
  const e = await emp();
  for (let i = 0; i < 5; i++) { await addEvent(e.uid, 'CHECK_IN', at(D1, `0${i + 1}:00`) + i * 1000); await addEvent(e.uid, 'CHECK_OUT', at(D1, `0${i + 1}:30`) + i * 1000); }
  const first = await backfillEvents(aggDeps(NOW), { limit: 3 });
  assert.deepEqual([first.scanned, first.done], [3, false]);
  const cursor = (await db.doc('aggregation_runs/backfill').get()).data()!;
  assert.ok(cursor.cursorId, 'the cursor is durable');
  const total = (await db.collection('attendance_events').get()).size; // earlier tests' events are visited too
  let scanned = first.scanned;
  let last = first;
  for (let i = 0; i < 6 && !last.done; i++) { last = await backfillEvents(aggDeps(NOW), { limit: 3 }); scanned += last.scanned; }
  assert.equal(scanned, total, 'every event is visited exactly once across the pages');
  assert.equal(last.done, true);
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 5 * 1800);
  // Overlap protection.
  await db.doc('aggregation_runs/backfill').update({ owner: 'someone', leaseUntil: Timestamp.fromMillis(NOW + 60_000) });
  assert.equal((await backfillEvents(aggDeps(NOW), { restart: true })).status, 'skipped');
});

test('the backfill respects eligibility history: legacy (baseline) employees stay unverified, nothing is fabricated', async () => {
  const legacy = await emp({ history: 'baseline', historyAt: new Date(at(D2, '00:00')) });
  await pair(legacy.uid);
  await backfillEvents(aggDeps(NOW), { limit: 100 });
  const doc = (await dailyDoc(legacy.uid, D1))!;
  assert.deepEqual([doc.presenceSeconds, doc.unverifiedPresenceSeconds, doc.reviewRequired], [0, 7200, true]);
  const events = await db.collection('attendance_events').where('employeeUid', '==', legacy.uid).get();
  assert.equal(events.size, 2, 'the immutable events were not touched or added to');
});

// ---------------------------------------------------------------------------- the dirty-range limit is explicit and recoverable

test('a range beyond the dirty-date limit is an explicit DIRTY_OVERFLOW (no zero summary is published) and rescanEmployee recovers it', async () => {
  const e = await emp();
  const old = Date.UTC(2024, 8, 1, 4, 0); // an entry 15+ months ago that never got an exit
  await addEvent(e.uid, 'CHECK_IN', old, { receivedAtMs: old + 5000 });
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '10:00'));
  const history = { provenance: 'PROVISIONED' as const };
  void history;
  await db.recursiveDelete(db.collection('employee_eligibility').doc(e.uid));
  await db.doc(`employee_eligibility/${e.uid}/transitions/v000001`).set({ uid: e.uid, version: 1, isActive: true, previousIsActive: null, effectiveAt: Timestamp.fromMillis(Date.UTC(2024, 0, 1)), cause: 'PROVISIONED', changedBy: 't', operationId: 't' });
  await db.doc(`employee_eligibility/${e.uid}`).set({ uid: e.uid, currentVersion: 1, currentIsActive: true, firstEffectiveAt: Timestamp.fromMillis(Date.UTC(2024, 0, 1)), provenance: 'PROVISIONED', updatedAt: Timestamp.fromMillis(Date.UTC(2024, 0, 1)) });
  const d = aggDeps(NOW);
  await enqueue(d, e.uid, [at(D1, '09:00')]);
  const r = await processEmployee(d, e.uid);
  assert.deepEqual([r.status, r.errorCode], ['failed', 'DIRTY_OVERFLOW']);
  const w = (await workDoc(e.uid))!;
  assert.deepEqual([w.overflow, w.lastErrorCode], [true, 'DIRTY_OVERFLOW']);
  assert.equal((await db.collection('daily_attendance').where('employeeUid', '==', e.uid).get()).size, 0, 'nothing was published: no incomplete zero is shown as attendance');
  // Recovery: re-mark the range in windows until nothing is left, then the normal worker completes it.
  let from = '2024-09-01';
  let guard = 0;
  for (;;) {
    const res = await rescanEmployee(aggDeps(NOW), e.uid, { from, to: D2 });
    for (let i = 0; i < 40; i++) { const p = await processEmployee(aggDeps(NOW), e.uid); if (p.status !== 'continues') break; }
    if (res.next === null) break;
    from = res.next;
    assert.ok(++guard < 10);
  }
  for (let i = 0; i < 60; i++) { const p = await processEmployee(aggDeps(NOW), e.uid); if (p.status === 'idle' || p.status === 'ok') { const w2 = (await workDoc(e.uid))!; if (!Object.keys(w2.dirtyDates).length) break; } }
  const after2 = (await workDoc(e.uid))!;
  assert.deepEqual([after2.overflow, Object.keys(after2.dirtyDates).length, Object.keys(after2.dirtyTimes).length], [false, 0, 0], 'the work is fully drained');
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.equal(doc.presenceSeconds, 3600);
  assert.equal(doc.quality.unmatchedCheckInCount, 0);
  const oldDoc = (await dailyDoc(e.uid, '2024-09-01'))!;
  assert.equal(oldDoc.quality.unmatchedCheckInCount, 1, 'the abandoned entry is reported on its own date');
  assert.equal(oldDoc.presenceSeconds, 0);
});

test('an incomplete (context-limited) summary is never a confirmed zero: it is flagged and recoverable', async () => {
  const e = await emp();
  for (let i = 0; i < 4; i++) { await addEvent(e.uid, 'CHECK_IN', at(D1, `0${i * 2 + 1}:00`)); await addEvent(e.uid, 'CHECK_OUT', at(D1, `0${i * 2 + 2}:00`)); }
  const d = aggDeps(NOW, { limits: { maxEventsPerCalc: 5 } });
  await enqueue(d, e.uid, [at(D1, '08:00')]);
  await processEmployee(d, e.uid);
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([doc.calculationStatus, doc.presenceSeconds, doc.reviewRequired, doc.status, doc.summaryStatus], ['INCOMPLETE_CONTEXT', 0, true, 'INCOMPLETE', 'REVIEW_REQUIRED']);
  const w = (await workDoc(e.uid))!;
  assert.equal(w.lastErrorCode, 'CONTEXT_LIMIT');
  assert.ok(w.nextAttemptAt, 'recoverable: scheduled for another attempt');
  const recovered = await reconcile(aggDeps(NOW + 24 * 3600_000));
  assert.ok(recovered.employeesProcessed >= 1);
  assert.deepEqual([(await dailyDoc(e.uid, D1))!.calculationStatus, (await dailyDoc(e.uid, D1))!.presenceSeconds], ['COMPLETE', 4 * 3600]);
});
