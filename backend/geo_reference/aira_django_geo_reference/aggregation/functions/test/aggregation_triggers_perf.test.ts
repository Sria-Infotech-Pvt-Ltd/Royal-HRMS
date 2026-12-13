// OBSERVED behaviour of the REAL triggers in the Functions emulator (invocations, claims, time to a consistent summary). Not capacity.
// `generation` = number of enqueues = trigger invocations that recorded work; `epoch` = number of times a worker actually claimed it.
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { saveOffice } from '../src/office/office_service';
import { cleanupOwned, db, deps, makeUser, officeInput, resetOfficeState } from './support';
import { addEvent, at, dailyDoc, until, workDoc } from './aggregation_support';
import { localDateOf } from '../src/attendance/calc';

const DAY = 86_400_000;
const YDAY = localDateOf(Date.now() - DAY, 'Asia/Kolkata');
const JAN1 = new Date(Date.UTC(2026, 0, 1));
const result: Record<string, unknown> = {};
after(async () => { console.log(`PERF_TRIGGERS ${JSON.stringify(result)}`); await cleanupOwned(); await resetOfficeState(); });

const settled = async (uid: string, presence: number) => {
  await until(async () => {
    const [d, w] = [await dailyDoc(uid, YDAY), await workDoc(uid)];
    return d && d.presenceSeconds === presence && w && !Object.keys(w.dirtyTimes).length && !Object.keys(w.dirtyDates).length && !w.leaseOwner ? w : undefined;
  }, `summary of ${uid.slice(-6)} to settle`, 90_000);
  // The first invocation may have computed everything; the remaining trigger deliveries still arrive afterwards. Let them finish so the
  // generation (enqueues) and epoch (claims) counters reflect ALL invocations.
  await new Promise((r) => setTimeout(r, 4000));
  return (await workDoc(uid))!;
};

test('observed: an 8-event day, a 50-event batch, and 10 employees at once (real Firestore triggers)', async () => {
  await resetOfficeState();
  await saveOffice(deps({ now: () => new Date(Date.now() - 20 * DAY) }), 'adminA', officeInput());

  // 1) normal day, events committed ~1 s apart like a real device would
  const a = await makeUser('employee', { createdAt: JAN1 });
  const t0 = Date.now();
  const plan: Array<['CHECK_IN' | 'CHECK_OUT', string]> = [['CHECK_IN', '09:00'], ['CHECK_OUT', '11:00'], ['CHECK_IN', '11:20'], ['CHECK_OUT', '13:00'], ['CHECK_IN', '14:00'], ['CHECK_OUT', '16:00'], ['CHECK_IN', '16:10'], ['CHECK_OUT', '18:00']];
  for (const [type, t] of plan) { await addEvent(a.uid, type, at(YDAY, t)); await new Promise((r) => setTimeout(r, 1000)); }
  const wa = await settled(a.uid, 27_000);
  result.normalDay = { events: 8, enqueues: wa.generation, claims: wa.epoch, msToConsistent: Date.now() - t0 - 8000 };

  // 2) batch of 50 committed at once (a device delivering a delayed backlog)
  const b = await makeUser('employee', { createdAt: JAN1 });
  const batch = db.batch();
  for (let i = 0; i < 25; i++) for (const [k, off] of [['CHECK_IN', 0], ['CHECK_OUT', 600_000]] as const) {
    const ms = at(YDAY, '06:00') + i * 20 * 60_000 + off;
    batch.set(db.collection('attendance_events').doc(`00000000-0000-4000-8000-${String(i * 2 + (k === 'CHECK_IN' ? 0 : 1)).padStart(6, '0')}${b.uid.slice(-6)}`), {
      employeeUid: b.uid, officeId: 'main', officeConfigVersion: 1, eventType: k, detectedAt: Timestamp.fromMillis(ms), receivedAt: Timestamp.fromMillis(ms + 1000),
      latitude: 18.52, longitude: 73.85, accuracyMeters: 8, source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', validationStatus: 'ACCEPTED', validationFlags: [], locationCheck: 'CONSISTENT', registrationGeneration: 1, contentHash: 'h', ingestionSchema: 1,
    });
  }
  const t1 = Date.now();
  await batch.commit();
  const wb = await settled(b.uid, 25 * 600);
  result.batch50 = { events: 50, enqueues: wb.generation, claims: wb.epoch, msToConsistent: Date.now() - t1 };

  // 3) ten employees at the same moment
  const people = await Promise.all(Array.from({ length: 10 }, () => makeUser('employee', { createdAt: JAN1 })));
  const t2 = Date.now();
  await Promise.all(people.map(async (p) => { for (const [type, t] of plan) await addEvent(p.uid, type, at(YDAY, t)); }));
  const ws = await Promise.all(people.map((p) => settled(p.uid, 27_000)));
  result.tenEmployees = { employees: 10, events: 80, enqueues: ws.reduce((s, w) => s + w.generation, 0), claims: ws.reduce((s, w) => s + w.epoch, 0), msToAllConsistent: Date.now() - t2 };
  assert.equal(ws.length, 10);
});
