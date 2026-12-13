// DIRECT-INVOCATION tests of the aggregation service against the REAL Firestore/Auth emulators.
// Run WITHOUT the Functions emulator (`npm run test:direct`): with it, the real Firestore triggers would race these deterministic
// interleavings. Real trigger behaviour is covered separately by aggregation_triggers.test.ts.
// Seams used (clearly NOT real infrastructure faults): an injected clock, a failpoint that throws at a named step, hooks that pause a
// worker at a named step, and seeded work documents that represent the state a terminated worker leaves behind.
import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { calculateDailyAttendance } from '../src/attendance/calc';
import { materialOf, summaryToDoc } from '../src/attendance/aggregation/logic';
import { enqueue, processEmployee, reconcile } from '../src/attendance/aggregation/service';
import { loadChain, appendTransition, headRef } from '../src/employees/eligibility';
import { saveOffice } from '../src/office/office_service';
import { cleanupOwned, db, deps, makeUser, officeInput, resetOfficeState } from './support';
import { D1, D2, D3, addEvent, aggDeps, at, dailyDoc, deleteDaily, workDoc, withoutReviewFields } from './aggregation_support';

const JAN1 = new Date(Date.UTC(2026, 0, 1));
const emp = (over: Parameters<typeof makeUser>[1] = {}) => makeUser('employee', { createdAt: JAN1, ...over });

after(async () => { await cleanupOwned(); await resetOfficeState(); });
beforeEach(async () => {
  // The direct suite owns this isolated emulator: start every test from empty aggregation state (the reconciliation sweep is global).
  for (const c of ['daily_attendance', 'aggregation_work', 'aggregation_runs']) await db.recursiveDelete(db.collection(c));
  await resetOfficeState();
  await saveOffice(deps({ now: () => new Date(Date.UTC(2026, 0, 2)) }), 'adminA', officeInput()); // office v1, Asia/Kolkata
});

const run = async (uid: string, times: number[], asOf: number, over: Parameters<typeof aggDeps>[1] = {}) => {
  const d = aggDeps(asOf, over);
  await enqueue(d, uid, times);
  return processEmployee(d, uid);
};

// ----------------------------------------------------------------------------- core behaviour

test('first check-in creates a provisional daily summary with the open interval stored as its start', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const r = await run(e.uid, [at(D1, '09:00')], at(D1, '10:00'));
  assert.equal(r.status, 'ok');
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([doc.employeeUid, doc.officeId, doc.date, doc.timezone, doc.currentStatus, doc.status, doc.summaryStatus, doc.calculationVersion], [e.uid, 'main', D1, 'Asia/Kolkata', 'INSIDE', 'OPEN', 'PROVISIONAL', 2]);
  assert.equal(doc.presenceSeconds, 0, 'open time is never confirmed presence');
  assert.equal((doc.openPresence.since as Timestamp).toMillis(), at(D1, '09:00'));
  assert.equal((doc.firstCheckIn as Timestamp).toMillis(), at(D1, '09:00'));
  assert.equal((doc.calculationAsOf as Timestamp).toMillis(), at(D1, '10:00'));
  assert.ok(doc.updatedAt instanceof Timestamp, 'server updatedAt');
  const w = (await workDoc(e.uid))!;
  assert.deepEqual([Object.keys(w.dirtyTimes), Object.keys(w.dirtyDates), w.nextAttemptAt, w.leaseOwner, w.lastErrorCode], [[], [], null, null, null]);
});

test('a check-out updates confirmed presence; several visits calculate breaks', async () => {
  const e = await emp();
  const times: Array<['CHECK_IN' | 'CHECK_OUT', string]> = [
    ['CHECK_IN', '09:00'], ['CHECK_OUT', '11:00'], ['CHECK_IN', '11:20'], ['CHECK_OUT', '13:00'],
    ['CHECK_IN', '14:00'], ['CHECK_OUT', '16:00'], ['CHECK_IN', '16:10'], ['CHECK_OUT', '18:00'],
  ];
  for (const [type, t] of times) {
    await addEvent(e.uid, type, at(D1, t));
    await run(e.uid, [at(D1, t)], at(D1, '19:00'));
  }
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([doc.presenceSeconds, doc.breakSeconds, doc.checkInCount, doc.checkOutCount], [27_000, 5_400, 4, 4]);
  assert.equal((doc.lastCheckOut as Timestamp).toMillis(), at(D1, '18:00'));
  assert.equal(doc.openPresence, null);
});

