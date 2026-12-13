import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { Timestamp } from 'firebase-admin/firestore';
import { requireActiveEmployee } from '../src/core/authorization';
import { AppError } from '../src/core/errors';
import { ingestAttendanceEvents, type EventResult } from '../src/attendance/ingest_service';
import { CLOCK_SKEW_TOLERANCE_MS as TOL } from '../src/attendance/ingest_policy';
import { evaluateAt, loadChain, transitionId, headRef, type Transition } from '../src/employees/eligibility';
import { migrateEligibility } from '../src/employees/eligibility_migration';
import { assertDemoEmulatorOnly } from '../src/scripts/migrate_employee_eligibility';
import { cleanupStaleProvisioning, createEmployee, setEmployeeActive, updateEmployee, type Deps } from '../src/employees/employee_service';
import { saveOffice } from '../src/office/office_service';
import { auth, callFn, cleanupOwned, createInput, db, deps, eventPayload, idToken, makeUser, officeInput, resetOfficeState, trackCreated } from './support';

const DAY = 24 * 3_600_000;
const MIN = 60_000;
const NOW = Date.now();
const clock = (t = NOW) => ({ now: () => new Date(t) });

after(async () => { await cleanupOwned(); await resetOfficeState(); });
beforeEach(async () => {
  await resetOfficeState();
  await saveOffice(deps(clock(NOW - 10 * DAY)), 'adminA', officeInput());
  await saveOffice(deps(clock(NOW - 5 * DAY)), 'adminA', officeInput({ radiusMeters: 300, expectedVersion: 1 }));
});

const reasonOf = async (p: Promise<unknown>) => { try { await p; return 'no-error'; } catch (e) { return e instanceof AppError ? e.reason : `non-app:${(e as Error).message}`; } };
const failAt = (name: string): Partial<Deps> => ({ failpoint: (s) => { if (s === name) throw new Error('injected'); } });
const create = async (adminUid: string, input = createInput(), d: Deps = deps()) => {
  const r = await createEmployee(d, adminUid, input);
  await trackCreated(r.uid, input.requestId, String(input.employeeId).toUpperCase());
  return r;
};
const chain = async (uid: string) => {
  const c = await loadChain(db, uid);
  assert.equal(c.kind, 'ok', `chain of ${uid} must be valid`);
  return c.kind === 'ok' ? c : (undefined as never);
};
const transitions = async (uid: string) => (await headRef(db, uid).collection('transitions').orderBy('version').get()).docs.map((d) => d.data());

// ------------------------------------------------------------------ provisioning integration

test('provisioning: an active employee gets one PROVISIONED active record with the administrator and request identity', async () => {
  const admin = await makeUser('admin');
  const input = createInput({ isActive: true });
  const emp = await create(admin.uid, input, deps({ now: () => new Date(NOW) }));
  const t = await transitions(emp.uid);
  assert.equal(t.length, 1);
  assert.deepEqual(
    [t[0].version, t[0].isActive, t[0].previousIsActive, t[0].cause, t[0].changedBy, t[0].operationId],
    [1, true, null, 'PROVISIONED', admin.uid, input.requestId],
  );
  assert.equal((t[0].effectiveAt as Timestamp).toMillis(), NOW);
  const c = await chain(emp.uid);
  assert.equal(c.head.provenance, 'PROVISIONED');
  assert.equal(c.head.currentIsActive, true);
});

test('provisioning: an inactive employee gets an inactive initial record', async () => {
  const admin = await makeUser('admin');
  const emp = await create(admin.uid, createInput({ isActive: false }));
  const c = await chain(emp.uid);
  assert.deepEqual([c.head.currentVersion, c.head.currentIsActive], [1, false]);
});

test('provisioning: a retried (completed or resumed) request never duplicates history', async () => {
  const admin = await makeUser('admin');
  const input = createInput();
  const emp = await create(admin.uid, input);
  await createEmployee(deps(), admin.uid, input); // replay of a finished request
  assert.equal((await transitions(emp.uid)).length, 1);

  const input2 = createInput();
  await assert.rejects(createEmployee(deps(failAt('after_profile')), admin.uid, input2)); // profile + history committed, then failure
  const resumed = await createEmployee(deps(), admin.uid, input2);
  await trackCreated(resumed.uid, input2.requestId, String(input2.employeeId).toUpperCase());
  assert.equal((await transitions(resumed.uid)).length, 1, 'resume after a partial failure appends nothing');
  assert.equal((await chain(resumed.uid)).head.currentVersion, 1);
});

