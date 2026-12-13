// Bounded-context + incremental-arrival equivalence: whatever order events arrive in, the stored summaries must equal a FULL-history
// calculation by the engine. Scenarios per seed: repeated check-ins/outs, equal-time ambiguous pairs, flagged events, initial presence,
// ineligible windows (deactivation and reactivation), office geometry changes (same and moved), long open intervals, overnight
// attendance, and delayed events arriving in shuffled order. (Conflicting UUID content cannot be stored — a Firestore document id is
// unique — so it is covered at the engine level.) Direct invocation, real Firestore emulator, no Functions emulator.
import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { calculateDailyAttendance, localDateOf, nextDate } from '../src/attendance/calc';
import { materialOf, summaryToDoc } from '../src/attendance/aggregation/logic';
import { enqueue, processEmployee } from '../src/attendance/aggregation/service';
import { loadChain, appendTransition, headRef } from '../src/employees/eligibility';
import { saveOffice } from '../src/office/office_service';
import { cleanupOwned, db, deps, makeUser, officeInput, resetOfficeState } from './support';
import { addEvent, aggDeps, at, dailyDoc, withoutReviewFields } from './aggregation_support';

const TZ = 'Asia/Kolkata';
const START = '2026-03-10';
const WINDOW_DAYS = 5;
const ASOF = at('2026-03-16', '12:00');

after(async () => { await cleanupOwned(); await resetOfficeState(); });
beforeEach(async () => {
  for (const c of ['daily_attendance', 'aggregation_work', 'aggregation_runs']) await db.recursiveDelete(db.collection(c));
  await resetOfficeState();
  const clock = (d: number) => deps({ now: () => new Date(Date.UTC(2026, 0, d)) });
  await saveOffice(clock(2), 'adminA', officeInput()); // v1
  await saveOffice(clock(3), 'adminA', officeInput({ name: 'Renamed', expectedVersion: 1 })); // v2: same geometry
  await saveOffice(clock(4), 'adminA', officeInput({ name: 'Renamed', latitude: 18.6, expectedVersion: 2 })); // v3: moved
});

function prng(seed: number) { let s = seed >>> 0; return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 2 ** 32; }; }

async function reference(uid: string, dates: string[]) {
  const chain = await loadChain(db, uid);
  const eligibility = chain.kind === 'ok' ? { provenance: chain.head.provenance, transitions: chain.transitions.map((t) => ({ effectiveAtMs: t.effectiveAtMs, isActive: t.isActive })) } : null;
  const events = (await db.collection('attendance_events').where('employeeUid', '==', uid).get()).docs.map((d) => {
    const x = d.data();
    return { id: d.id, employeeUid: x.employeeUid, officeId: x.officeId, officeConfigVersion: x.officeConfigVersion, type: x.eventType, detectedAtMs: (x.detectedAt as Timestamp).toMillis(), receivedAtMs: (x.receivedAt as Timestamp).toMillis(), source: x.source, classification: x.classification, validationStatus: x.validationStatus, validationFlags: x.validationFlags, locationCheck: x.locationCheck, latitude: x.latitude, longitude: x.longitude, accuracyMeters: x.accuracyMeters };
  });
  const geo = { latitude: 18.5204, longitude: 73.8567, radiusMeters: 150 };
  return calculateDailyAttendance({ employeeUid: uid, officeId: 'main', timezone: TZ, dates, calculationAsOfMs: ASOF, events, eligibility, officeVersions: { 1: geo, 2: geo, 3: { ...geo, latitude: 18.6 } } });
}