test('duplicate trigger delivery is idempotent: no double counting and no rewrite', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '11:00'));
  await run(e.uid, [at(D1, '11:00')], at(D1, '12:00'));
  const first = (await dailyDoc(e.uid, D1))!;
  for (let i = 0; i < 3; i++) {
    const r = await run(e.uid, [at(D1, '11:00')], at(D1, '12:00'));
    assert.equal(r.datesWritten, 0, 'an identical result is not rewritten');
  }
  const again = (await dailyDoc(e.uid, D1))!;
  assert.equal(again.presenceSeconds, 7_200);
  assert.deepEqual((again.updatedAt as Timestamp).toMillis(), (first.updatedAt as Timestamp).toMillis());
  assert.equal((await db.collection('daily_attendance').where('employeeUid', '==', e.uid).get()).size, 1);
});

test('a late event corrects an existing summary', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '18:00'));
  await run(e.uid, [at(D1, '18:00')], at(D1, '19:00'));
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 9 * 3600);
  // A lunch exit/entry was recorded offline and arrives hours later (detected 12:00/13:00, received 21:00).
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '12:00'), { receivedAtMs: at(D1, '21:00') });
  await addEvent(e.uid, 'CHECK_IN', at(D1, '13:00'), { receivedAtMs: at(D1, '21:00') });
  await run(e.uid, [at(D1, '12:00'), at(D1, '13:00')], at(D1, '22:00'));
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([doc.presenceSeconds, doc.breakSeconds], [8 * 3600, 3600]);
});

test('overnight events update both affected dates', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '23:00'));
  await run(e.uid, [at(D1, '23:00')], at(D1, '23:30'));
  assert.equal((await dailyDoc(e.uid, D1))!.summaryStatus, 'PROVISIONAL');
  await addEvent(e.uid, 'CHECK_OUT', at(D2, '02:00'));
  await run(e.uid, [at(D2, '02:00')], at(D2, '03:00'));
  const a = (await dailyDoc(e.uid, D1))!;
  const b = (await dailyDoc(e.uid, D2))!;
  assert.equal(a.presenceSeconds, 3_600);
  assert.equal(a.openPresence, null, 'the earlier date was corrected from open to confirmed');
  assert.equal(b.presenceSeconds, 7_200);
  assert.equal(b.carriedOverPresence, true);
  assert.equal(b.firstCheckIn, null, 'carried-over presence is not an arrival');
});

test('flagged events do not inflate confirmed totals', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'), { validationStatus: 'FLAGGED', validationFlags: ['STALE_OFFICE_VERSION'] });
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '10:00'));
  await run(e.uid, [at(D1, '10:00')], at(D2, '12:00'));
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([doc.presenceSeconds, doc.unverifiedPresenceSeconds, doc.reviewRequired, doc.summaryStatus], [0, 3600, true, 'REVIEW_REQUIRED']);
  assert.equal(doc.quality.flaggedEventCount, 1);
});

test('missing eligibility history prevents confirmed totals', async () => {
  const e = await emp({ history: 'none' });
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '10:00'));
  await run(e.uid, [at(D1, '10:00')], at(D2, '12:00'));
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([doc.presenceSeconds, doc.unverifiedPresenceSeconds, doc.reviewRequired], [0, 3600, true]);
  assert.ok((doc.reviewReasons as string[]).includes('ELIGIBILITY_UNVERIFIED'));
});

