// End-to-end proof of the recalculation tool on the ISOLATED emulator (Firestore only; no Functions emulator, so no trigger races).
import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { CALCULATION_VERSION } from '../src/attendance/calc';
import { assertSafeRun, parseArgs, recalculateDailyAttendance } from '../src/scripts/recalculate_daily_attendance';
import { cleanupOwned, db, makeUser, resetOfficeState, deps, officeInput } from './support';
import { saveOffice } from '../src/office/office_service';
import { addEvent, at, dailyDoc } from './aggregation_support';

const E1 = '2026-12-08';
const E2 = '2026-12-09';
const JAN1 = new Date(Date.UTC(2026, 0, 1));
after(async () => { await cleanupOwned(); await resetOfficeState(); });
beforeEach(async () => {
  for (const c of ['daily_attendance', 'aggregation_work', 'aggregation_runs']) await db.recursiveDelete(db.collection(c));
  await resetOfficeState();
  await saveOffice(deps({ now: () => new Date(Date.UTC(2026, 0, 2)) }), 'adminA', officeInput());
});

const eventsSnapshot = async (uid: string) =>
  JSON.stringify((await db.collection('attendance_events').where('employeeUid', '==', uid).orderBy('detectedAt').get()).docs.map((d) => [d.id, d.data()]));

test('safety rules: no default project, no demo/emulator confusion, apply needs an owner allow-list', () => {
  const emu = { FIRESTORE_EMULATOR_HOST: '127.0.0.1:18080' };
  assert.throws(() => assertSafeRun({ apply: false, allowProjects: [] }, emu), /--project is required/);
  assert.throws(() => assertSafeRun({ project: 'demo-x', apply: false, allowProjects: [] }, {}), /FIRESTORE_EMULATOR_HOST is not set/);
  assert.throws(() => assertSafeRun({ project: 'real-project', apply: false, allowProjects: [] }, emu), /confusion/);
  assert.throws(() => assertSafeRun({ project: 'real-project', apply: true, allowProjects: [] }, {}), /allow-projects/);
  assert.throws(() => assertSafeRun({ project: 'real-project', apply: true, allowProjects: ['other'] }, {}), /allow-projects/);
  assert.throws(() => assertSafeRun({ project: 'real-project', apply: false, allowProjects: [] }, { GCLOUD_PROJECT: 'other' }), /differs/);
  assert.deepEqual(assertSafeRun({ project: 'demo-x', apply: true, allowProjects: [] }, emu), { project: 'demo-x', emulator: true });
  assert.equal(assertSafeRun({ project: 'real-project', apply: true, allowProjects: ['real-project'] }, {}).emulator, false);
  assert.equal(parseArgs(['--project', 'p']).apply, false, 'dry-run is the default');
});

test('8/9 Dec fixture: dry-run reports the diff and writes nothing; apply corrects only summaries; a second apply changes nothing', async () => {
  const e = await makeUser('employee', { createdAt: JAN1 });
  const ids = [
    await addEvent(e.uid, 'CHECK_IN', at(E1, '07:52') + 11_600),
    await addEvent(e.uid, 'CHECK_OUT', at(E1, '12:50') + 43_000),
    await addEvent(e.uid, 'CHECK_IN', at(E1, '13:39') + 42_000),
    await addEvent(e.uid, 'CHECK_OUT', at(E1, '17:36') + 12_000),
    await addEvent(e.uid, 'CHECK_IN', at(E2, '07:57') + 17_000),
  ];
  assert.equal(ids.length, 5);
  // OLD-style wrong summaries exactly as production stored them (version 1).
  const old = (date: string, presence: number, brk: number) => ({
    employeeUid: e.uid, officeId: 'main', date, presenceSeconds: presence, breakSeconds: brk, checkInCount: 1, checkOutCount: 0,
    currentStatus: 'INSIDE', status: 'OPEN', timezone: 'Asia/Kolkata', calculationVersion: 1, calcEpoch: 3, sourceGeneration: 7,
    calculationAsOf: Timestamp.fromMillis(at(E2, '08:22')), reviewReasons: [], summaryStatus: 'PROVISIONAL', unconfirmedOutsideSeconds: 0,
  });
  await db.doc(`daily_attendance/${e.uid}_${E1}`).set(old(E1, 32_101, 54_296));
  await db.doc(`daily_attendance/${e.uid}_${E2}`).set(old(E2, 0, 28_637));
  const eventsBefore = await eventsSnapshot(e.uid);
  const lines: string[] = [];
  const base = { pageSize: 10, maxDocs: 100, uid: e.uid, now: () => at(E2, '08:22') + 30_000, log: (l: string) => lines.push(l) };

  const dry = await recalculateDailyAttendance(db, { ...base, apply: false });
  assert.deepEqual([dry.mode, dry.stale, dry.changed, dry.written], ['DRY_RUN', 2, 2, 0]);
  assert.ok(lines.some((l) => l.includes(`${E1} v1->v${CALCULATION_VERSION} presence 32101->32101 break 54296->2939`)), lines.join('\n'));
  assert.ok(lines.some((l) => l.includes(`${E2} v1->v${CALCULATION_VERSION} presence 0->0 break 28637->0`)), lines.join('\n'));
  assert.equal((await dailyDoc(e.uid, E1))!.breakSeconds, 54_296, 'dry-run writes nothing');
  assert.equal((await dailyDoc(e.uid, E2))!.breakSeconds, 28_637);

  const applied = await recalculateDailyAttendance(db, { ...base, apply: true });
  assert.deepEqual([applied.mode, applied.written, applied.skippedConcurrent], ['APPLY', 2, 0]);
  const a = (await dailyDoc(e.uid, E1))!;
  const b = (await dailyDoc(e.uid, E2))!;
  assert.deepEqual([a.presenceSeconds, a.breakSeconds, a.calculationVersion, a.calcEpoch, a.sourceGeneration], [32_101, 2_939, CALCULATION_VERSION, 3, 7]);
  assert.deepEqual([b.presenceSeconds, b.breakSeconds, b.calculationVersion], [0, 0, CALCULATION_VERSION]);
  assert.equal(b.openPresence.elapsedSecondsAsOf, 25 * 60 + 13);
  assert.equal(b.openOutside, null);
  assert.equal(await eventsSnapshot(e.uid), eventsBefore, 'immutable events untouched');

  const again = await recalculateDailyAttendance(db, { ...base, apply: true });
  assert.deepEqual([again.stale, again.changed, again.written], [0, 0, 0], 'idempotent');
  assert.equal(await eventsSnapshot(e.uid), eventsBefore);

  // resumable/bounded: a page size of 1 over the same data stays correct
  const small = await recalculateDailyAttendance(db, { ...base, pageSize: 1, maxDocs: 1, apply: false });
  assert.equal(small.scanned, 1);
  assert.ok(small.nextCursor);
});
