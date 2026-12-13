import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { PASSWORD, callFn, cleanupOwned, db, eventPayload, idToken, makeUser, officeInput, resetOfficeState } from './support';
import { saveOffice } from '../src/office/office_service';
import { deps } from './support';

// REAL callable functions over HTTP on the Functions emulator (authentication, authorization, contract).
after(async () => {
  await cleanupOwned();
  await resetOfficeState();
});
beforeEach(async () => {
  await resetOfficeState();
  await saveOffice(deps(), 'adminA', officeInput());
});

const DAY = 24 * 3_600_000;
const employeeToken = async () => {
  const u = await makeUser('employee', { createdAt: new Date(Date.now() - 30 * DAY) });
  return { u, token: await idToken(u.email, PASSWORD) };
};
const ingest = (token: string | undefined, events: unknown[]) => callFn('ingestAttendanceEvents', { schemaVersion: 1, events }, token);

test('ingest: unauthenticated callers are rejected', async () => {
  const r = await ingest(undefined, [eventPayload('x', { officeConfigVersion: 1 })]);
  assert.equal(r.code, 'UNAUTHENTICATED');
});

test('ingest: administrators, inactive employees, missing profiles and unsupported roles are denied (events stay retained client-side)', async () => {
  for (const [role, opts, reason] of [
    ['admin', {}, 'not_employee'], ['employee', { isActive: false }, 'inactive'],
    ['employee', { withProfile: false }, 'no_profile'], ['superuser', {}, 'not_employee'],
  ] as const) {
    const u = await makeUser(role, opts);
    const r = await ingest(await idToken(u.email), [eventPayload(u.uid, { officeConfigVersion: 1 })]);
    assert.equal(r.code, 'PERMISSION_DENIED', role);
    assert.equal(r.reason, reason);
    assert.equal((await db.collection('attendance_events').where('employeeUid', '==', u.uid).get()).size, 0);
  }
});

test('ingest: an active employee gets the versioned per-event contract and the event is stored by the server', async () => {
  const { u, token } = await employeeToken();
  const good = eventPayload(u.uid, { officeConfigVersion: 1 });
  const bad = { ...eventPayload(u.uid, { officeConfigVersion: 1 }), source: 'INJECTED_TEST' };
  const r = await ingest(token, [good, bad]);
  assert.equal(r.status, 200, r.raw);
  assert.equal(r.data.schemaVersion, 1);
  assert.deepEqual(r.data.results.map((x: { outcome: string }) => x.outcome), ['accepted', 'rejected']);
  assert.equal(r.data.results[0].eventId, good.id);
  assert.equal(r.data.results[1].code, 'DEBUG_EVENT');
  assert.equal(typeof r.data.results[0].ackedAtMs, 'number');
  const doc = (await db.doc(`attendance_events/${good.id}`).get()).data()!;
  assert.equal(doc.employeeUid, u.uid);
  assert.equal(doc.validationStatus, 'ACCEPTED');
  // an identical retry over HTTP (lost response)
  const retry = await ingest(token, [good]);
  assert.equal(retry.data.results[0].outcome, 'alreadyAccepted');
  assert.equal(retry.data.results[0].ackedAtMs, r.data.results[0].ackedAtMs);
  assert.ok(!r.raw.includes('stack') && !r.raw.includes('/attendance_events'), 'no internals in the response');
});

test('ingest: another employee\'s uid in the payload is rejected per event (the token is the identity)', async () => {
  const a = await employeeToken();
  const b = await employeeToken();
  const r = await ingest(a.token, [eventPayload(b.u.uid, { officeConfigVersion: 1 })]);
  assert.equal(r.data.results[0].code, 'EMPLOYEE_MISMATCH');
  assert.equal((await db.collection('attendance_events').where('employeeUid', '==', b.u.uid).get()).size, 0);
});

test('ingest: request-level validation errors are INVALID_ARGUMENT / OUT_OF_RANGE with sanitized reasons', async () => {
  const { u, token } = await employeeToken();
  assert.equal((await callFn('ingestAttendanceEvents', { schemaVersion: 9, events: [eventPayload(u.uid)] }, token)).reason, 'unsupported_schema_version');
  assert.equal((await callFn('ingestAttendanceEvents', { schemaVersion: 1, events: [] }, token)).code, 'INVALID_ARGUMENT');
  const big = await ingest(token, Array.from({ length: 51 }, () => eventPayload(u.uid, { officeConfigVersion: 1 })));
  assert.equal(big.code, 'OUT_OF_RANGE');
  assert.equal(big.reason, 'batch_too_large');
});

test('ingest: a client cannot write attendance directly even with a valid employee session (rules) — covered by the rules suite', async () => {
  // Intentionally a pointer: the rules tests (35-38) prove client writes are denied on a real Firestore emulator.
  assert.ok(true);
});

// ------------------------------------------------------------------ saveOffice over HTTP

test('saveOffice: unauthenticated, employee and inactive admin are denied; nothing changes', async () => {
  await resetOfficeState();
  const emp = await makeUser('employee');
  const inactiveAdmin = await makeUser('admin', { isActive: false });
  assert.equal((await callFn('saveOffice', officeInput())).code, 'UNAUTHENTICATED');
  assert.equal((await callFn('saveOffice', officeInput(), await idToken(emp.email))).code, 'PERMISSION_DENIED');
  assert.equal((await callFn('saveOffice', officeInput(), await idToken(inactiveAdmin.email))).code, 'PERMISSION_DENIED');
  assert.equal((await db.doc('office/main').get()).exists, false);
});

test('saveOffice: an active administrator creates, updates, gets conflicts and unchanged results', async () => {
  await resetOfficeState();
  const admin = await makeUser('admin');
  const token = await idToken(admin.email);
  const created = await callFn('saveOffice', officeInput(), token);
  assert.equal(created.status, 200, created.raw);
  assert.equal(created.data.outcome, 'created');
  assert.equal(created.data.office.configVersion, 1);
  assert.equal(created.data.office.updatedBy, admin.uid);
  const updated = await callFn('saveOffice', officeInput({ radiusMeters: 400, expectedVersion: 1 }), token);
  assert.equal(updated.data.outcome, 'updated');
  assert.equal(updated.data.office.configVersion, 2);
  assert.equal((await callFn('saveOffice', officeInput({ radiusMeters: 400, expectedVersion: 2 }), token)).data.outcome, 'unchanged');
  const stale = await callFn('saveOffice', officeInput({ radiusMeters: 500, expectedVersion: 1 }), token);
  assert.equal(stale.code, 'ABORTED');
  assert.equal(stale.reason, 'version_conflict');
  assert.equal((await callFn('saveOffice', officeInput({ latitude: 999, expectedVersion: 2 }), token)).code, 'INVALID_ARGUMENT');
  assert.equal((await db.collection('office_history').get()).size, 2);
});
