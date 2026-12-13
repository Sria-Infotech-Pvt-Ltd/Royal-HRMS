import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { PASSWORD, auth, callFn, cleanupOwned, createInput, db, idToken, makeUser, signInResult, trackCreated } from './support';

// These tests call the REAL callable functions over HTTP on the Functions emulator.
after(cleanupOwned);

const create = (token: string | undefined, input = createInput()) => callFn('createEmployee', input, token);

test('callable: unauthenticated callers are rejected', async () => {
  const r = await create(undefined);
  assert.equal(r.code, 'UNAUTHENTICATED');
  assert.equal((await callFn('updateEmployee', { uid: 'x', fullName: 'Nope Name' })).code, 'UNAUTHENTICATED');
  assert.equal((await callFn('setEmployeeActive', { uid: 'x', isActive: false })).code, 'UNAUTHENTICATED');
});

test('callable: employee, inactive admin, missing profile and invalid role are denied everywhere', async () => {
  const cases = [
    await makeUser('employee'), await makeUser('admin', { isActive: false }),
    await makeUser('admin', { withProfile: false }), await makeUser('superuser'),
  ];
  const target = await makeUser('employee');
  for (const u of cases) {
    const t = await idToken(u.email);
    const input = createInput();
    const r = await create(t, input);
    assert.equal(r.code, 'PERMISSION_DENIED', u.uid);
    assert.equal((await callFn('updateEmployee', { uid: target.uid, fullName: 'Nope Name' }, t)).code, 'PERMISSION_DENIED');
    assert.equal((await callFn('setEmployeeActive', { uid: target.uid, isActive: false }, t)).code, 'PERMISSION_DENIED');
    assert.equal((await db.doc(`employee_provisioning/${input.requestId}`).get()).exists, false, 'nothing was provisioned');
  }
  assert.equal((await db.doc(`users/${target.uid}`).get()).data()!.isActive, true);
  assert.equal((await auth.getUser(target.uid)).disabled, false);
});

test('callable: active admin lifecycle — create, sign in, rename, deactivate, reactivate', async () => {
  const admin = await makeUser('admin');
  const token = await idToken(admin.email);
  const input = createInput();
  const created = await create(token, input);
  assert.equal(created.status, 200, created.raw);
  const emp = created.data.employee;
  await trackCreated(emp.uid, input.requestId, String(input.employeeId).toUpperCase());
  assert.equal(emp.role, 'employee');
  assert.ok(!created.raw.includes(PASSWORD), 'the password is never returned');
  assert.equal(await signInResult(String(input.email)), 'ok');

  const dup = await create(token, createInput({ email: String(input.email) }));
  assert.equal(dup.code, 'ALREADY_EXISTS'); assert.equal(dup.reason, 'duplicate_email');
  const dupId = await create(token, createInput({ employeeId: String(input.employeeId).toLowerCase() }));
  assert.equal(dupId.reason, 'duplicate_employee_id');
  assert.equal((await create(token, createInput({ role: 'admin' }))).reason, 'unexpected_field');
  assert.equal((await create(token, createInput({ password: 'short' }))).code, 'INVALID_ARGUMENT');

  const renamed = await callFn('updateEmployee', { uid: emp.uid, fullName: 'Priya Nair' }, token);
  assert.equal(renamed.data.employee.fullName, 'Priya Nair');

  const off = await callFn('setEmployeeActive', { uid: emp.uid, isActive: false }, token);
  assert.equal(off.data.employee.isActive, false);
  assert.equal(await signInResult(String(input.email)), 'USER_DISABLED');
  const on = await callFn('setEmployeeActive', { uid: emp.uid, isActive: true }, token);
  assert.equal(on.data.employee.isActive, true);
  assert.equal(await signInResult(String(input.email)), 'ok');

  // an administrator cannot be modified through the employee endpoints
  const other = await makeUser('admin');
  assert.equal((await callFn('setEmployeeActive', { uid: other.uid, isActive: false }, token)).reason, 'target_not_employee');
  assert.equal((await callFn('updateEmployee', { uid: other.uid, fullName: 'Hacked Name' }, token)).reason, 'target_not_employee');
});

test('callable: a lost response is retried safely with the same request id', async () => {
  const admin = await makeUser('admin');
  const token = await idToken(admin.email);
  const input = createInput();
  const first = await create(token, input);
  const retry = await create(token, input);
  assert.equal(retry.data.employee.uid, first.data.employee.uid);
  await trackCreated(first.data.employee.uid, input.requestId, String(input.employeeId).toUpperCase());
  assert.equal((await create(token, { ...input, fullName: 'Another Person' })).reason, 'request_conflict');
});