test('provisioning: a failure BEFORE the profile exists leaves no eligibility; abandoned provisioning removes it', async () => {
  const admin = await makeUser('admin');
  const early = createInput();
  await assert.rejects(createEmployee(deps(failAt('after_auth_create')), admin.uid, early));
  const op = (await db.doc(`employee_provisioning/${early.requestId}`).get()).data()!;
  assert.equal((await headRef(db, op.uid).get()).exists, false, 'no misleading active eligibility');
  await trackCreated(op.uid, early.requestId, String(early.employeeId).toUpperCase());

  const late = createInput();
  await assert.rejects(createEmployee(deps(failAt('after_profile')), admin.uid, late));
  const lateOp = (await db.doc(`employee_provisioning/${late.requestId}`).get()).data()!;
  await trackCreated(lateOp.uid, late.requestId, String(late.employeeId).toUpperCase());
  assert.equal((await headRef(db, lateOp.uid).get()).exists, true, 'profile and history commit together');
  assert.equal((await auth.getUser(lateOp.uid)).disabled, true, 'nobody can sign in before the history starts and provisioning finishes');
  const report = await cleanupStaleProvisioning(deps(), new Date(Date.now() + 10 * 60_000));
  assert.ok(report.abandoned.includes(late.requestId));
  assert.equal((await headRef(db, lateOp.uid).get()).exists, false);
  assert.equal((await headRef(db, lateOp.uid).collection('transitions').get()).size, 0);
});

// ------------------------------------------------------------------ activation and deactivation

test('status changes append one transition each; unchanged repeats and name edits append nothing', async () => {
  const admin = await makeUser('admin');
  const emp = await create(admin.uid, createInput(), deps({ now: () => new Date(NOW - 30 * DAY) }));
  await updateEmployee(deps(), admin.uid, { uid: emp.uid, fullName: 'New Name Here' });
  assert.equal((await transitions(emp.uid)).length, 1, 'a name update is not an eligibility change');

  await setEmployeeActive(deps({ now: () => new Date(NOW - 2 * DAY) }), admin.uid, { uid: emp.uid, isActive: false });
  await setEmployeeActive(deps(), admin.uid, { uid: emp.uid, isActive: false }); // unchanged repeat
  let t = await transitions(emp.uid);
  assert.equal(t.length, 2);
  assert.deepEqual([t[1].version, t[1].isActive, t[1].previousIsActive, t[1].cause, t[1].changedBy], [2, false, true, 'STATUS_CHANGE', admin.uid]);
  assert.equal((t[1].effectiveAt as Timestamp).toMillis(), NOW - 2 * DAY, 'effectiveAt is the server clock read in the committing transaction');

  await setEmployeeActive(deps({ now: () => new Date(NOW - DAY) }), admin.uid, { uid: emp.uid, isActive: true });
  await setEmployeeActive(deps(), admin.uid, { uid: emp.uid, isActive: true });
  t = await transitions(emp.uid);
  assert.deepEqual(t.map((x) => [x.version, x.isActive]), [[1, true], [2, false], [3, true]]);
  const c = await chain(emp.uid);
  assert.equal(c.head.currentVersion, 3);
  assert.equal((await db.doc(`users/${emp.uid}`).get()).data()!.isActive, true);
});

test('a partial Auth failure after the profile commit keeps one transition; the retry converges without appending', async () => {
  const admin = await makeUser('admin');
  const emp = await create(admin.uid);
  assert.equal(await reasonOf(setEmployeeActive(deps(failAt('after_profile_state')), admin.uid, { uid: emp.uid, isActive: false })), 'status_incomplete');
  assert.equal((await db.doc(`users/${emp.uid}`).get()).data()!.isActive, false, 'fail-closed: already inactive');
  assert.equal((await auth.getUser(emp.uid)).disabled, false, 'Auth had not been disabled yet');
  assert.equal((await transitions(emp.uid)).length, 2);
  await setEmployeeActive(deps(), admin.uid, { uid: emp.uid, isActive: false });
  assert.equal((await auth.getUser(emp.uid)).disabled, true);
  assert.equal((await transitions(emp.uid)).length, 2, 'the retry appended nothing');
});

