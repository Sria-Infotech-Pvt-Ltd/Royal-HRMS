// MEASUREMENTS (not capacity claims). Exact counts of the Firestore documents OUR aggregation code reads and writes (the `metrics` seam),
// including transaction retries under contention. They are not Firestore billing numbers (the emulator exposes none) and exclude the
// triggering event and platform work. Timings are wall-clock on a developer machine against the EMULATOR and say nothing about production.
import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { enqueue, processEmployee } from '../src/attendance/aggregation/service';
import { handleCommitted } from '../src/attendance/aggregation/triggers';
import { saveOffice } from '../src/office/office_service';
import { cleanupOwned, db, deps, makeUser, officeInput, resetOfficeState } from './support';
import { D1, addEvent, aggDeps, at, dailyDoc } from './aggregation_support';

const JAN1 = new Date(Date.UTC(2026, 0, 1));
const NOW = at('2026-03-11', '12:00');
const emp = () => makeUser('employee', { createdAt: JAN1 });
const out: Record<string, unknown> = {};

after(async () => {
  console.log(`PERF ${JSON.stringify(out)}`);
  await cleanupOwned(); await resetOfficeState();
});
beforeEach(async () => {
  for (const c of ['daily_attendance', 'aggregation_work', 'aggregation_runs']) await db.recursiveDelete(db.collection(c));
  await resetOfficeState();
  await saveOffice(deps({ now: () => new Date(Date.UTC(2026, 0, 2)) }), 'adminA', officeInput());
});

const eightEvents: Array<['CHECK_IN' | 'CHECK_OUT', string]> = [
  ['CHECK_IN', '09:00'], ['CHECK_OUT', '11:00'], ['CHECK_IN', '11:20'], ['CHECK_OUT', '13:00'],
  ['CHECK_IN', '14:00'], ['CHECK_OUT', '16:00'], ['CHECK_IN', '16:10'], ['CHECK_OUT', '18:00'],
];

test('a normal employee day: 8 events delivered one by one (what the trigger does per event)', async () => {
  const e = await emp();
  const metrics = { reads: 0, writes: 0 };
  const started = Date.now();
  let runs = 0;
  for (const [type, t] of eightEvents) {
    await addEvent(e.uid, type, at(D1, t));
    await handleCommitted(aggDeps(NOW, { metrics }), e.uid, [at(D1, t)], 'attendance_event');
    runs++;
  }
  const ms = Date.now() - started;
  assert.equal((await dailyDoc(e.uid, D1))!.presenceSeconds, 27_000);
  out.normalDay = { events: 8, invocations: runs, reads: metrics.reads, writes: metrics.writes, readsPerEvent: Math.round(metrics.reads / 8), writesPerEvent: +(metrics.writes / 8).toFixed(1), totalMs: ms, msPerEvent: Math.round(ms / 8) };
});

test('a batch of 50 delayed events for ONE employee: one trigger per event, all racing', async () => {
  const e = await emp();
  const times: number[] = [];
  for (let i = 0; i < 25; i++) { times.push(at(D1, '08:00') + i * 20 * 60_000); }
  const plan: Array<['CHECK_IN' | 'CHECK_OUT', number]> = [];
  times.forEach((t, i) => { plan.push(['CHECK_IN', t]); plan.push(['CHECK_OUT', t + 10 * 60_000]); void i; });
  for (const [type, ms] of plan) await addEvent(e.uid, type, ms, { receivedAtMs: NOW - 1000 });

  const raceMetrics = { reads: 0, writes: 0 };
  const started = Date.now();
  const results = await Promise.allSettled(plan.map(([, ms]) => handleCommitted(aggDeps(NOW, { metrics: raceMetrics }), e.uid, [ms], 'attendance_event')));
  const raceMs = Date.now() - started;
  const failed = results.filter((r) => r.status === 'rejected').length;
  // Let any marker left by contention drain exactly as reconciliation would.
  const drainMetrics = { reads: 0, writes: 0 };
  let drainRuns = 0;
  for (let i = 0; i < 10; i++) { const r = await processEmployee(aggDeps(NOW, { metrics: drainMetrics }), e.uid); drainRuns++; if (r.status === 'idle') break; }
  const doc = (await dailyDoc(e.uid, D1))!;
  assert.equal(doc.presenceSeconds, 25 * 600, 'the final summary is correct whatever the interleaving');
  const w = (await db.doc(`aggregation_work/${e.uid}`).get()).data()!;

  // For comparison: the SAME 50 events recorded with ONE enqueue and ONE processing pass (what coalescing would achieve).
  const e2 = await emp();
  for (const [type, ms] of plan) await addEvent(e2.uid, type, ms, { receivedAtMs: NOW - 1000 });
  const oneMetrics = { reads: 0, writes: 0 };
  const t2 = Date.now();
  const d2 = aggDeps(NOW, { metrics: oneMetrics });
  await enqueue(d2, e2.uid, plan.map(([, ms]) => ms));
  await processEmployee(d2, e2.uid);
  const oneMs = Date.now() - t2;
  assert.equal((await dailyDoc(e2.uid, D1))!.presenceSeconds, 25 * 600);

  out.batch50 = {
    perEventTriggers: { invocations: 50, handlerFailures: failed, generation: w.generation, claims: w.epoch, reads: raceMetrics.reads + drainMetrics.reads, writes: raceMetrics.writes + drainMetrics.writes, totalMs: raceMs, drainRuns },
    coalescedSinglePass: { invocations: 1, reads: oneMetrics.reads, writes: oneMetrics.writes, totalMs: oneMs },
  };
});

test('20 employees delivering 8 events each, concurrently', async () => {
  const people = await Promise.all(Array.from({ length: 20 }, () => emp()));
  const metrics = { reads: 0, writes: 0 };
  const started = Date.now();
  await Promise.all(people.map(async (p) => {
    for (const [type, t] of eightEvents) {
      await addEvent(p.uid, type, at(D1, t));
      await handleCommitted(aggDeps(NOW, { metrics }), p.uid, [at(D1, t)], 'attendance_event');
    }
  }));
  const ms = Date.now() - started;
  for (const p of people) assert.equal((await dailyDoc(p.uid, D1))!.presenceSeconds, 27_000, 'employees never mix');
  out.twentyEmployees = { employees: 20, events: 160, invocations: 160, reads: metrics.reads, writes: metrics.writes, totalMs: ms, msPerEvent: Math.round(ms / 160) };
});
