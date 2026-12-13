// REAL callables over HTTP on the Functions emulator (Task 14): administrator authorization, the full preview/apply/acknowledge/reverse
// round trip with the real triggers, and the Firestore rules for the new collections (enforced by the Firestore emulator).
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { localDateOf } from '../src/attendance/calc';
import { PROJECT_ID, callFn, cleanupOwned, db, idToken, makeUser, requestId } from './support';
import { addEvent, at, dailyDoc, until } from './aggregation_support';

const TZ = 'Asia/Kolkata';
const DAY = 86_400_000;
const YDAY = localDateOf(Date.now() - DAY, TZ);
const JAN1 = new Date(Date.UTC(2026, 0, 1));
const uids: string[] = [];

after(async () => {
  for (const uid of uids) {
    for (const c of ['attendance_corrections', 'attendance_reviews']) for (const s of (await db.collection(c).where('employeeUid', '==', uid).get()).docs) await s.ref.delete();
  }
  await cleanupOwned();
});

const emp = async () => { const u = await makeUser('employee', { createdAt: JAN1 }); uids.push(u.uid); return u; };
const addP = (uid: string, over: Record<string, unknown> = {}) => ({ employeeUid: uid, date: YDAY, action: 'ADD_EVENT', eventType: 'CHECK_OUT', effectiveAtMs: at(YDAY, '17:00'), reason: 'Employee forgot to scan out', ...over });
const eventsOf = async (uid: string) => JSON.stringify((await db.collection('attendance_events').where('employeeUid', '==', uid).get()).docs.map((s) => [s.id, s.data()]));
const FS = `http://127.0.0.1:${(process.env.FIRESTORE_EMULATOR_HOST ?? '127.0.0.1:18080').split(':').pop()}/v1/projects/${PROJECT_ID}/databases/(default)/documents`;
const rest = async (method: string, path: string, token: string, body?: unknown) =>
  (await fetch(`${FS}/${path}`, { method, headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined })).status;

test('every correction callable rejects unauthenticated callers, employees, inactive admins, missing profiles and invalid roles', async () => {
  const e = await emp();
  const bodies: Array<[string, unknown]> = [
    ['previewAttendanceCorrection', addP(e.uid)],
    ['applyAttendanceCorrection', { payload: addP(e.uid), basisRevision: 'a'.repeat(32), requestId: requestId() }],
    ['acknowledgeAttendanceReview', { employeeUid: e.uid, date: YDAY, reason: 'seen it', basisRevision: 'a'.repeat(32), requestId: requestId() }],
    ['reverseAttendanceCorrection', { correctionId: 'x', reason: 'undo', basisRevision: 'a'.repeat(32), requestId: requestId() }],
  ];
  for (const [fn, body] of bodies) assert.equal((await callFn(fn, body)).code, 'UNAUTHENTICATED', fn);
  const callers = [await makeUser('employee'), await makeUser('admin', { isActive: false }), await makeUser('admin', { withProfile: false }), await makeUser('superuser')];
  for (const u of callers) {
    const token = await idToken(u.email);
    for (const [fn, body] of bodies) {
      const r = await callFn(fn, body, token);
      assert.equal(r.code, 'PERMISSION_DENIED', `${fn} ${u.uid}`);
      assert.equal(r.reason, 'NOT_ADMIN');
    }
  }
  assert.equal((await db.collection('attendance_corrections').where('employeeUid', '==', e.uid).get()).size, 0);
});