test('activation: an Auth step that fails first changes nothing; a retry then appends exactly one transition', async () => {
  const admin = await makeUser('admin');
  const emp = await create(admin.uid, createInput({ isActive: false }));
  assert.equal(await reasonOf(setEmployeeActive(deps(failAt('after_auth_state')), admin.uid, { uid: emp.uid, isActive: true })), 'status_incomplete');
  assert.equal((await transitions(emp.uid)).length, 1, 'profile (and history) did not flip yet');
  await setEmployeeActive(deps(), admin.uid, { uid: emp.uid, isActive: true });
  assert.equal((await transitions(emp.uid)).length, 2);
});

test('an administrator who is no longer an active admin cannot commit a status change (re-checked inside the transaction)', async () => {
  const admin = await makeUser('admin', { isActive: false });
  const emp = await makeUser('employee');
  assert.equal(await reasonOf(setEmployeeActive(deps(), admin.uid, { uid: emp.uid, isActive: false })), 'not_admin');
  assert.equal((await db.doc(`users/${emp.uid}`).get()).data()!.isActive, true);
  assert.equal((await transitions(emp.uid)).length, 1);
});

test('concurrent opposing requests leave a valid chain, consistent profile/head, and Auth in line with the profile', async () => {
  const admin = await makeUser('admin');
  for (let round = 0; round < 4; round++) {
    const emp = await create(admin.uid);
    const results = await Promise.allSettled([
      setEmployeeActive(deps(), admin.uid, { uid: emp.uid, isActive: false }),
      setEmployeeActive(deps(), admin.uid, { uid: emp.uid, isActive: true }),
    ]);
    for (const r of results) {
      if (r.status === 'rejected') assert.ok(['status_superseded', 'status_incomplete'].includes((r.reason as AppError).reason), String((r.reason as AppError).reason));
    }
    const c = await chain(emp.uid);
    const profileActive = (await db.doc(`users/${emp.uid}`).get()).data()!.isActive;
    assert.equal(c.head.currentIsActive, profileActive, 'head agrees with the profile');
    // Converge: a follow-up retry of the final state makes Auth agree as well.
    await setEmployeeActive(deps(), admin.uid, { uid: emp.uid, isActive: profileActive });
    assert.equal((await auth.getUser(emp.uid)).disabled, !profileActive);
  }
});

// ------------------------------------------------------------------ migration

test('migration: records only the current state as a BASELINE, is idempotent, never overwrites and skips admins', async () => {
  const active = await makeUser('employee', { history: 'none' });
  const inactive = await makeUser('employee', { history: 'none', isActive: false });
  const withHistory = await makeUser('employee'); // already has PROVISIONED history
  const admin = await makeUser('admin');
  const before = (await headRef(db, withHistory.uid).get()).data();
  const first = await migrateEligibility({ db, now: () => new Date(NOW) });
  assert.ok(first.created >= 2);
  const a = await chain(active.uid);
  assert.deepEqual([a.head.provenance, a.head.currentIsActive, a.head.currentVersion, a.transitions[0].effectiveAtMs], ['BASELINE', true, 1, NOW]);
  assert.equal((await chain(inactive.uid)).head.currentIsActive, false);
  assert.equal((await headRef(db, admin.uid).get()).exists, false, 'administrators have no employee eligibility');
  assert.deepEqual((await headRef(db, withHistory.uid).get()).data(), before, 'existing history is untouched');
  const second = await migrateEligibility({ db, now: () => new Date(NOW + DAY) });
  assert.equal(second.created, 0);
  assert.equal((await chain(active.uid)).transitions[0].effectiveAtMs, NOW, 'a second run does not rewrite');
  // An inconsistent record is reported and never overwritten.
  await headRef(db, active.uid).update({ currentIsActive: false });
  const third = await migrateEligibility({ db });
  assert.ok(third.inconsistent >= 1);
  assert.equal((await headRef(db, active.uid).get()).data()!.currentIsActive, false);
});

