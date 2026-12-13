import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { requireActiveAdmin } from '../src/core/authorization';
import { AppError } from '../src/core/errors';
import {
  cleanupStaleProvisioning, createEmployee, setEmployeeActive, updateEmployee, type Deps,
} from '../src/employees/employee_service';
import {
  PASSWORD, auth, cleanupOwned, createInput, db, deps, emailOf, employeeIdOf, makeUser, own, requestId, trackCreated, uniq,
} from './support';

after(cleanupOwned);

const reasonOf = async (p: Promise<unknown>) => {
  try { await p; return 'no-error'; } catch (e) { return e instanceof AppError ? e.reason : `non-app:${(e as Error).message}`; }
};
const failAt = (name: string): Partial<Deps> => ({ failpoint: (s) => { if (s === name) throw new Error('injected'); } });
const create = async (adminUid: string, input = createInput(), d: Deps = deps()) => {
  const r = await createEmployee(d, adminUid, input);
  await trackCreated(r.uid, input.requestId, String(input.employeeId).toUpperCase());
  return r;
};
const authCount = async (email: string) => { try { await auth.getUserByEmail(email); return 1; } catch { return 0; } };

// ------------------------------------------------------------------ authorization
test('authorization: only an active admin with a profile is accepted', async () => {
  const admin = await makeUser('admin');
  const employee = await makeUser('employee');
  const inactiveAdmin = await makeUser('admin', { isActive: false });
  const noProfile = await makeUser('admin', { withProfile: false });
  const badRole = await makeUser('superuser');
  assert.equal(await requireActiveAdmin(db, admin.uid), admin.uid);
  assert.equal(await reasonOf(requireActiveAdmin(db, undefined)), 'unauthenticated');
  for (const u of [employee, inactiveAdmin, noProfile, badRole]) {
    assert.equal(await reasonOf(requireActiveAdmin(db, u.uid)), 'not_admin', u.uid);
  }
  assert.equal(await reasonOf(requireActiveAdmin(db, 'does-not-exist')), 'not_admin');
});

// ------------------------------------------------------------------ creation
test('creates an active employee: Auth, profile, reservation, operation; password never stored', async () => {
  const admin = await makeUser('admin');
  const input = createInput({ employeeId: ` ${employeeIdOf().toLowerCase()} `, email: ` ${emailOf().toUpperCase()} ` });
  const r = await create(admin.uid, input);
  assert.equal(r.role, 'employee');
  assert.equal(r.isActive, true);
  assert.equal(r.employeeId, String(input.employeeId).trim().toUpperCase());
  const user = await auth.getUser(r.uid);
  assert.equal(user.disabled, false);
  assert.equal(user.email, String(input.email).trim().toLowerCase());
  const profile = (await db.doc(`users/${r.uid}`).get()).data()!;
  assert.deepEqual(Object.keys(profile).sort(), ['createdAt', 'email', 'employeeId', 'fullName', 'isActive', 'role', 'updatedAt']);
  const res = (await db.doc(`employee_id_reservations/${r.employeeId}`).get()).data()!;
  assert.equal(res.state, 'active');
  assert.equal(res.uid, r.uid);
  const op = (await db.doc(`employee_provisioning/${input.requestId}`).get()).data()!;
  assert.equal(op.state, 'completed');
  for (const doc of [profile, res, op]) assert.ok(!JSON.stringify(doc).includes(PASSWORD), 'password leaked into a stored document');
  assert.ok(!JSON.stringify(r).includes(PASSWORD));
});

test('creates an inactive employee: Auth account stays disabled', async () => {
  const admin = await makeUser('admin');
  const r = await create(admin.uid, createInput({ isActive: false }));
  assert.equal(r.isActive, false);
  assert.equal((await auth.getUser(r.uid)).disabled, true);
});