test('an eligibility change bounds the open interval and is applied without any new attendance event', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '10:00'));
  await run(e.uid, [at(D1, '10:00')], at(D1, '15:00'));
  assert.equal((await dailyDoc(e.uid, D1))!.openPresence.elapsedSecondsAsOf, 5 * 3600);
  // The employee is deactivated at 12:00 (a transition appended exactly as `setEmployeeActive` does, then enqueued as the trigger would).
  await db.runTransaction(async (tx) => {
    const head = await tx.get(headRef(db, e.uid));
    appendTransition(tx, db, e.uid, head, { isActive: false, previousIsActive: true, effectiveAt: new Date(at(D1, '12:00')), cause: 'STATUS_CHANGE', changedBy: 'adminA', operationId: 't' }, 'PROVISIONED');
  });
  assert.equal((await loadChain(db, e.uid)).kind, 'ok');
  await run(e.uid, [at(D1, '12:00')], at(D1, '15:00'));
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.equal((doc.openPresence.endsAtEligibility as Timestamp).toMillis(), at(D1, '12:00'));
  assert.equal(doc.openPresence.elapsedSecondsAsOf, 2 * 3600, 'bounded by the eligibility change');
  assert.equal(doc.currentStatus, 'UNKNOWN');
  assert.equal(doc.presenceSeconds, 0);
});

test('office history changes are respected: equal geometry pairs across versions, a moved office never does', async () => {
  const clock = (d: number) => ({ now: () => new Date(Date.UTC(2026, 0, d)) });
  await saveOffice(deps(clock(3)), 'adminA', officeInput({ name: 'Renamed', expectedVersion: 1 })); // v2: same geometry
  await saveOffice(deps(clock(4)), 'adminA', officeInput({ name: 'Renamed', latitude: 18.6, expectedVersion: 2 })); // v3: moved
  const same = await emp();
  await addEvent(same.uid, 'CHECK_IN', at(D1, '09:00'), { officeConfigVersion: 1 });
  await addEvent(same.uid, 'CHECK_OUT', at(D1, '10:00'), { officeConfigVersion: 2 });
  await run(same.uid, [at(D1, '10:00')], at(D2, '12:00'));
  assert.equal((await dailyDoc(same.uid, D1))!.presenceSeconds, 3600);
  const moved = await emp();
  await addEvent(moved.uid, 'CHECK_IN', at(D1, '09:00'), { officeConfigVersion: 1 });
  await addEvent(moved.uid, 'CHECK_OUT', at(D1, '10:00'), { officeConfigVersion: 3 });
  await run(moved.uid, [at(D1, '10:00')], at(D2, '12:00'));
  const doc = (await dailyDoc(moved.uid, D1))!;
  assert.equal(doc.presenceSeconds, 0);
  assert.deepEqual([doc.quality.unmatchedCheckInCount, doc.quality.unmatchedCheckOutCount], [1, 1]);
});

test('employee isolation: two employees with overlapping events never mix', async () => {
  const a = await emp();
  const b = await emp();
  await addEvent(a.uid, 'CHECK_IN', at(D1, '09:00')); await addEvent(a.uid, 'CHECK_OUT', at(D1, '11:00'));
  await addEvent(b.uid, 'CHECK_IN', at(D1, '09:30')); await addEvent(b.uid, 'CHECK_OUT', at(D1, '10:00'));
  await run(a.uid, [at(D1, '11:00')], at(D2, '12:00'));
  await run(b.uid, [at(D1, '10:00')], at(D2, '12:00'));
  assert.equal((await dailyDoc(a.uid, D1))!.presenceSeconds, 7200);
  assert.equal((await dailyDoc(b.uid, D1))!.presenceSeconds, 1800);
  assert.equal((await dailyDoc(a.uid, D1))!.employeeUid, a.uid);
});

// ----------------------------------------------------------------------------- fencing and concurrency

test('concurrent calculations: a stale worker cannot overwrite a newer result', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '11:00'));
  let clock = at(D1, '20:00');
  const now = () => new Date(clock);
  await enqueue({ db, now }, e.uid, [at(D1, '11:00')]);

  let reachedContext!: () => void;
  const aReached = new Promise<void>((r) => { reachedContext = r; });
  let release!: () => void;
  const aMayCommit = new Promise<void>((r) => { release = r; });
  const workerA = processEmployee({ db, now, owner: 'A', hooks: { afterContext: async () => { reachedContext(); await aMayCommit; } } }, e.uid);
  await aReached; // A has read its (soon stale) context
  // Meanwhile a new event arrives, A's lease expires, and worker B claims and commits the newer result.
  await addEvent(e.uid, 'CHECK_IN', at(D1, '13:00'));
  await enqueue({ db, now }, e.uid, [at(D1, '13:00')]);
  clock += 10 * 60_000;
  const b = await processEmployee({ db, now, owner: 'B' }, e.uid);
  assert.equal(b.status, 'ok');
  const afterB = (await dailyDoc(e.uid, D1))!;
  assert.equal(afterB.openPresence.since.toMillis(), at(D1, '13:00'), 'B saw the new event');
  release();
  const a = await workerA;
  assert.deepEqual([a.status, a.errorCode], ['failed', 'LEASE_LOST'], 'A lost the fence');
  const final = (await dailyDoc(e.uid, D1))!;
  assert.equal(final.openPresence.since.toMillis(), at(D1, '13:00'), "A's stale calculation did not overwrite B's");
  assert.equal(final.calcEpoch, afterB.calcEpoch);
  const w = (await workDoc(e.uid))!;
  assert.equal(w.leaseOwner, null);
  assert.equal(w.lastErrorCode, null, "the stale worker did not touch the newer worker's bookkeeping");
});