test('migration utility refuses production projects, non-local hosts and credentials (no override exists)', () => {
  const ok = { GCLOUD_PROJECT: 'demo-geo-attendance', FIRESTORE_EMULATOR_HOST: '127.0.0.1:8080' };
  assert.equal(assertDemoEmulatorOnly(ok), 'demo-geo-attendance');
  assert.throws(() => assertDemoEmulatorOnly({ ...ok, GCLOUD_PROJECT: 'geo-attendance-c54bd' }), /not a demo/);
  assert.throws(() => assertDemoEmulatorOnly({ ...ok, GCLOUD_PROJECT: 'geo-attendance-c54bd', ALLOW_PRODUCTION_OFFICE_MIGRATION: 'I-UNDERSTAND-THIS-WRITES-PRODUCTION' }), /not a demo/);
  assert.throws(() => assertDemoEmulatorOnly({ ...ok, FIRESTORE_EMULATOR_HOST: 'firestore.googleapis.com' }), /not a local/);
  assert.throws(() => assertDemoEmulatorOnly({ GCLOUD_PROJECT: 'demo-x' }), /FIRESTORE_EMULATOR_HOST/);
  assert.throws(() => assertDemoEmulatorOnly({ ...ok, GOOGLE_APPLICATION_CREDENTIALS: '/x.json' }), /credentials/);
});

// ------------------------------------------------------------------ pure evaluation semantics

const T = (version: number, isActive: boolean, at: number): Transition => ({ version, isActive, previousIsActive: version === 1 ? null : !isActive, effectiveAtMs: at });
const base = 1_000_000_000_000;
const ch = (prov: 'PROVISIONED' | 'BASELINE' = 'PROVISIONED') => ({
  head: { currentVersion: 3, currentIsActive: true, firstEffectiveAtMs: base, provenance: prov },
  transitions: [T(1, true, base), T(2, false, base + 10 * DAY), T(3, true, base + 20 * DAY)],
});

test('evaluation: a transition is effective from its timestamp INCLUSIVE (zero tolerance)', () => {
  const c = ch();
  const at = base + 10 * DAY;
  assert.equal(evaluateAt(c, at - 1, 0).kind, 'eligible');
  assert.equal(evaluateAt(c, at, 0).kind, 'ineligible');
  assert.equal(evaluateAt(c, at + 1, 0).kind, 'ineligible');
  const re = base + 20 * DAY;
  assert.equal(evaluateAt(c, re - 1, 0).kind, 'ineligible');
  assert.equal(evaluateAt(c, re, 0).kind, 'eligible');
});

test('evaluation: with the device-clock tolerance, detections near a transition are flagged, never rejected', () => {
  const c = ch();
  const at = base + 10 * DAY;
  assert.equal(evaluateAt(c, at - TOL - 1, TOL).kind, 'eligible');
  assert.equal(evaluateAt(c, at - TOL, TOL).kind, 'boundary');
  assert.equal(evaluateAt(c, at - 1, TOL).kind, 'boundary');
  assert.equal(evaluateAt(c, at, TOL).kind, 'boundary');
  assert.equal(evaluateAt(c, at + 1, TOL).kind, 'boundary');
  assert.equal(evaluateAt(c, at + TOL, TOL).kind, 'boundary');
  assert.equal(evaluateAt(c, at + TOL + 1, TOL).kind, 'ineligible');
});

test('evaluation: right after a PROVISIONED account was created is certain (no tolerance); a BASELINE keeps its tolerance', () => {
  assert.equal(evaluateAt(ch('PROVISIONED'), base + MIN, TOL).kind, 'eligible', 'a brand-new employee\'s first events are not flagged');
  assert.equal(evaluateAt(ch('PROVISIONED'), base + TOL, TOL).kind, 'eligible');
  assert.equal(evaluateAt(ch('PROVISIONED'), base - MIN, TOL).kind, 'boundary', 'but just BEFORE creation is still ambiguous');
  assert.equal(evaluateAt(ch('BASELINE'), base + MIN, TOL).kind, 'boundary', 'a baseline cannot vouch for what came before it');
});

