import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { Timestamp } from 'firebase-admin/firestore';
import { requireActiveEmployee } from '../src/core/authorization';
import { AppError } from '../src/core/errors';
import { ingestAttendanceEvents, type EventResult } from '../src/attendance/ingest_service';
import { saveOffice } from '../src/office/office_service';
import { MAX_BATCH_EVENTS } from '../src/attendance/ingest_policy';
import { cleanupOwned, db, deps, eventPayload, makeUser, officeInput, resetOfficeState, uniq } from './support';

const DAY = 24 * 3_600_000;
const NOW = Date.now();
const clock = (t = NOW) => ({ now: () => new Date(t) });

after(async () => {
  await cleanupOwned();
  await resetOfficeState();
});

/** Office v1 (150 m) effective 10 days ago, replaced by v2 (300 m) 5 days ago. v3 deactivates it 1 day ago. */
async function seedOffice(versions = 2) {
  await resetOfficeState();
  await saveOffice(deps(clock(NOW - 10 * DAY)), 'adminA', officeInput());
  if (versions >= 2) await saveOffice(deps(clock(NOW - 5 * DAY)), 'adminA', officeInput({ radiusMeters: 300, expectedVersion: 1 }));
  if (versions >= 3) await saveOffice(deps(clock(NOW - 1 * DAY)), 'adminA', officeInput({ radiusMeters: 300, isActive: false, expectedVersion: 2 }));
}
beforeEach(() => seedOffice(2));

async function employee() {
  const u = await makeUser('employee', { createdAt: new Date(NOW - 30 * DAY) });
  return u;
}
async function submit(uid: string, events: unknown[], at = NOW) {
  const caller = await requireActiveEmployee(db, uid);
  return ingestAttendanceEvents(deps(clock(at)), caller, { schemaVersion: 1, events });
}
const one = async (uid: string, ev: unknown, at = NOW): Promise<EventResult> => (await submit(uid, [ev], at)).results[0];
const stored = async (id: string) => (await db.doc(`attendance_events/${id}`).get()).data();
const reason = async (p: Promise<unknown>) => { try { await p; return 'no-error'; } catch (e) { return e instanceof AppError ? e.reason : `non-app:${(e as Error).message}`; } };

// ----------------------------------------------------------- authorization (request level)

test('only an active employee with a profile may ingest', async () => {
  const emp = await employee();
  assert.equal((await requireActiveEmployee(db, emp.uid)).uid, emp.uid);
  assert.equal(await reason(requireActiveEmployee(db, undefined)), 'unauthenticated');
  const admin = await makeUser('admin');
  const inactive = await makeUser('employee', { isActive: false });
  const noProfile = await makeUser('employee', { withProfile: false });
  const badRole = await makeUser('superuser');
  assert.equal(await reason(requireActiveEmployee(db, admin.uid)), 'not_employee');
  assert.equal(await reason(requireActiveEmployee(db, inactive.uid)), 'inactive');
  assert.equal(await reason(requireActiveEmployee(db, noProfile.uid)), 'no_profile');
  assert.equal(await reason(requireActiveEmployee(db, badRole.uid)), 'not_employee');
  assert.equal(await reason(requireActiveEmployee(db, 'no-such-user')), 'no_profile');
});

// ----------------------------------------------------------- acceptance and storage

test('a valid event is accepted and stored with the existing contract, server-controlled receivedAt and validation metadata', async () => {
  const emp = await employee();
  const ev = eventPayload(emp.uid, {}, NOW);
  const r = await one(emp.uid, ev);
  assert.deepEqual([r.outcome, r.code, r.eventId], ['accepted', 'ACCEPTED', ev.id]);
  const d = (await stored(ev.id))!;
  assert.deepEqual(
    [d.employeeUid, d.officeId, d.officeConfigVersion, d.eventType, d.source, d.classification, d.validationStatus],
    [emp.uid, 'main', 2, 'CHECK_IN', 'GEOFENCE_TRANSITION', 'BOUNDARY_TRANSITION', 'ACCEPTED'],
  );
  assert.equal((d.detectedAt as Timestamp).toMillis(), ev.detectedAtMs, 'the detection time is never rewritten');
  assert.equal((d.receivedAt as Timestamp).toMillis(), NOW, 'receivedAt is the server clock');
  assert.equal(r.ackedAtMs, NOW);
  assert.deepEqual([d.latitude, d.longitude, d.accuracyMeters], [ev.latitude, ev.longitude, ev.accuracyMeters]);
  assert.deepEqual([d.validationFlags, d.locationCheck, d.registrationGeneration], [[], 'CONSISTENT', 3]);
  assert.equal(d.attempt, undefined, 'transport bookkeeping is not stored');
});