test('invalid input is rejected without side effects; role fields are refused', async () => {
  const admin = await makeUser('admin');
  for (const bad of [{ employeeId: 'a/b' }, { fullName: ' ' }, { email: 'nope' }, { password: 'short' }, { role: 'admin' }]) {
    const input = createInput(bad);
    const reason = await reasonOf(createEmployee(deps(), admin.uid, input));
    assert.ok(['validation', 'unexpected_field'].includes(reason), `${JSON.stringify(Object.keys(bad))} -> ${reason}`);
    assert.equal((await db.doc(`employee_provisioning/${input.requestId}`).get()).exists, false);
  }
});

test('duplicate email is rejected and releases the employee ID', async () => {
  const admin = await makeUser('admin');
  const existing = await makeUser('employee');
  const input = createInput({ email: existing.email.toUpperCase() });
  assert.equal(await reasonOf(createEmployee(deps(), admin.uid, input)), 'duplicate_email');
  assert.equal((await db.doc(`employee_id_reservations/${String(input.employeeId).toUpperCase()}`).get()).exists, false);
  // same request replayed gives the same stored answer
  assert.equal(await reasonOf(createEmployee(deps(), admin.uid, input)), 'duplicate_email');
  // the ID is reusable by a new request
  const again = createInput({ employeeId: input.employeeId });
  const r = await create(admin.uid, again);
  assert.equal(r.employeeId, String(input.employeeId).toUpperCase());
});

test('duplicate employee ID: against a reservation, a legacy profile, and case-insensitively', async () => {
  const admin = await makeUser('admin');
  const first = createInput();
  await create(admin.uid, first);
  const dup = createInput({ employeeId: String(first.employeeId).toLowerCase() });
  assert.equal(await reasonOf(createEmployee(deps(), admin.uid, dup)), 'duplicate_employee_id');
  // an ID that exists only as a profile (fixture/legacy, no reservation)
  const legacy = await makeUser('employee');
  assert.equal(await reasonOf(createEmployee(deps(), admin.uid, createInput({ employeeId: legacy.employeeId }))), 'duplicate_employee_id');
  assert.equal(await authCount(String(dup.email)), 0);
});

test('concurrent requests for the same employee ID create at most one employee', async () => {
  const admin = await makeUser('admin');
  const id = employeeIdOf();
  const inputs = Array.from({ length: 5 }, () => createInput({ employeeId: id }));
  const results = await Promise.allSettled(inputs.map((i) => createEmployee(deps(), admin.uid, i)));
  const ok = results.filter((r) => r.status === 'fulfilled');
  assert.equal(ok.length, 1);
  for (const [k, r] of results.entries()) {
    if (r.status === 'fulfilled') await trackCreated(r.value.uid, inputs[k].requestId, id);
    else assert.equal((r.reason as AppError).reason, 'duplicate_employee_id');
  }
  const users = await db.collection('users').where('employeeId', '==', id).get();
  assert.equal(users.size, 1);
});

test('concurrent requests with the same request ID create exactly one account', async () => {
  const admin = await makeUser('admin');
  const input = createInput();
  const results = await Promise.allSettled([1, 2, 3].map(() => createEmployee(deps(), admin.uid, input)));
  const ok = results.filter((r) => r.status === 'fulfilled');
  assert.ok(ok.length >= 1);
  for (const r of results) if (r.status === 'rejected') assert.ok(['in_progress', 'provisioning_incomplete'].includes((r.reason as AppError).reason), (r.reason as AppError).reason);
  const uids = new Set(ok.map((r) => (r as PromiseFulfilledResult<{ uid: string }>).value.uid));
  assert.equal(uids.size, 1);
  await trackCreated([...uids][0], input.requestId, String(input.employeeId).toUpperCase());
  assert.equal((await db.collection('users').where('email', '==', String(input.email)).get()).size, 1);
});