test('admin round trip through the real callables and triggers: preview, apply, idempotent retry, acknowledge, reverse; events never change', async () => {
  const e = await emp();
  const admin = await makeUser('admin');
  const token = await idToken(admin.email);
  await addEvent(e.uid, 'CHECK_IN', at(YDAY, '09:00'), { validationStatus: 'FLAGGED', validationFlags: ['CLOCK_SKEW'] });
  await until(async () => (await dailyDoc(e.uid, YDAY))?.reviewRequired, 'the first summary', 40_000);
  const before = await eventsOf(e.uid);

  const pv = await callFn('previewAttendanceCorrection', addP(e.uid), token);
  assert.equal(pv.status, 200, pv.raw);
  assert.match(pv.data.basisRevision, /^[0-9a-f]{32}$/);
  assert.ok(pv.data.affectedDates.includes(YDAY));
  assert.equal(pv.data.proposed.byDate[YDAY].adminCorrectedPresenceSeconds, 8 * 3600);
  assert.equal((await db.collection('attendance_corrections').where('employeeUid', '==', e.uid).get()).size, 0, 'preview writes nothing');
  assert.equal((await callFn('previewAttendanceCorrection', addP(e.uid, { reason: 'x' }), token)).reason, 'REASON_REQUIRED');
  assert.equal((await callFn('previewAttendanceCorrection', addP(e.uid, { isAdmin: true }), token)).code, 'INVALID_ARGUMENT');

  const req = requestId();
  const applied = await callFn('applyAttendanceCorrection', { payload: addP(e.uid), basisRevision: pv.data.basisRevision, requestId: req }, token);
  assert.equal(applied.status, 200, applied.raw);
  assert.equal(applied.data.alreadyApplied, false);
  const retry = await callFn('applyAttendanceCorrection', { payload: addP(e.uid), basisRevision: pv.data.basisRevision, requestId: req }, token);
  assert.deepEqual([retry.data.alreadyApplied, retry.data.correctionId], [true, applied.data.correctionId]);
  assert.equal((await callFn('applyAttendanceCorrection', { payload: addP(e.uid, { effectiveAtMs: at(YDAY, '18:00') }), basisRevision: pv.data.basisRevision, requestId: req }, token)).reason, 'REQUEST_ID_REUSED');
  const stale = await callFn('applyAttendanceCorrection', { payload: addP(e.uid, { effectiveAtMs: at(YDAY, '18:00') }), basisRevision: pv.data.basisRevision, requestId: requestId() }, token);
  assert.equal(stale.reason, 'STALE_PREVIEW');

  const doc = await until(async () => { const d = await dailyDoc(e.uid, YDAY); return d?.correctionModel === 1 ? d : undefined; }, 'the corrected summary', 40_000);
  assert.equal(doc.adminCorrectedPresenceSeconds > 0, true);
  assert.equal(doc.reviewRequired, true, 'the flagged check-in still needs review');

  const ackPv = await callFn('previewAttendanceCorrection', { employeeUid: e.uid, date: YDAY, action: 'ACKNOWLEDGE', reason: 'Accepted after talking to the employee' }, token);
  assert.equal(ackPv.status, 200, ackPv.raw);
  const ack = await callFn('acknowledgeAttendanceReview', { employeeUid: e.uid, date: YDAY, reason: 'Accepted after talking to the employee', basisRevision: ackPv.data.basisRevision, requestId: requestId() }, token);
  assert.equal(ack.status, 200, ack.raw);
  await until(async () => (await dailyDoc(e.uid, YDAY))?.reviewState === 'ACKNOWLEDGED', 'ACKNOWLEDGED', 40_000);

  const revPv = await callFn('previewAttendanceCorrection', { employeeUid: e.uid, date: YDAY, action: 'REVERSE', targetCorrectionId: applied.data.correctionId, reason: 'Undo the addition' }, token);
  const rev = await callFn('reverseAttendanceCorrection', { correctionId: applied.data.correctionId, reason: 'Undo the addition', basisRevision: revPv.data.basisRevision, requestId: requestId() }, token);
  assert.equal(rev.status, 200, rev.raw);
  await until(async () => { const d = await dailyDoc(e.uid, YDAY); return d && d.correctionModel === undefined ? d : undefined; }, 'the reversal to be recalculated', 40_000);
  const dup = await callFn('reverseAttendanceCorrection', { correctionId: applied.data.correctionId, reason: 'Again', basisRevision: revPv.data.basisRevision, requestId: requestId() }, token);
  assert.equal(dup.reason, 'ALREADY_REVERSED');
  assert.equal(await eventsOf(e.uid), before, 'the stored attendance events are unchanged by every action');
});

test('rules: administrators read corrections and reviews; employees read neither; no client may write; markers are server-only', async () => {
  const e = await emp();
  const admin = await makeUser('admin');
  const aTok = await idToken(admin.email);
  const eTok = await idToken(e.email);
  await addEvent(e.uid, 'CHECK_IN', at(YDAY, '09:00'));
  await until(async () => dailyDoc(e.uid, YDAY), 'the first summary', 40_000);
  const pv = await callFn('previewAttendanceCorrection', addP(e.uid), aTok);
  const applied = await callFn('applyAttendanceCorrection', { payload: addP(e.uid), basisRevision: pv.data.basisRevision, requestId: requestId() }, aTok);
  const id = applied.data.correctionId;
  assert.equal(await rest('GET', `attendance_corrections/${id}`, aTok), 200);
  assert.equal(await rest('GET', `attendance_corrections/${id}`, eTok), 403);
  assert.equal(await rest('GET', `attendance_reviews/${e.uid}_${YDAY}`, eTok), 403);
  assert.equal(await rest('GET', `attendance_correction_requests/${id}`, aTok), 403);
  assert.equal(await rest('GET', `attendance_correction_reversals/${id}`, aTok), 403);
  for (const col of ['attendance_corrections', 'attendance_reviews', 'attendance_correction_requests', 'attendance_correction_reversals']) {
    assert.equal(await rest('PATCH', `${col}/${id}?updateMask.fieldPaths=reason`, aTok, { fields: { reason: { stringValue: 'tamper' } } }), 403, `admin write to ${col}`);
    assert.equal(await rest('PATCH', `${col}/new-${id}`, eTok, { fields: { reason: { stringValue: 'x' } } }), 403, `employee write to ${col}`);
  }
  assert.equal(await rest('DELETE', `attendance_corrections/${id}`, aTok), 403);
  // the employee still reads their own summary, which carries the employee-safe entries only
  assert.equal(await rest('GET', `daily_attendance/${e.uid}_${YDAY}`, eTok), 200);
});