test('a second concurrent invocation does not run: the first holds the lease', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const now = () => new Date(at(D1, '10:00'));
  await enqueue({ db, now }, e.uid, [at(D1, '09:00')]);
  let reached!: () => void;
  const aReached = new Promise<void>((r) => { reached = r; });
  let release!: () => void;
  const hold = new Promise<void>((r) => { release = r; });
  const a = processEmployee({ db, now, owner: 'A', hooks: { afterContext: async () => { reached(); await hold; } } }, e.uid);
  await aReached;
  const b = await processEmployee({ db, now, owner: 'B' }, e.uid);
  assert.equal(b.status, 'lease_held');
  release();
  assert.equal((await a).status, 'ok');
  assert.equal((await db.collection('daily_attendance').where('employeeUid', '==', e.uid).get()).size, 1);
});

test('new events arriving during a calculation are not lost (re-claimed in the same invocation)', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const now = () => new Date(at(D1, '20:00'));
  await enqueue({ db, now }, e.uid, [at(D1, '09:00')]);
  let injected = false;
  const r = await processEmployee({
    db, now,
    hooks: {
      afterContext: async () => {
        if (injected) return;
        injected = true;
        await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00')); // committed AFTER this worker read its context
        await enqueue({ db, now }, e.uid, [at(D1, '17:00')]);
      },
    },
  }, e.uid);
  assert.equal(r.status, 'ok');
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 8 * 3600, 'the event that arrived mid-run is in the final summary');
  const w = (await workDoc(e.uid))!;
  assert.deepEqual([Object.keys(w.dirtyTimes), Object.keys(w.dirtyDates)], [[], []]);
});

test('with one claim per invocation the newer marker stays durable and the next invocation finishes the work', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  const now = () => new Date(at(D1, '20:00'));
  await enqueue({ db, now }, e.uid, [at(D1, '09:00')]);
  let injected = false;
  const one = await processEmployee({
    db, now, limits: { maxRunsPerInvocation: 1 },
    hooks: { afterContext: async () => { if (injected) return; injected = true; await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00')); await enqueue({ db, now }, e.uid, [at(D1, '17:00')]); } },
  }, e.uid);
  assert.equal(one.status, 'ok');
  const mid = (await workDoc(e.uid))!;
  assert.equal(Object.keys(mid.dirtyTimes).length, 1, 'the newer marker was NOT cleared by the older worker');
  assert.ok(mid.nextAttemptAt, 'and it is scheduled for another attempt');
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 0, 'the first calculation did not know about the new event');
  await processEmployee({ db, now }, e.uid);
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 8 * 3600);
});

// ----------------------------------------------------------------------------- failure and recovery