test('the employee identity is always the authenticated one: a submission for someone else is rejected', async () => {
  const a = await employee();
  const b = await employee();
  const ev = eventPayload(b.uid);
  const r = await one(a.uid, ev);
  assert.deepEqual([r.outcome, r.code], ['rejected', 'EMPLOYEE_MISMATCH']);
  assert.equal(await stored(ev.id), undefined);
  assert.ok(!JSON.stringify(r).includes(b.uid), 'the result never echoes another employee\'s identity');
});

test('environment isolation: project/environment are assertions checked against the trusted runtime', async () => {
  const emp = await employee();
  for (const over of [{ environment: 'production' }, { projectId: 'geo-attendance-c54bd' }, { projectId: 'some-other-project' }]) {
    const ev = eventPayload(emp.uid, over);
    assert.deepEqual((await one(emp.uid, ev)).code, 'ENVIRONMENT_MISMATCH', JSON.stringify(over));
    assert.equal(await stored(ev.id), undefined);
  }
  // A production-looking backend refuses emulator events and vice versa (runtime identity injected).
  const caller = await requireActiveEmployee(db, emp.uid);
  const prod = await ingestAttendanceEvents(deps({ ...clock(), projectId: 'geo-attendance-c54bd' }), caller, { schemaVersion: 1, events: [eventPayload(emp.uid)] });
  assert.equal(prod.results[0].code, 'ENVIRONMENT_MISMATCH', 'emulator events cannot be accepted by a production backend');
});

// ----------------------------------------------------------- historical office validation

test('events are validated against the office version captured at detection, not the latest office', async () => {
  const emp = await employee();
  // v1 (150 m) was in force until 5 days ago; the device was still on v1 at detection.
  const underV1 = eventPayload(emp.uid, { officeConfigVersion: 1, detectedAtMs: NOW - 7 * DAY, latitude: 18.5204 + 200 / 111_195, longitude: 73.8567, accuracyMeters: 5 });
  const r1 = await one(emp.uid, underV1);
  assert.equal(r1.outcome, 'accepted');
  // 200 m away is inside v2's 300 m radius but outside v1's 150 m: a boundary ENTER at 200 m is still consistent (slack), so use an exit test too.
  const exitDeepInV2 = eventPayload(emp.uid, { type: 'CHECK_OUT', officeConfigVersion: 2, detectedAtMs: NOW - 3 * DAY, latitude: 18.5204 + 120 / 111_195, longitude: 73.8567, accuracyMeters: 5 });
  assert.deepEqual([(await one(emp.uid, exitDeepInV2)).flags], [['LATE_DELIVERY', 'LOCATION_INCONSISTENT']], 'inside the v2 circle (300 m) an exit is inconsistent');
  const sameExitUnderV1 = eventPayload(emp.uid, { type: 'CHECK_OUT', officeConfigVersion: 1, detectedAtMs: NOW - 7 * DAY, latitude: 18.5204 + 120 / 111_195, longitude: 73.8567, accuracyMeters: 5 });
  const r3 = await one(emp.uid, sameExitUnderV1);
  assert.equal(r3.outcome, 'accepted');
  assert.ok(!(r3.flags ?? []).includes('LOCATION_INCONSISTENT'), 'the same point is plausible for the 150 m version that was in force');
});

test('a delayed event after an office update is accepted and flagged when detected after its version was replaced', async () => {
  const emp = await employee();
  const during = eventPayload(emp.uid, { officeConfigVersion: 1, detectedAtMs: NOW - 6 * DAY });
  const after = eventPayload(emp.uid, { officeConfigVersion: 1, detectedAtMs: NOW - 4 * DAY }); // device offline, still on v1
  const [a, b] = (await submit(emp.uid, [during, after])).results;
  assert.deepEqual([a.outcome, a.flags], ['accepted', ['LATE_DELIVERY']]);
  assert.equal((await stored(during.id))!.validationStatus, 'ACCEPTED', 'late delivery alone is informational');
  assert.deepEqual([b.outcome, b.flags], ['accepted', ['LATE_DELIVERY', 'STALE_OFFICE_VERSION']]);
  assert.equal((await stored(after.id))!.validationStatus, 'FLAGGED');
  assert.equal((await stored(after.id))!.officeConfigVersion, 1, 'the office version is never silently rewritten');
});