test('a repeated identical request (lost response) returns the same employee and no second account', async () => {
  const admin = await makeUser('admin');
  const input = createInput();
  const first = await create(admin.uid, input);
  const second = await createEmployee(deps(), admin.uid, input);
  assert.equal(second.uid, first.uid);
  assert.equal((await db.collection('users').where('email', '==', String(input.email)).get()).size, 1);
  // the replay reflects later edits instead of failing
  await updateEmployee(deps(), admin.uid, { uid: first.uid, fullName: 'Renamed Person' });
  assert.equal((await createEmployee(deps(), admin.uid, input)).fullName, 'Renamed Person');
});

test('reusing a request ID with different details (or by another admin) is rejected', async () => {
  const admin = await makeUser('admin');
  const other = await makeUser('admin');
  const input = createInput();
  await create(admin.uid, input);
  assert.equal(await reasonOf(createEmployee(deps(), admin.uid, { ...input, fullName: 'Different Name' })), 'request_conflict');
  assert.equal(await reasonOf(createEmployee(deps(), admin.uid, { ...input, isActive: false })), 'request_conflict');
  assert.equal(await reasonOf(createEmployee(deps(), other.uid, input)), 'request_conflict');
});

// ------------------------------------------------------------------ failure recovery
for (const point of ['after_reserve', 'after_auth_create', 'after_profile', 'after_enable'] as const) {
  test(`failure at ${point}: the same request resumes and completes with one account`, async () => {
    const admin = await makeUser('admin');
    const input = createInput();
    assert.equal(await reasonOf(createEmployee(deps(failAt(point)), admin.uid, input)), 'provisioning_incomplete');
    // fail closed while incomplete: nobody can sign in, and the ID/email are held
    const op = (await db.doc(`employee_provisioning/${input.requestId}`).get()).data()!;
    assert.equal(op.state, 'reserved');
    if (point !== 'after_reserve') assert.equal((await auth.getUser(op.uid)).disabled || point === 'after_enable', true);
    if (point !== 'after_reserve') {
      // once an Auth account exists the ID stays held (a reservation with no account yet is takeover-able, see below)
      assert.equal(await reasonOf(createEmployee(deps(), admin.uid, createInput({ employeeId: input.employeeId }))), 'duplicate_employee_id');
    }
    const r = await create(admin.uid, input);
    assert.equal(r.isActive, true);
    assert.equal((await auth.getUser(r.uid)).disabled, false);
    assert.equal((await db.collection('users').where('email', '==', String(input.email)).get()).size, 1);
    assert.equal((await db.doc(`employee_provisioning/${input.requestId}`).get()).data()!.attempts, 2);
  });
}

test('Auth creation failure is retriable and leaves nothing half-made', async () => {
  const admin = await makeUser('admin');
  const input = createInput();
  const failingAuth = new Proxy(auth, {
    get: (t, p, r) => (p === 'createUser' ? async () => { throw new Error('auth outage'); } : Reflect.get(t, p, r)),
  });
  assert.equal(await reasonOf(createEmployee(deps({ auth: failingAuth }), admin.uid, input)), 'provisioning_incomplete');
  assert.equal(await authCount(String(input.email)), 0);
  assert.equal((await db.collection('users').where('email', '==', String(input.email)).get()).size, 0);
  const r = await create(admin.uid, input);
  assert.equal(r.email, String(input.email));
});

test('an expired lease can be resumed; a live lease cannot (duplicate-request protection)', async () => {
  const admin = await makeUser('admin');
  const input = createInput();
  // simulate a worker that died mid-flight holding a live lease
  await assert.rejects(createEmployee(deps(failAt('after_auth_create')), admin.uid, input));
  await db.doc(`employee_provisioning/${input.requestId}`).update({ leaseUntil: Timestamp.fromMillis(Date.now() + 60_000) });
  assert.equal(await reasonOf(createEmployee(deps(), admin.uid, input)), 'in_progress');
  await db.doc(`employee_provisioning/${input.requestId}`).update({ leaseUntil: Timestamp.fromMillis(0) });
  const r = await create(admin.uid, input);
  assert.equal(r.isActive, true);
});