test('an INJECTED failure is recorded durably and recovered by reconciliation after the backoff', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '11:00'));
  let clock = at(D2, '12:00');
  const now = () => new Date(clock);
  await enqueue({ db, now }, e.uid, [at(D1, '11:00')]);
  const failed = await processEmployee({ db, now, failpoint: (s) => { if (s === 'after_context') throw new Error('injected'); } }, e.uid);
  assert.deepEqual([failed.status, failed.errorCode], ['failed', 'UNEXPECTED']);
  assert.equal(await dailyDoc(e.uid, D1), undefined, 'nothing was published by the failed attempt');
  const w = (await workDoc(e.uid))!;
  assert.equal(w.lastErrorCode, 'UNEXPECTED');
  assert.equal(w.leaseOwner, null);
  assert.equal(Object.keys(w.dirtyTimes).length + Object.keys(w.dirtyDates).length, 1, 'the pending work is intact (already expanded to a dirty date)');
  assert.ok(w.nextAttemptAt.toMillis() > clock, 'retry is scheduled with backoff');
  clock += 10_000;
  assert.equal((await reconcile({ db, now })).employeesProcessed, 0, 'not due yet: bounded backoff is respected');
  assert.equal(await dailyDoc(e.uid, D1), undefined);
  clock += 120_000;
  const rec = await reconcile({ db, now });
  assert.ok(rec.employeesProcessed >= 1);
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 7200);
  const after = (await workDoc(e.uid))!;
  assert.deepEqual([after.lastErrorCode, after.attempts, after.nextAttemptAt], [null, 0, null]);
});

test('state left by a TERMINATED worker (seeded) is preserved, ignored while leased, and reclaimed by reconciliation', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '11:00'));
  const clock = at(D2, '12:00');
  // What a worker killed right after claiming leaves in Firestore: markers, a lease, and nextAttemptAt = the lease end (the watchdog).
  await db.doc(`aggregation_work/${e.uid}`).set({
    uid: e.uid, generation: 1, epoch: 3, dirtyTimes: { [String(at(D1, '11:00'))]: 1 }, dirtyDates: {}, leaseOwner: 'dead-worker',
    leaseUntil: Timestamp.fromMillis(clock + 120_000), nextAttemptAt: Timestamp.fromMillis(clock + 120_000), attempts: 1, lastErrorCode: null, lastSuccessAt: null,
  });
  assert.equal((await processEmployee({ db, now: () => new Date(clock) }, e.uid)).status, 'lease_held');
  assert.equal((await reconcile({ db, now: () => new Date(clock) })).employeesProcessed, 0, 'its lease is still valid');
  assert.equal(await dailyDoc(e.uid, D1), undefined);
  const later = () => new Date(clock + 180_000);
  const r = await reconcile({ db, now: later });
  assert.ok(r.employeesProcessed >= 1);
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 7200);
  assert.equal((await dailyDoc(e.uid, D1))!.calcEpoch, 4, 'a new epoch fenced the dead worker out');
});

test('overlapping reconciliation runs are prevented by a run lock', async () => {
  const now = () => new Date(at(D2, '12:00'));
  await db.doc('aggregation_runs/reconcile').set({ owner: 'someone-else', leaseUntil: Timestamp.fromMillis(at(D2, '12:00') + 60_000) });
  const r = await reconcile({ db, now });
  assert.deepEqual([r.status, r.reason], ['skipped', 'RUN_IN_PROGRESS']);
  await db.doc('aggregation_runs/reconcile').delete();
  assert.equal((await reconcile({ db, now })).status, 'ok');
  assert.equal((await db.doc('aggregation_runs/reconcile').get()).exists, false, 'the lock is released');
});

test('a day that has ended is re-evaluated once (day closure) and then left alone; no write for elapsed time', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00'));
  await run(e.uid, [at(D1, '17:00')], at(D1, '18:00'));
  const open = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([open.dayClosed, open.summaryStatus], [false, 'PROVISIONAL']);
  const clock = at(D2, '00:30');
  const r = await reconcile({ db, now: () => new Date(clock) });
  assert.ok(r.closureEnqueued >= 1);
  const closed = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([closed.dayClosed, closed.summaryStatus, closed.status], [true, 'COMPLETED_OBSERVED', 'OPEN'], 'never FINALIZED');
  const again = await reconcile({ db, now: () => new Date(clock + 3_600_000) });
  assert.equal(again.closureEnqueued, 0);
  assert.equal((await dailyDoc(e.uid, D1))!.updatedAt.toMillis(), closed.updatedAt.toMillis(), 'no rewrite');
});

test('an open interval is NOT rewritten as time passes', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await run(e.uid, [at(D1, '09:00')], at(D1, '10:00'));
  const first = (await dailyDoc(e.uid, D1))!;
  const r = await run(e.uid, [at(D1, '09:00')], at(D1, '16:00'));
  assert.equal(r.datesWritten, 0);
  assert.equal((await dailyDoc(e.uid, D1))!.updatedAt.toMillis(), first.updatedAt.toMillis());
});