test('unknown (never existing) and unverifiable office versions have explicit outcomes', async () => {
  const emp = await employee();
  const future = await one(emp.uid, eventPayload(emp.uid, { officeConfigVersion: 9 }));
  assert.deepEqual([future.outcome, future.code], ['rejected', 'UNKNOWN_OFFICE_VERSION']);
  // Pre-history version: pretend the first recorded version is 2 (earlier ones were never recorded).
  await db.doc('office_history_meta/main').update({ firstKnownVersion: 2 });
  await db.doc('office_history/main_v1').delete();
  const old = eventPayload(emp.uid, { officeConfigVersion: 1, detectedAtMs: NOW - 7 * DAY });
  const r = await one(emp.uid, old);
  assert.deepEqual([r.outcome, r.code, r.flags], ['accepted', 'ACCEPTED_FLAGGED', ['LATE_DELIVERY', 'UNVERIFIED_OFFICE_VERSION']]);
  assert.equal((await stored(old.id))!.locationCheck, 'NOT_CHECKED');
});

test('without any initialized history the outcome is retryable (nothing is rejected or accepted blindly)', async () => {
  const emp = await employee();
  await resetOfficeState();
  const r = await one(emp.uid, eventPayload(emp.uid));
  assert.deepEqual([r.outcome, r.code], ['retryable', 'OFFICE_HISTORY_UNAVAILABLE']);
});

test('an event referring to an office version that was inactive is rejected', async () => {
  await seedOffice(3);
  const emp = await employee();
  const r = await one(emp.uid, eventPayload(emp.uid, { officeConfigVersion: 3, detectedAtMs: NOW - 0.5 * DAY }));
  assert.deepEqual([r.outcome, r.code], ['rejected', 'OFFICE_INACTIVE_AT_DETECTION']);
  // Deactivated AFTER detection is fine: the event refers to the active v2.
  const ok = await one(emp.uid, eventPayload(emp.uid, { officeConfigVersion: 2, detectedAtMs: NOW - 2 * DAY }));
  assert.equal(ok.outcome, 'accepted');
});

test('an event that predates its office version becoming effective is rejected', async () => {
  const emp = await employee();
  const r = await one(emp.uid, eventPayload(emp.uid, { officeConfigVersion: 2, detectedAtMs: NOW - 5 * DAY - 3_600_000 }));
  assert.deepEqual([r.outcome, r.code], ['rejected', 'BEFORE_OFFICE_VERSION_EFFECTIVE']);
});

// ----------------------------------------------------------- timestamp policy

test('timestamp policy: future, invalid, ordinary skew, legitimate delay, too old, before the account existed', async () => {
  const emp = await employee();
  const code = async (over: Record<string, unknown>) => { const r = await one(emp.uid, eventPayload(emp.uid, over)); return `${r.outcome}:${r.code}:${(r.flags ?? []).join('+')}`; };
  assert.equal(await code({ detectedAtMs: NOW + 30_000 }), 'accepted:ACCEPTED:', 'a few seconds ahead is ordinary skew');
  assert.equal(await code({ detectedAtMs: NOW + 5 * 60_000 }), 'accepted:ACCEPTED_FLAGGED:CLOCK_AHEAD');
  assert.equal(await code({ detectedAtMs: NOW + 11 * 60_000 }), 'rejected:FUTURE_TIMESTAMP:');
  assert.equal(await code({ detectedAtMs: NOW + 3 * DAY }), 'rejected:FUTURE_TIMESTAMP:');
  assert.equal(await code({ detectedAtMs: 1000 }), 'rejected:INVALID_TIMESTAMP:');
  assert.equal(await code({ detectedAtMs: Date.UTC(2020, 0, 1) }), 'rejected:INVALID_TIMESTAMP:');
  assert.equal(await code({ detectedAtMs: NOW - 3 * DAY }), 'accepted:ACCEPTED:LATE_DELIVERY', 'a delayed offline event is not rejected for arriving late');
  assert.equal(await code({ detectedAtMs: NOW - 9 * DAY }), 'rejected:BEFORE_OFFICE_VERSION_EFFECTIVE:', 'version 2 did not exist yet');
  assert.equal(await code({ detectedAtMs: NOW - 500 * DAY }), 'rejected:TOO_OLD:');
  assert.equal(await code({ detectedAtMs: NOW - 40 * DAY }), 'rejected:BEFORE_EMPLOYEE_CREATED:', 'no attendance can predate the account');
});