test('evaluation: before the first transition is UNKNOWN for a baseline and ineligible for a provisioned account', () => {
  assert.equal(evaluateAt(ch('BASELINE'), base - DAY, TOL).kind, 'unknown');
  assert.equal(evaluateAt(ch('PROVISIONED'), base - DAY, TOL).kind, 'ineligible');
  assert.equal(evaluateAt(ch('BASELINE'), base - 5 * MIN, TOL).kind, 'boundary');
});

// ------------------------------------------------------------------ ingestion policy

async function emp(history: Parameters<typeof makeUser>[1]) { return makeUser('employee', { createdAt: new Date(NOW - 60 * DAY), ...history }); }
async function setChain(uid: string, steps: Array<[boolean, number]>, provenance: 'PROVISIONED' | 'BASELINE' = 'PROVISIONED') {
  await db.recursiveDelete(headRef(db, uid));
  let prev: boolean | null = null;
  for (let i = 0; i < steps.length; i++) {
    const [isActive, at] = steps[i];
    await headRef(db, uid).collection('transitions').doc(transitionId(i + 1)).create({
      uid, version: i + 1, isActive, previousIsActive: prev, effectiveAt: Timestamp.fromMillis(at), cause: 'STATUS_CHANGE', changedBy: 'system:test', operationId: 'test',
    });
    prev = isActive;
  }
  await headRef(db, uid).set({
    uid, currentVersion: steps.length, currentIsActive: steps[steps.length - 1][0], firstEffectiveAt: Timestamp.fromMillis(steps[0][1]),
    provenance, updatedAt: Timestamp.fromMillis(steps[0][1]),
  });
}
async function submit(uid: string, events: unknown[], at = NOW) {
  const caller = await requireActiveEmployee(db, uid);
  return ingestAttendanceEvents(deps(clock(at)), caller, { schemaVersion: 1, events });
}
const one = async (uid: string, ev: unknown, at = NOW): Promise<EventResult> => (await submit(uid, [ev], at)).results[0];
const stored = async (id: string) => (await db.doc(`attendance_events/${id}`).get()).data();
const at = (ms: number, uid: string, over: Record<string, unknown> = {}) => eventPayload(uid, { detectedAtMs: ms, officeConfigVersion: 2, ...over });

test('known active period: accepted without eligibility flags', async () => {
  const e = await emp({});
  const ev = at(NOW - MIN, e.uid);
  const r = await one(e.uid, ev);
  assert.deepEqual([r.outcome, r.code], ['accepted', 'ACCEPTED']);
  assert.equal((await stored(ev.id))!.validationStatus, 'ACCEPTED');
});

test('known inactive period: rejected, kept off the server; delayed delivery after reactivation uses the ORIGINAL time', async () => {
  const e = await emp({});
  // active -30d..-4d, INACTIVE -4d..-1d, active again from -1d (the employee is active NOW).
  await setChain(e.uid, [[true, NOW - 30 * DAY], [false, NOW - 4 * DAY], [true, NOW - DAY]]);
  const during = at(NOW - 2 * DAY, e.uid); // recorded while deactivated (offline device), delivered after reactivation
  const r = await one(e.uid, during);
  assert.deepEqual([r.outcome, r.code], ['rejected', 'EMPLOYEE_INELIGIBLE_AT_DETECTION']);
  assert.equal(await stored(during.id), undefined, 'known-ineligible events never become attendance');
  const before = at(NOW - 6 * DAY, e.uid, { officeConfigVersion: 1 }); // office v1 was effective then
  assert.equal((await one(e.uid, before)).outcome, 'accepted', 'detected BEFORE the deactivation: eligible, even though delivered late');
  const after = at(NOW - 12 * 3_600_000, e.uid);
  assert.equal((await one(e.uid, after)).outcome, 'accepted');
});