// ----------------------------------------------------------------------------- context limits and bounded loading

test('a context beyond the safe limit is marked INCOMPLETE (zero totals + review), never silently truncated, and recovers with a proper limit', async () => {
  const e = await emp();
  for (let i = 0; i < 4; i++) { await addEvent(e.uid, 'CHECK_IN', at(D1, `0${i * 2 + 1}:00`)); await addEvent(e.uid, 'CHECK_OUT', at(D1, `0${i * 2 + 2}:00`)); }
  const tooSmall = await run(e.uid, [at(D1, '08:00')], at(D2, '12:00'), { limits: { maxEventsPerCalc: 5 } });
  assert.deepEqual([tooSmall.status, tooSmall.errorCode], ['failed', 'CONTEXT_LIMIT']);
  const inc = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([inc.calculationStatus, inc.presenceSeconds, inc.reviewRequired, inc.status], ['INCOMPLETE_CONTEXT', 0, true, 'INCOMPLETE']);
  assert.deepEqual(inc.reviewReasons, ['AGGREGATION_CONTEXT_LIMIT']);
  assert.equal((await workDoc(e.uid))!.lastErrorCode, 'CONTEXT_LIMIT');
  const ok = await run(e.uid, [at(D1, '08:00')], at(D2, '12:00'));
  assert.equal(ok.status, 'ok');
  const fixed = (await dailyDoc(e.uid, D1))!;
  assert.deepEqual([fixed.calculationStatus, fixed.presenceSeconds], ['COMPLETE', 4 * 3600]);
});