// ----------------------------------------------------------- location

test('coordinates are optional; invalid ones are rejected; suspicious ones are accepted but flagged', async () => {
  const emp = await employee();
  const none = eventPayload(emp.uid, { latitude: null, longitude: null, accuracyMeters: null });
  const r0 = await one(emp.uid, none);
  assert.deepEqual([r0.outcome, r0.code], ['accepted', 'ACCEPTED']);
  assert.deepEqual([(await stored(none.id))!.latitude, (await stored(none.id))!.locationCheck], [null, 'NOT_AVAILABLE']);
  assert.equal((await one(emp.uid, eventPayload(emp.uid, { latitude: 95 }))).code, 'INVALID_COORDINATES');
  assert.equal((await one(emp.uid, eventPayload(emp.uid, { longitude: null }))).code, 'INCOMPLETE_COORDINATES');
  const far = eventPayload(emp.uid, { latitude: 28.6, longitude: 77.2, accuracyMeters: 8 }); // Delhi: nowhere near the office
  const r = await one(emp.uid, far);
  assert.deepEqual([r.outcome, r.code, r.flags], ['accepted', 'ACCEPTED_FLAGGED', ['LOCATION_INCONSISTENT']]);
  assert.equal((await stored(far.id))!.validationStatus, 'FLAGGED');
  assert.equal((await stored(far.id))!.latitude, 28.6, 'the claimed coordinates are preserved as evidence, not corrected');
});

// ----------------------------------------------------------- classification

test('debug, lab, legacy and malformed material is rejected; initial presence keeps its own classification', async () => {
  const emp = await employee();
  const code = async (over: Record<string, unknown>) => (await one(emp.uid, eventPayload(emp.uid, over))).code;
  assert.equal(await code({ source: 'INJECTED_TEST', classification: 'INJECTED_TEST' }), 'DEBUG_EVENT');
  assert.equal(await code({ monitoringMode: 'LAB' }), 'UNSUPPORTED_MONITORING_MODE');
  assert.equal(await code({ monitoringMode: 'LEGACY' }), 'UNSUPPORTED_MONITORING_MODE');
  assert.equal(await code({ type: 'CHECK_MAYBE' }), 'INVALID_EVENT_TYPE');
  assert.equal(await code({ source: 'INITIAL_LOCATION_CHECK', classification: 'BOUNDARY_TRANSITION' }), 'INVALID_CLASSIFICATION_COMBINATION');
  const initial = eventPayload(emp.uid, { source: 'INITIAL_LOCATION_CHECK', classification: 'INITIAL_PRESENCE' });
  assert.equal((await one(emp.uid, initial)).outcome, 'accepted');
  const d = (await stored(initial.id))!;
  assert.deepEqual([d.source, d.classification, d.eventType], ['INITIAL_LOCATION_CHECK', 'INITIAL_PRESENCE', 'CHECK_IN']);
  const reconcile = eventPayload(emp.uid, { source: 'BOOT_RECONCILIATION', classification: 'RECONCILIATION', type: 'CHECK_OUT' });
  assert.equal((await one(emp.uid, reconcile)).outcome, 'accepted');
});

// ----------------------------------------------------------- batches

test('a mixed batch: every event gets exactly one result and bad events do not block good ones', async () => {
  const emp = await employee();
  const good1 = eventPayload(emp.uid);
  const good2 = eventPayload(emp.uid, { type: 'CHECK_OUT', latitude: at500(), longitude: 73.8567 });
  const bad = { ...eventPayload(emp.uid), source: 'NOPE' };
  const garbage = 'not an object';
  const res = await submit(emp.uid, [good1, bad, garbage, good2]);
  assert.equal(res.schemaVersion, 1);
  assert.deepEqual(res.results.map((r) => [r.index, r.outcome]), [[0, 'accepted'], [1, 'rejected'], [2, 'rejected'], [3, 'accepted']]);
  assert.deepEqual(res.results.map((r) => r.eventId), [good1.id, bad.id, null, good2.id]);
  assert.equal(res.results[1].code, 'INVALID_SOURCE');
  assert.equal(res.results[2].code, 'INVALID_EVENT');
  assert.ok(await stored(good1.id)); assert.ok(await stored(good2.id)); assert.equal(await stored(bad.id), undefined);
});
const at500 = () => 18.5204 + 500 / 111_195;