test('detection immediately before, at and after a transition (with the clock tolerance)', async () => {
  const e = await emp({});
  const cut = NOW - 3 * DAY;
  await setChain(e.uid, [[true, NOW - 30 * DAY], [false, cut], [true, NOW - DAY]]);
  const res = async (ms: number) => one(e.uid, at(ms, e.uid));
  assert.equal((await res(cut - TOL - MIN)).code, 'ACCEPTED');
  const near = await res(cut - MIN);
  assert.deepEqual([near.outcome, near.code], ['accepted', 'ACCEPTED_FLAGGED']);
  assert.ok(near.flags?.includes('ELIGIBILITY_TRANSITION_NEARBY'));
  const exact = await res(cut);
  assert.ok(exact.flags?.includes('ELIGIBILITY_TRANSITION_NEARBY'));
  const justAfter = await res(cut + MIN);
  assert.equal(justAfter.outcome, 'accepted');
  assert.ok(justAfter.flags?.includes('ELIGIBILITY_TRANSITION_NEARBY'));
  assert.equal((await res(cut + TOL + MIN)).code, 'EMPLOYEE_INELIGIBLE_AT_DETECTION');
});

test('unknown pre-history period: accepted but flagged for review; verified period after the baseline is clean', async () => {
  const e = await emp({});
  await setChain(e.uid, [[true, NOW - 2 * DAY]], 'BASELINE');
  const old = at(NOW - 5 * DAY, e.uid);
  const r = await one(e.uid, old);
  assert.deepEqual([r.outcome, r.code], ['accepted', 'ACCEPTED_FLAGGED']);
  assert.ok(r.flags?.includes('UNVERIFIED_EMPLOYEE_ELIGIBILITY'));
  assert.equal((await stored(old.id))!.validationStatus, 'FLAGGED');
  const fresh = at(NOW - 6 * 3_600_000, e.uid);
  assert.equal((await one(e.uid, fresh)).code, 'ACCEPTED');
});

test('missing or inconsistent history fails safely: retryable, never accepted or rejected on a guess', async () => {
  const none = await emp({ history: 'none' });
  const ev = at(NOW - MIN, none.uid);
  const r = await one(none.uid, ev);
  assert.deepEqual([r.outcome, r.code], ['retryable', 'ELIGIBILITY_HISTORY_UNAVAILABLE']);
  assert.equal(await stored(ev.id), undefined);

  const bad = await emp({});
  await setChain(bad.uid, [[true, NOW - 30 * DAY], [false, NOW - 3 * DAY], [true, NOW - DAY]]);
  await headRef(db, bad.uid).collection('transitions').doc(transitionId(2)).delete(); // a gap
  const r2 = await one(bad.uid, at(NOW - MIN, bad.uid));
  assert.deepEqual([r2.outcome, r2.code], ['retryable', 'ELIGIBILITY_HISTORY_INCONSISTENT']);

  const disagree = await emp({});
  await headRef(db, disagree.uid).update({ currentIsActive: false }); // head says inactive, profile says active
  assert.equal((await one(disagree.uid, at(NOW - MIN, disagree.uid))).code, 'ELIGIBILITY_HISTORY_INCONSISTENT');
});

test('an identical retry of a committed event keeps its original acknowledgement, even if history later appears, changes or the clock moves on', async () => {
  const e = await emp({});
  const ev = at(NOW - MIN, e.uid);
  const first = await one(e.uid, ev);
  assert.equal(first.outcome, 'accepted');
  const original = await stored(ev.id);
  // History disappears, then is re-initialized as a BASELINE that postdates the event, then the event is far too old: still alreadyAccepted.
  await db.recursiveDelete(headRef(db, e.uid));
  const gone = await one(e.uid, ev);
  assert.deepEqual([gone.outcome, gone.ackedAtMs], ['alreadyAccepted', first.ackedAtMs]);
  await setChain(e.uid, [[true, NOW + 1000]], 'BASELINE');
  assert.equal((await one(e.uid, ev)).outcome, 'alreadyAccepted');
  const farFuture = await one(e.uid, ev, NOW + 500 * DAY);
  assert.deepEqual([farFuture.outcome, farFuture.ackedAtMs], ['alreadyAccepted', first.ackedAtMs]);
  assert.deepEqual(await stored(ev.id), original, 'stored content untouched');
  // Different content under the same id still conflicts; ownership is still enforced.
  assert.equal((await one(e.uid, { ...ev, latitude: 18.6 })).code, 'EVENT_CONTENT_CONFLICT');
});