test('error-code contract over the real HTTP endpoint: status, code and details.reason (the emulator HTTP layer delivers UPPER_SNAKE codes; the SDK maps them to kebab-case)', async () => {
  const e = await emp();
  const admin = await makeUser('admin');
  const token = await idToken(admin.email);
  await addEvent(e.uid, 'CHECK_IN', at(YDAY, '09:00'));
  const out = await addEvent(e.uid, 'CHECK_OUT', at(YDAY, '16:00'));
  const seen: Record<string, string> = {};
  const note = (k: string, r: { status: number; code?: string; reason?: string }) => { seen[k] = `${r.status} ${r.code}/${r.reason}`; return r; };
  const nonAdmin = await idToken((await makeUser('employee')).email);
  const na = note('NOT_ADMIN', await callFn('previewAttendanceCorrection', addP(e.uid), nonAdmin));
  assert.deepEqual([na.code, na.reason], ['PERMISSION_DENIED', 'NOT_ADMIN']);
  const rr = note('REASON_REQUIRED', await callFn('previewAttendanceCorrection', addP(e.uid, { reason: 'x' }), token));
  assert.deepEqual([rr.code, rr.reason], ['INVALID_ARGUMENT', 'REASON_REQUIRED']);

  const fix = { employeeUid: e.uid, date: YDAY, action: 'CORRECT_TIME', targetEventId: out, effectiveAtMs: at(YDAY, '17:00'), reason: 'Phone clock was wrong' };
  const pv = await callFn('previewAttendanceCorrection', fix, token);
  assert.equal(pv.status, 200, pv.raw);
  const st = note('STALE_PREVIEW', await callFn('applyAttendanceCorrection', { payload: fix, basisRevision: 'a'.repeat(32), requestId: requestId() }, token));
  assert.deepEqual([st.code, st.reason], ['FAILED_PRECONDITION', 'STALE_PREVIEW']);
  const first = await callFn('applyAttendanceCorrection', { payload: fix, basisRevision: pv.data.basisRevision, requestId: requestId() }, token);
  assert.equal(first.status, 200, first.raw);
  const again = { ...fix, effectiveAtMs: at(YDAY, '18:00') };
  const cp = note('CONFLICTING_CORRECTION (preview)', await callFn('previewAttendanceCorrection', again, token));
  assert.deepEqual([cp.code, cp.reason], ['FAILED_PRECONDITION', 'CONFLICTING_CORRECTION']);
  const ca = note('CONFLICTING_CORRECTION (apply)', await callFn('applyAttendanceCorrection', { payload: again, basisRevision: pv.data.basisRevision, requestId: requestId() }, token));
  assert.deepEqual([ca.code, ca.reason], ['FAILED_PRECONDITION', 'CONFLICTING_CORRECTION']);

  const rp = await callFn('previewAttendanceCorrection', { employeeUid: e.uid, date: YDAY, action: 'REVERSE', targetCorrectionId: first.data.correctionId, reason: 'Undo' }, token);
  const rev = await callFn('reverseAttendanceCorrection', { correctionId: first.data.correctionId, reason: 'Undo', basisRevision: rp.data.basisRevision, requestId: requestId() }, token);
  assert.equal(rev.status, 200, rev.raw);
  const ar = note('ALREADY_REVERSED', await callFn('reverseAttendanceCorrection', { correctionId: first.data.correctionId, reason: 'Undo again', basisRevision: rp.data.basisRevision, requestId: requestId() }, token));
  assert.deepEqual([ar.code, ar.reason], ['FAILED_PRECONDITION', 'ALREADY_REVERSED']);
  console.log('ERROR_CONTRACT', JSON.stringify(seen));
});