test('stale provisioning cleanup removes only owned orphans and frees the ID; unrelated users survive', async () => {
  const admin = await makeUser('admin');
  const bystander = await makeUser('employee');
  const input = createInput();
  await assert.rejects(createEmployee(deps(failAt('after_profile')), admin.uid, input));
  const op = (await db.doc(`employee_provisioning/${input.requestId}`).get()).data()!;
  own(`users/${op.uid}`);
  const out = await cleanupStaleProvisioning(deps(), new Date(Date.now() + 1000));
  assert.ok(out.abandoned.includes(input.requestId));
  assert.equal((await db.doc(`users/${op.uid}`).get()).exists, false);
  assert.equal(await authCount(String(input.email)), 0);
  assert.equal((await db.doc(`employee_id_reservations/${op.employeeId}`).get()).exists, false);
  assert.equal((await db.doc(`employee_provisioning/${input.requestId}`).get()).data()!.state, 'abandoned');
  assert.equal((await auth.getUser(bystander.uid)).email, bystander.email);
  assert.equal((await db.doc(`users/${bystander.uid}`).get()).exists, true);
  // a stale operation whose Auth account is ENABLED (not provably an unfinished orphan) is left alone
  const input2 = createInput();
  await assert.rejects(createEmployee(deps(failAt('after_enable')), admin.uid, input2));
  const op2 = (await db.doc(`employee_provisioning/${input2.requestId}`).get()).data()!;
  own(`users/${op2.uid}`); await trackCreated(op2.uid, input2.requestId, op2.employeeId);
  const out2 = await cleanupStaleProvisioning(deps(), new Date(Date.now() + 1000));
  assert.ok(out2.skipped.includes(input2.requestId));
  assert.equal((await auth.getUser(op2.uid)).email, String(input2.email));
});

test('a stale, never-authenticated reservation can be taken over by a new request', async () => {
  const admin = await makeUser('admin');
  const stale = createInput();
  await assert.rejects(createEmployee(deps(failAt('after_reserve')), admin.uid, stale));
  await db.doc(`employee_provisioning/${stale.requestId}`).update({ leaseUntil: Timestamp.fromMillis(0) });
  const fresh = createInput({ employeeId: stale.employeeId });
  const r = await create(admin.uid, fresh);
  assert.equal(r.employeeId, String(stale.employeeId).toUpperCase());
  assert.equal((await db.doc(`employee_provisioning/${stale.requestId}`).get()).data()!.state, 'abandoned');
});

// ------------------------------------------------------------------ management
test('updates the full name in Firestore and Auth; immutable fields are untouched', async () => {
  const admin = await makeUser('admin');
  const r = await create(admin.uid);
  const u = await updateEmployee(deps(), admin.uid, { uid: r.uid, fullName: '  Neha Kulkarni ' });
  assert.equal(u.fullName, 'Neha Kulkarni');
  assert.equal((await auth.getUser(r.uid)).displayName, 'Neha Kulkarni');
  assert.deepEqual([u.employeeId, u.email, u.role, u.createdAt], [r.employeeId, r.email, r.role, r.createdAt]);
  assert.ok(u.updatedAt >= r.updatedAt);
  assert.equal(await reasonOf(updateEmployee(deps(), admin.uid, { uid: r.uid, fullName: 'x' })), 'validation');
  for (const extra of [{ employeeId: 'NEW-1' }, { email: 'x@y.zz' }, { role: 'admin' }]) {
    assert.equal(await reasonOf(updateEmployee(deps(), admin.uid, { uid: r.uid, fullName: 'Valid Name', ...extra })), 'unexpected_field');
  }
});