test('request-level limits: empty, oversized batch, oversized body, wrong schema, unknown top-level fields', async () => {
  const emp = await employee();
  const caller = await requireActiveEmployee(db, emp.uid);
  const call = (data: unknown) => reason(ingestAttendanceEvents(deps(clock()), caller, data));
  assert.equal(await call({ schemaVersion: 1, events: [] }), 'invalid_request');
  assert.equal(await call({ schemaVersion: 2, events: [eventPayload(emp.uid)] }), 'unsupported_schema_version');
  assert.equal(await call({ schemaVersion: 1, events: [eventPayload(emp.uid)], employeeUid: 'x' }), 'unexpected_field');
  assert.equal(await call(null), 'invalid_request');
  assert.equal(await call({ schemaVersion: 1, events: Array.from({ length: MAX_BATCH_EVENTS + 1 }, () => eventPayload(emp.uid)) }), 'batch_too_large');
  assert.equal(await call({ schemaVersion: 1, events: [{ ...eventPayload(emp.uid), junk: 'x'.repeat(200_000) }] }), 'request_too_large');
  assert.equal((await submit(emp.uid, Array.from({ length: MAX_BATCH_EVENTS }, () => eventPayload(emp.uid)))).results.filter((r) => r.outcome === 'accepted').length, MAX_BATCH_EVENTS);
});

test('the same id twice in one request: identical content mirrors the first result, different content conflicts', async () => {
  const emp = await employee();
  const ev = eventPayload(emp.uid);
  const conflicting = { ...ev, type: 'CHECK_OUT' };
  const res = await submit(emp.uid, [ev, { ...ev }, conflicting]);
  assert.deepEqual(res.results.map((r) => [r.outcome, r.code]), [['accepted', 'ACCEPTED'], ['alreadyAccepted', 'DUPLICATE_IN_REQUEST'], ['rejected', 'EVENT_CONTENT_CONFLICT']]);
  assert.equal((await db.collection('attendance_events').where('employeeUid', '==', emp.uid).get()).size, 1);
  assert.equal((await stored(ev.id))!.eventType, 'CHECK_IN');
});

// ----------------------------------------------------------- idempotency

test('an identical retry (lost response) is AlreadyAccepted with the ORIGINAL receivedAt and changes nothing', async () => {
  const emp = await employee();
  const ev = eventPayload(emp.uid);
  const first = await one(emp.uid, ev, NOW);
  // "the response was lost": the client retries later with attempt 2, same UUID and payload.
  const retry = await one(emp.uid, { ...ev, attempt: 7 }, NOW + 3_600_000);
  assert.deepEqual([first.outcome, retry.outcome, retry.code], ['accepted', 'alreadyAccepted', 'ALREADY_ACCEPTED']);
  assert.equal(retry.ackedAtMs, NOW, 'the original receivedAt is reported');
  const d = (await stored(ev.id))!;
  assert.equal((d.receivedAt as Timestamp).toMillis(), NOW);
  assert.equal((await db.collection('attendance_events').where('employeeUid', '==', emp.uid).get()).size, 1);
});

test('the same UUID with changed content is rejected and the stored record is untouched', async () => {
  const emp = await employee();
  const ev = eventPayload(emp.uid);
  await one(emp.uid, ev);
  const before = await stored(ev.id);
  for (const change of [{ type: 'CHECK_OUT' }, { detectedAtMs: ev.detectedAtMs + 1 }, { latitude: 18.6 }, { officeConfigVersion: 1 }, { accuracyMeters: 99 }]) {
    const r = await one(emp.uid, { ...ev, ...change });
    assert.deepEqual([r.outcome, r.code], ['rejected', 'EVENT_CONTENT_CONFLICT'], JSON.stringify(change));
  }
  assert.deepEqual(await stored(ev.id), before, 'accepted records are immutable');
});