test('history is not rescanned: recalculating one late date reads a few events, not the whole history', async () => {
  const e = await emp();
  const days = Array.from({ length: 12 }, (_, i) => `2026-03-${String(i + 1).padStart(2, '0')}`);
  const batch = db.batch();
  let n = 0;
  for (const d of days) for (let i = 0; i < 12; i++) { // 12 days x 24 events = 288 events
    const ref = db.collection('attendance_events').doc(`00000000-0000-4000-8000-${String(++n).padStart(12, '0')}-${e.uid.slice(-4)}`);
    batch.set(ref, { employeeUid: e.uid, officeId: 'main', officeConfigVersion: 1, eventType: i % 2 === 0 ? 'CHECK_IN' : 'CHECK_OUT', detectedAt: Timestamp.fromMillis(at(d, '08:00') + i * 3_600_000), receivedAt: Timestamp.fromMillis(at(d, '08:00') + i * 3_600_000 + 5000), latitude: 18.52, longitude: 73.85, accuracyMeters: 8, source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', validationStatus: 'ACCEPTED', validationFlags: [], locationCheck: 'CONSISTENT', registrationGeneration: 1, contentHash: `h${n}`, ingestionSchema: 1 });
  }
  await batch.commit();
  const r = await run(e.uid, [at('2026-03-12', '10:00')], at('2026-03-13', '12:00'));
  assert.equal(r.status, 'ok');
  assert.ok(r.eventsRead < 120, `read ${r.eventsRead} events for 288 stored (the neighbourhood only)`);
  assert.ok((await dailyDoc(e.uid, '2026-03-12')) !== undefined);
});

// ----------------------------------------------------------------------------- equivalence with a full recalculation

function prng(seed: number) { let s = seed >>> 0; return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 2 ** 32; }; }

test('the bounded context (derived from the pairing algorithm) gives exactly the same summaries as a full-history calculation', async () => {
  const dates = [D1, D2, D3, '2026-03-13'];
  const asOf = at('2026-03-14', '12:00');
  for (let seed = 1; seed <= 6; seed++) {
    const rnd = prng(seed * 101);
    const e = await emp();
    const stored: Array<{ id: string; type: 'CHECK_IN' | 'CHECK_OUT'; ms: number; flagged: boolean; nonBoundary: boolean }> = [];
    for (let i = 0; i < 26; i++) {
      const ms = at(D1, '00:00') + Math.floor(rnd() * 4 * 86_400_000) - (rnd() < 0.1 ? 3_600_000 : 0);
      const flagged = rnd() < 0.12;
      const nonBoundary = rnd() < 0.1;
      const type: 'CHECK_IN' | 'CHECK_OUT' = rnd() < 0.5 ? 'CHECK_IN' : 'CHECK_OUT';
      const id = await addEvent(e.uid, type, ms, {
        validationStatus: flagged ? 'FLAGGED' : 'ACCEPTED', validationFlags: flagged ? ['LOW_ACCURACY'] : [],
        source: nonBoundary ? 'INITIAL_LOCATION_CHECK' : 'GEOFENCE_TRANSITION', classification: nonBoundary ? 'INITIAL_PRESENCE' : 'BOUNDARY_TRANSITION',
      });
      stored.push({ id, type, ms, flagged, nonBoundary });
    }
    const chain = await loadChain(db, e.uid);
    assert.equal(chain.kind, 'ok');
    const eligibility = chain.kind === 'ok' ? { provenance: chain.head.provenance, transitions: chain.transitions.map((t) => ({ effectiveAtMs: t.effectiveAtMs, isActive: t.isActive })) } : null;
    const all = (await db.collection('attendance_events').where('employeeUid', '==', e.uid).get()).docs.map((d) => {
      const x = d.data();
      return { id: d.id, employeeUid: x.employeeUid, officeId: x.officeId, officeConfigVersion: x.officeConfigVersion, type: x.eventType, detectedAtMs: (x.detectedAt as Timestamp).toMillis(), receivedAtMs: (x.receivedAt as Timestamp).toMillis(), source: x.source, classification: x.classification, validationStatus: x.validationStatus, validationFlags: x.validationFlags, locationCheck: x.locationCheck, latitude: x.latitude, longitude: x.longitude, accuracyMeters: x.accuracyMeters };
    });
    const reference = calculateDailyAttendance({ employeeUid: e.uid, officeId: 'main', timezone: 'Asia/Kolkata', dates, calculationAsOfMs: asOf, events: all, eligibility, officeVersions: { 1: { latitude: 18.5204, longitude: 73.8567, radiusMeters: 150 } } });
    for (const s of reference.summaries) {
      await deleteDaily(e.uid);
      await db.doc(`aggregation_work/${e.uid}`).delete();
      const d = aggDeps(asOf);
      await enqueue(d, e.uid, [s.dayStartMs + 3_600_000]);
      await processEmployee(d, e.uid);
      const got = await dailyDoc(e.uid, s.date);
      if (s.status === 'NO_RECORDED_EVENTS') { assert.equal(got, undefined, `seed ${seed} ${s.date}`); continue; }
      const expected = summaryToDoc(s, { epoch: 0, generation: 0 }, { calculationStatus: 'COMPLETE' });
      assert.equal(materialOf(withoutReviewFields(got)), materialOf(expected), `seed ${seed} ${s.date}: bounded context differs from the full calculation`);
    }
  }
});

// ----------------------------------------------------------------------------- outside time lies between attendance of one date

test('a late event for an earlier date recalculates that date; the gap to the next day never counts on either', async () => {
  const e = await emp();
  await addEvent(e.uid, 'CHECK_IN', at(D1, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '12:00'));
  await addEvent(e.uid, 'CHECK_IN', at(D2, '09:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D2, '10:00'));
  await run(e.uid, [at(D1, '09:00'), at(D1, '12:00'), at(D2, '09:00'), at(D2, '10:00')], at(D3, '12:00'));
  assert.deepEqual([(await dailyDoc(e.uid, D1))!.breakSeconds, (await dailyDoc(e.uid, D2))!.breakSeconds], [0, 0]);
  // an offline device now uploads the afternoon visit of D1 (detected earlier than D2's events)
  await addEvent(e.uid, 'CHECK_IN', at(D1, '13:00'));
  await addEvent(e.uid, 'CHECK_OUT', at(D1, '17:00'));
  await run(e.uid, [at(D1, '13:00'), at(D1, '17:00')], at(D3, '12:05'));
  const d1 = (await dailyDoc(e.uid, D1))!;
  const d2 = (await dailyDoc(e.uid, D2))!;
  assert.deepEqual([d1.presenceSeconds, d1.breakSeconds], [7 * 3600, 3600]);
  assert.deepEqual([d2.presenceSeconds, d2.breakSeconds], [3600, 0], 'the 17:00 -> 09:00 overnight gap is on neither date');
});