test('administrators and missing users cannot be managed through these endpoints', async () => {
  const admin = await makeUser('admin');
  const other = await makeUser('admin');
  assert.equal(await reasonOf(updateEmployee(deps(), admin.uid, { uid: other.uid, fullName: 'Hacked Name' })), 'target_not_employee');
  assert.equal(await reasonOf(setEmployeeActive(deps(), admin.uid, { uid: other.uid, isActive: false })), 'target_not_employee');
  assert.equal((await auth.getUser(other.uid)).disabled, false);
  assert.equal((await db.doc(`users/${other.uid}`).get()).data()!.isActive, true);
  assert.equal(await reasonOf(setEmployeeActive(deps(), admin.uid, { uid: 'nobody', isActive: false })), 'not_found');
});

test('deactivate then reactivate; repeats are idempotent; history untouched', async () => {
  const admin = await makeUser('admin');
  const r = await create(admin.uid);
  await db.doc(`attendance_events/${uniq()}`).set({ employeeUid: r.uid, type: 'check_in' });
  await db.doc(`daily_attendance/${r.uid}_2026-01-01`).set({ employeeUid: r.uid, date: '2026-01-01' });
  own(...(await db.collection('attendance_events').where('employeeUid', '==', r.uid).get()).docs.map((d) => d.ref.path), `daily_attendance/${r.uid}_2026-01-01`);
  const snapshot = async () => [
    (await db.collection('attendance_events').where('employeeUid', '==', r.uid).get()).docs.map((d) => d.data()),
    (await db.doc(`daily_attendance/${r.uid}_2026-01-01`).get()).data(),
  ];
  const before = await snapshot();

  const off = await setEmployeeActive(deps(), admin.uid, { uid: r.uid, isActive: false });
  assert.equal(off.isActive, false);
  assert.equal((await auth.getUser(r.uid)).disabled, true);
  assert.ok((await auth.getUser(r.uid)).tokensValidAfterTime);
  const again = await setEmployeeActive(deps(), admin.uid, { uid: r.uid, isActive: false });
  assert.equal(again.updatedAt, off.updatedAt, 'a repeated operation must not rewrite the profile');
  const on = await setEmployeeActive(deps(), admin.uid, { uid: r.uid, isActive: true });
  assert.equal(on.isActive, true);
  assert.equal((await auth.getUser(r.uid)).disabled, false);
  assert.equal((await setEmployeeActive(deps(), admin.uid, { uid: r.uid, isActive: true })).updatedAt, on.updatedAt);
  assert.deepEqual(await snapshot(), before);
  assert.deepEqual([on.employeeId, on.email, on.createdAt], [r.employeeId, r.email, r.createdAt]);
});

test('partial deactivation fails closed and a retry converges', async () => {
  const admin = await makeUser('admin');
  const r = await create(admin.uid);
  assert.equal(await reasonOf(setEmployeeActive(deps(failAt('after_profile_state')), admin.uid, { uid: r.uid, isActive: false })), 'status_incomplete');
  // profile already blocks access even though Auth is still enabled
  assert.equal((await db.doc(`users/${r.uid}`).get()).data()!.isActive, false);
  assert.equal((await auth.getUser(r.uid)).disabled, false);
  const done = await setEmployeeActive(deps(), admin.uid, { uid: r.uid, isActive: false });
  assert.equal(done.isActive, false);
  assert.equal((await auth.getUser(r.uid)).disabled, true);
});

test('partial activation never grants access early and a retry converges', async () => {
  const admin = await makeUser('admin');
  const r = await create(admin.uid, createInput({ isActive: false }));
  assert.equal(await reasonOf(setEmployeeActive(deps(failAt('after_auth_state')), admin.uid, { uid: r.uid, isActive: true })), 'status_incomplete');
  assert.equal((await db.doc(`users/${r.uid}`).get()).data()!.isActive, false, 'profile (rules) still denies access');
  const done = await setEmployeeActive(deps(), admin.uid, { uid: r.uid, isActive: true });
  assert.equal(done.isActive, true);
  assert.equal((await auth.getUser(r.uid)).disabled, false);
});

test('request ids from the same admin are scoped per request, uid helper sanity', () => {
  assert.notEqual(requestId(), requestId());
  assert.notEqual(uniq(), uniq());
});