test('a UUID that belongs to another employee conflicts without disclosing anything', async () => {
  const a = await employee();
  const b = await employee();
  const ev = eventPayload(a.uid);
  await one(a.uid, ev);
  const r = await one(b.uid, { ...ev, employeeUid: b.uid });
  assert.deepEqual([r.outcome, r.code], ['rejected', 'EVENT_ID_CONFLICT']);
  assert.ok(!JSON.stringify(r).includes(a.uid));
  assert.equal((await stored(ev.id))!.employeeUid, a.uid);
});

test('concurrent identical submissions create exactly one document', async () => {
  const emp = await employee();
  const ev = eventPayload(emp.uid);
  const results = await Promise.all(Array.from({ length: 6 }, () => one(emp.uid, ev)));
  assert.equal(results.filter((r) => r.outcome === 'accepted').length, 1);
  assert.equal(results.filter((r) => r.outcome === 'alreadyAccepted').length, 5);
  assert.equal(new Set(results.map((r) => r.ackedAtMs)).size, 1, 'everyone is told the same receivedAt');
  assert.equal((await db.collection('attendance_events').where('employeeUid', '==', emp.uid).get()).size, 1);
});

test('concurrent conflicting submissions create one document; the loser is a conflict', async () => {
  const emp = await employee();
  const ev = eventPayload(emp.uid);
  const results = await Promise.all([ev, { ...ev, type: 'CHECK_OUT' }, { ...ev, latitude: 18.6 }].map((e) => one(emp.uid, e)));
  assert.equal(results.filter((r) => r.outcome === 'accepted').length, 1);
  assert.equal(results.filter((r) => r.code === 'EVENT_CONTENT_CONFLICT').length, 2);
  assert.equal((await db.collection('attendance_events').where('employeeUid', '==', emp.uid).get()).size, 1);
});

// ----------------------------------------------------------- failure injection (MOCK: not a real outage)

test('MOCKED temporary Firestore failure: retryable, nothing stored, and a retry then succeeds', async () => {
  const emp = await employee();
  const caller = await requireActiveEmployee(db, emp.uid);
  const ev = eventPayload(emp.uid);
  const flaky = deps({ ...clock(), failpoint: (s) => { if (s === 'before_store') throw new Error('injected unavailable'); } });
  const r = (await ingestAttendanceEvents(flaky, caller, { schemaVersion: 1, events: [ev] })).results[0];
  assert.deepEqual([r.outcome, r.code], ['retryable', 'BACKEND_UNAVAILABLE']);
  assert.equal(await stored(ev.id), undefined, 'no acknowledgement and no document without a committed write');
  assert.equal((await one(emp.uid, ev)).outcome, 'accepted');
});

test('MOCKED partial failure: only the failing event is retryable', async () => {
  const emp = await employee();
  const caller = await requireActiveEmployee(db, emp.uid);
  const [a, b, c] = [eventPayload(emp.uid), eventPayload(emp.uid), eventPayload(emp.uid)];
  let n = 0;
  const flaky = deps({ ...clock(), failpoint: (s) => { if (s === 'before_store' && ++n === 2) throw new Error('injected'); } });
  const res = (await ingestAttendanceEvents(flaky, caller, { schemaVersion: 1, events: [a, b, c] })).results;
  assert.deepEqual(res.map((r) => r.outcome), ['accepted', 'retryable', 'accepted']);
  assert.equal(await stored(b.id), undefined);
});

// ----------------------------------------------------------- abuse bounds

test('per-employee rate limits answer resource-exhausted and are per employee', async () => {
  const emp = await employee();
  const other = await employee();
  const caller = await requireActiveEmployee(db, emp.uid);
  const ev = () => ({ schemaVersion: 1, events: [eventPayload(emp.uid)] });
  let limited = 'none';
  for (let i = 0; i < 35 && limited === 'none'; i++) {
    const r = await reason(ingestAttendanceEvents(deps(clock()), caller, ev()));
    if (r === 'rate_limited') limited = r;
  }
  assert.equal(limited, 'rate_limited');
  assert.equal((await one(other.uid, eventPayload(other.uid))).outcome, 'accepted', 'another employee is unaffected');
  // The window passes: allowed again.
  assert.equal((await ingestAttendanceEvents(deps(clock(NOW + 6 * 60_000)), caller, ev())).results[0].outcome, 'accepted');
});

test('uniq is unique (test helper sanity)', () => {
  assert.notEqual(uniq(), uniq());
  assert.notEqual(randomUUID(), randomUUID());
});