test('incremental, shuffled arrival over every scenario equals a full-history calculation (8 seeds)', async () => {
  for (let seed = 1; seed <= 8; seed++) {
    const rnd = prng(seed * 7919);
    const e = await makeUser('employee', { createdAt: new Date(Date.UTC(2026, 0, 1)) });

    // Eligibility: one or two deactivation windows inside the range (deactivation and reactivation).
    let active = true;
    const windows = rnd() < 0.7 ? 1 + Math.floor(rnd() * 2) : 0;
    const cuts = Array.from({ length: windows * 2 }, () => at(START, '00:00') + Math.floor(rnd() * WINDOW_DAYS * 86_400_000)).sort((a, b) => a - b);
    for (const t of cuts) {
      active = !active;
      await db.runTransaction(async (tx) => {
        const head = await tx.get(headRef(db, e.uid));
        appendTransition(tx, db, e.uid, head, { isActive: active, previousIsActive: !active, effectiveAt: new Date(t), cause: 'STATUS_CHANGE', changedBy: 'adminA', operationId: `s${seed}` }, 'PROVISIONED');
      });
    }

    // Events on a 15-minute grid (so equal-time ties, including opposite types, occur naturally).
    type Ev = { type: 'CHECK_IN' | 'CHECK_OUT'; ms: number; over: Parameters<typeof addEvent>[3] };
    const planned: Ev[] = [];
    if (rnd() < 0.6) planned.push({ type: 'CHECK_IN', ms: at('2026-03-01', '09:00'), over: {} }); // a long-open interval from days earlier
    const n = 18 + Math.floor(rnd() * 14);
    for (let i = 0; i < n; i++) {
      const grid = Math.floor(rnd() * WINDOW_DAYS * 96) * 15 * 60_000;
      const flagged = rnd() < 0.12;
      const nonBoundary = rnd() < 0.1;
      planned.push({
        type: rnd() < 0.5 ? 'CHECK_IN' : 'CHECK_OUT', ms: at(START, '00:00') + grid,
        over: {
          officeConfigVersion: 1 + Math.floor(rnd() * 3),
          validationStatus: flagged ? 'FLAGGED' : 'ACCEPTED', validationFlags: flagged ? ['STALE_OFFICE_VERSION'] : [],
          source: nonBoundary ? 'INITIAL_LOCATION_CHECK' : 'GEOFENCE_TRANSITION', classification: nonBoundary ? 'INITIAL_PRESENCE' : 'BOUNDARY_TRANSITION',
        },
      });
    }
    // Delayed events: arrive in a SHUFFLED order (reverse of detection order is common), in small batches, each batch processed like a trigger would.
    const order = [...planned].sort(() => rnd() - 0.5);
    const d = aggDeps(ASOF);
    for (let i = 0; i < order.length; i += 4) {
      const batch = order.slice(i, i + 4);
      for (const ev of batch) await addEvent(e.uid, ev.type, ev.ms, ev.over);
      await enqueue(d, e.uid, batch.map((b) => b.ms));
      for (let k = 0; k < 20; k++) { const r = await processEmployee(d, e.uid); if (r.status !== 'continues') break; }
    }

    const first = localDateOf(Math.min(...planned.map((p) => p.ms)), TZ);
    const dates: string[] = [];
    for (let day = first; day <= localDateOf(ASOF, TZ); day = nextDate(day)) dates.push(day);
    const ref = await reference(e.uid, dates);
    let compared = 0;
    for (const s of ref.summaries) {
      const got = await dailyDoc(e.uid, s.date);
      if (s.status === 'NO_RECORDED_EVENTS') {
        assert.ok(got === undefined || got.summaryStatus === 'NO_RECORDED_EVENTS', `seed ${seed} ${s.date}: expected no summary, found ${JSON.stringify(got?.summaryStatus)}`);
        continue;
      }
      assert.ok(got, `seed ${seed} ${s.date}: a summary is missing`);
      assert.equal(materialOf(withoutReviewFields(got)), materialOf(summaryToDoc(s, { epoch: 0, generation: 0 }, { calculationStatus: 'COMPLETE' })), `seed ${seed} ${s.date}: differs from the full-history calculation`);
      compared++;
    }
    assert.ok(compared > 0, `seed ${seed}: nothing was compared`);
    // Sanity on the scenarios: a deactivation window really excluded something in at least some seeds is checked by the totals comparison itself.
  }
});

test('the engine-excluded events can never become a resynchronization point (ineligible check-in, malformed check-in)', async () => {
  const e = await makeUser('employee', { createdAt: new Date(Date.UTC(2026, 0, 1)) });
  // Deactivated 12:00–18:00 on day 1. A CHECK_IN at 14:00 is KNOWN-INELIGIBLE (the engine drops it), so it must not reset the state.
  for (const [active, t] of [[false, at(START, '12:00')], [true, at(START, '18:00')]] as const) {
    await db.runTransaction(async (tx) => {
      const head = await tx.get(headRef(db, e.uid));
      appendTransition(tx, db, e.uid, head, { isActive: active, previousIsActive: !active, effectiveAt: new Date(t), cause: 'STATUS_CHANGE', changedBy: 'adminA', operationId: 'x' }, 'PROVISIONED');
    });
  }
  await addEvent(e.uid, 'CHECK_IN', at(START, '09:00'));
  await addEvent(e.uid, 'CHECK_IN', at(START, '14:00')); // ineligible
  await addEvent(e.uid, 'CHECK_OUT', at(START, '20:00'));
  // A malformed CHECK_IN (no usable office version) is also dropped by the engine.
  await db.collection('attendance_events').doc('00000000-0000-4000-8000-00000000f001').set({ employeeUid: e.uid, officeId: 'main', officeConfigVersion: 0, eventType: 'CHECK_IN', detectedAt: Timestamp.fromMillis(at('2026-03-11', '08:00')), receivedAt: Timestamp.fromMillis(at('2026-03-11', '08:00') + 5000), source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', validationStatus: 'ACCEPTED', validationFlags: [], locationCheck: 'CONSISTENT', latitude: 18.5204, longitude: 73.8567, accuracyMeters: 8 });
  await addEvent(e.uid, 'CHECK_OUT', at('2026-03-11', '10:00'));
  const d = aggDeps(ASOF);
  // Calculate ONLY the later date from its bounded context.
  await enqueue(d, e.uid, [at('2026-03-11', '10:00')]);
  await processEmployee(d, e.uid);
  const ref = await reference(e.uid, ['2026-03-10', '2026-03-11']);
  for (const s of ref.summaries) {
    const got = await dailyDoc(e.uid, s.date);
    if (s.status === 'NO_RECORDED_EVENTS') continue;
    assert.ok(got, s.date);
    assert.equal(materialOf(withoutReviewFields(got)), materialOf(summaryToDoc(s, { epoch: 0, generation: 0 }, { calculationStatus: 'COMPLETE' })), s.date);
  }
});