test('eligibility is per employee: another employee’s inactive period does not affect the caller, and identities stay enforced', async () => {
  const a = await emp({});
  const b = await emp({});
  await setChain(b.uid, [[true, NOW - 30 * DAY], [false, NOW - 3 * DAY], [true, NOW - DAY]]);
  const evA = at(NOW - 2 * DAY, a.uid);
  assert.equal((await one(a.uid, evA)).outcome, 'accepted');
  assert.equal((await one(b.uid, at(NOW - 2 * DAY, b.uid))).code, 'EMPLOYEE_INELIGIBLE_AT_DETECTION');
  assert.equal((await one(a.uid, at(NOW - MIN, b.uid))).code, 'EMPLOYEE_MISMATCH');
});

test('a currently inactive employee is still blocked at the request level (existing authorization policy)', async () => {
  const e = await emp({ isActive: false });
  assert.equal(await reasonOf(requireActiveEmployee(db, e.uid)), 'inactive');
});

test('office history compatibility: eligibility and stale-office flags combine', async () => {
  const e = await emp({});
  await setChain(e.uid, [[true, NOW - 2 * DAY]], 'BASELINE');
  // Detected 4 days ago under office v1, which was replaced 5 days ago (the device was offline): STALE_OFFICE_VERSION + UNVERIFIED eligibility.
  const r = await one(e.uid, at(NOW - 4 * DAY, e.uid, { officeConfigVersion: 1 }));
  assert.equal(r.outcome, 'accepted');
  assert.ok(r.flags?.includes('UNVERIFIED_EMPLOYEE_ELIGIBILITY'));
  assert.ok(r.flags?.includes('STALE_OFFICE_VERSION'));
});

test('the request size limit counts UTF-8 BYTES, not characters', async () => {
  const e = await emp({});
  const wide = (n: number) => ({ ...eventPayload(e.uid), note: '€'.repeat(n) }); // 3 bytes per character
  // 3 events × 30 000 chars = 90 000 chars (< 131 072) but 270 000+ bytes (> 131 072).
  assert.equal(await reasonOf(submit(e.uid, [wide(30000), wide(30000), wide(30000)])), 'request_too_large');
  // The same number of ASCII characters is within the limit (the events themselves are then rejected as malformed).
  const ascii = (n: number) => ({ ...eventPayload(e.uid), note: 'a'.repeat(n) });
  const res = await submit(e.uid, [ascii(30000), ascii(30000), ascii(30000)]);
  assert.deepEqual(res.results.map((r) => r.code), ['UNEXPECTED_FIELD', 'UNEXPECTED_FIELD', 'UNEXPECTED_FIELD']);
});

// ------------------------------------------------------------------ real callables (Functions emulator over HTTP)

test('callables: create + deactivate + reactivate through the real functions maintain a consistent history', async () => {
  const admin = await makeUser('admin');
  const token = await idToken(admin.email);
  const input = createInput();
  const created = await callFn('createEmployee', input, token);
  assert.equal(created.status, 200, created.raw);
  const uid = created.data.employee.uid as string;
  await trackCreated(uid, input.requestId, String(input.employeeId).toUpperCase());
  assert.equal((await chain(uid)).head.currentVersion, 1);
  assert.equal((await callFn('setEmployeeActive', { uid, isActive: false }, token)).status, 200);
  assert.equal((await callFn('setEmployeeActive', { uid, isActive: false }, token)).status, 200);
  assert.equal((await callFn('setEmployeeActive', { uid, isActive: true }, token)).status, 200);
  const c = await chain(uid);
  assert.deepEqual(c.transitions.map((x) => x.isActive), [true, false, true]);
  const rows = await transitions(uid);
  assert.deepEqual(rows.map((r) => r.changedBy), [admin.uid, admin.uid, admin.uid]);
  void randomUUID;
});
