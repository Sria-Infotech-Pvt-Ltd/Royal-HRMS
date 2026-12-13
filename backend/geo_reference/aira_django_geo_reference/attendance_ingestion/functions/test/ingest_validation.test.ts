import test from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { checkLocation } from '../src/attendance/ingest_service';
import { slackMeters } from '../src/attendance/ingest_policy';
import { canonicalHash, distanceMeters, parseEvent, safeEventId } from '../src/attendance/ingest_validation';

const base = () => ({
  id: randomUUID(), employeeUid: 'uid-1', projectId: 'demo-geo-attendance', environment: 'emulator', officeId: 'main',
  officeConfigVersion: 1, registrationGeneration: 3, type: 'CHECK_IN', detectedAtMs: Date.now() - 1000,
  source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', latitude: 18.5, longitude: 73.8, accuracyMeters: 10, attempt: 2,
});
const code = (over: Record<string, unknown>) => {
  const r = parseEvent({ ...base(), ...over });
  return r.ok ? 'ok' : r.code;
};

test('a valid event parses and optional fields may be absent (nothing is fabricated)', () => {
  assert.equal(code({}), 'ok');
  const e = { ...base() } as Record<string, unknown>;
  delete e.latitude; delete e.longitude; delete e.accuracyMeters; delete e.attempt;
  const r = parseEvent(e);
  assert.ok(r.ok);
  assert.deepEqual([r.event.latitude, r.event.longitude, r.event.accuracyMeters], [null, null, null]);
  assert.equal(code({ latitude: null, longitude: null, accuracyMeters: null }), 'ok');
});

test('enum values are exactly the native contract; unsupported ones are rejected', () => {
  assert.equal(code({ type: 'CHECK_SIDEWAYS' }), 'INVALID_EVENT_TYPE');
  assert.equal(code({ source: 'MANUAL' }), 'INVALID_SOURCE');
  assert.equal(code({ classification: 'GUESS' }), 'INVALID_CLASSIFICATION');
  assert.equal(code({ type: 'check_in' }), 'INVALID_EVENT_TYPE');
});

test('debug, lab and legacy material is rejected', () => {
  assert.equal(code({ source: 'INJECTED_TEST' }), 'DEBUG_EVENT');
  assert.equal(code({ classification: 'INJECTED_TEST' }), 'DEBUG_EVENT');
  assert.equal(code({ monitoringMode: 'LAB' }), 'UNSUPPORTED_MONITORING_MODE');
  assert.equal(code({ monitoringMode: 'LEGACY' }), 'UNSUPPORTED_MONITORING_MODE');
  assert.equal(code({ monitoringMode: 'EMPLOYEE' }), 'ok');
});

test('only combinations the native layer can produce are accepted; initial presence is never a boundary or a checkout', () => {
  assert.equal(code({ source: 'INITIAL_LOCATION_CHECK', classification: 'INITIAL_PRESENCE' }), 'ok');
  assert.equal(code({ source: 'INITIAL_LOCATION_CHECK', classification: 'INITIAL_PRESENCE', type: 'CHECK_OUT' }), 'INVALID_CLASSIFICATION_COMBINATION');
  assert.equal(code({ source: 'INITIAL_LOCATION_CHECK', classification: 'BOUNDARY_TRANSITION' }), 'INVALID_CLASSIFICATION_COMBINATION');
  assert.equal(code({ source: 'GEOFENCE_TRANSITION', classification: 'INITIAL_PRESENCE' }), 'INVALID_CLASSIFICATION_COMBINATION');
  assert.equal(code({ source: 'BOOT_RECONCILIATION', classification: 'RECONCILIATION', type: 'CHECK_OUT' }), 'ok');
  assert.equal(code({ source: 'BOOT_RECONCILIATION', classification: 'BOUNDARY_TRANSITION' }), 'INVALID_CLASSIFICATION_COMBINATION');
});

test('identifiers: uuid v4 only, single office, positive version', () => {
  for (const id of ['not-a-uuid', '', 'A'.repeat(36), randomUUID().toUpperCase(), '123e4567-e89b-12d3-a456-426614174000']) assert.equal(code({ id }), 'INVALID_EVENT_ID', id);
  assert.equal(code({ officeId: 'second' }), 'UNKNOWN_OFFICE');
  for (const v of [0, -1, 1.5, '1', null]) assert.equal(code({ officeConfigVersion: v }), 'INVALID_OFFICE_VERSION');
  assert.equal(code({ registrationGeneration: -1 }), 'INVALID_REGISTRATION_GENERATION');
  assert.equal(code({ environment: 'staging' }), 'INVALID_ENVIRONMENT');
});

test('timestamps must be positive integers', () => {
  for (const t of [0, -5, 1.5, '1700000000000', null, NaN]) assert.equal(code({ detectedAtMs: t }), 'INVALID_TIMESTAMP', String(t));
});

test('coordinates come as a valid pair or not at all; NaN/infinity/out-of-range are rejected', () => {
  assert.equal(code({ latitude: 18.5, longitude: undefined }), 'INCOMPLETE_COORDINATES');
  assert.equal(code({ latitude: undefined, longitude: 73.8 }), 'INCOMPLETE_COORDINATES');
  for (const bad of [{ latitude: 91 }, { latitude: -91 }, { longitude: 181 }, { longitude: -181 }, { latitude: NaN }, { longitude: Infinity }, { latitude: '18.5' }]) {
    assert.equal(code(bad), 'INVALID_COORDINATES', JSON.stringify(bad));
  }
  assert.equal(code({ latitude: 90, longitude: -180 }), 'ok');
  for (const a of [-1, NaN, Infinity, 10_001, '5']) assert.equal(code({ accuracyMeters: a }), 'INVALID_ACCURACY', String(a));
  assert.equal(code({ accuracyMeters: 0 }), 'ok');
});

test('unexpected fields and non-objects are rejected', () => {
  assert.equal(code({ role: 'admin' }), 'UNEXPECTED_FIELD');
  assert.equal(code({ receivedAt: 1 }), 'UNEXPECTED_FIELD');
  assert.equal(code({ validationStatus: 'ACCEPTED' }), 'UNEXPECTED_FIELD');
  for (const v of [null, 'x', 5, [], undefined]) assert.equal((parseEvent(v) as { code: string }).code, 'INVALID_EVENT');
});

test('safeEventId only returns a well-formed uuid', () => {
  const id = randomUUID();
  assert.equal(safeEventId({ id }), id);
  assert.equal(safeEventId({ id: 'x' }), null);
  assert.equal(safeEventId(null), null);
});

test('canonical hash: identity covers immutable content, ignores attempt/routing, treats absent optionals as null', () => {
  const a = parseEvent(base());
  assert.ok(a.ok);
  const h = canonicalHash(a.event);
  const again = parseEvent({ ...base(), id: a.event.id, detectedAtMs: a.event.detectedAtMs });
  assert.ok(again.ok);
  assert.equal(canonicalHash(again.event), h);
  const retry = parseEvent({ ...base(), id: a.event.id, detectedAtMs: a.event.detectedAtMs, attempt: 9 });
  assert.ok(retry.ok);
  assert.equal(canonicalHash(retry.event), h, 'attempt is not content');
  const noCoords = parseEvent({ ...base(), id: a.event.id, detectedAtMs: a.event.detectedAtMs, latitude: null, longitude: null });
  assert.ok(noCoords.ok);
  assert.notEqual(canonicalHash(noCoords.event), h);
  for (const change of [{ type: 'CHECK_OUT' }, { officeConfigVersion: 2 }, { latitude: 18.5001 }, { accuracyMeters: 11 }, { registrationGeneration: 4 }, { detectedAtMs: a.event.detectedAtMs + 1 }, { source: 'BOOT_RECONCILIATION', classification: 'RECONCILIATION' }]) {
    const c = parseEvent({ ...base(), id: a.event.id, detectedAtMs: a.event.detectedAtMs, ...change });
    assert.ok(c.ok);
    assert.notEqual(canonicalHash(c.event), h, JSON.stringify(change));
  }
});

test('haversine distance is correct for a known pair', () => {
  assert.ok(Math.abs(distanceMeters(18.5204, 73.8567, 18.5204, 73.8567)) < 0.001);
  assert.ok(Math.abs(distanceMeters(18.5, 73.8, 18.6, 73.8) - 11_119) < 60);
});

// ---- location evidence ----
const office = { latitude: 18.5204, longitude: 73.8567, radiusMeters: 150, isActive: true, effectiveFromMs: 0, validToMs: null };
const at = (metersNorth: number) => 18.5204 + metersNorth / 111_195;
const ev = (over: Record<string, unknown>) => {
  const r = parseEvent({ ...base(), ...over });
  assert.ok(r.ok, JSON.stringify(r));
  return r.event;
};

test('no coordinates: not rejected, just not checked', () => {
  assert.deepEqual(checkLocation(ev({ latitude: null, longitude: null }), office), { check: 'NOT_AVAILABLE', flags: [] });
});

test('no historical office to compare with: not checked', () => {
  assert.deepEqual(checkLocation(ev({}), null), { check: 'NOT_CHECKED', flags: [] });
});

test('a boundary ENTER is consistent at, slightly outside and inside the edge; only far outside is suspicious', () => {
  const enter = (m: number, acc = 10) => checkLocation(ev({ latitude: at(m), longitude: 73.8567, accuracyMeters: acc }), office);
  for (const m of [0, 100, 150, 180, 240]) assert.equal(enter(m).check, 'CONSISTENT', `${m} m`);
  assert.equal(slackMeters(150), 100);
  assert.deepEqual(enter(500), { check: 'INCONSISTENT', flags: ['LOCATION_INCONSISTENT'] });
  assert.equal(enter(300, 100).check, 'CONSISTENT', 'reported accuracy widens the allowance');
});

test('initial presence must have been (nearly) inside', () => {
  const init = (m: number) => checkLocation(ev({ source: 'INITIAL_LOCATION_CHECK', classification: 'INITIAL_PRESENCE', latitude: at(m), longitude: 73.8567, accuracyMeters: 5 }), office);
  assert.equal(init(100).check, 'CONSISTENT');
  assert.equal(init(170).check, 'CONSISTENT');
  assert.equal(init(300).check, 'INCONSISTENT');
});

test('a boundary EXIT is suspicious only when reported deep inside the circle', () => {
  const exit = (m: number, acc = 10) => checkLocation(ev({ type: 'CHECK_OUT', latitude: at(m), longitude: 73.8567, accuracyMeters: acc }), office);
  for (const m of [150, 200, 400, 60]) assert.equal(exit(m).check, 'CONSISTENT', `${m} m`);
  assert.equal(exit(0).check, 'INCONSISTENT');
  assert.equal(exit(0, 300).check, 'CONSISTENT', 'an uncertainty of 300 m could still be outside the edge');
  assert.equal(exit(0, 600).check, 'UNRELIABLE', 'very poor accuracy says nothing');
});

test('low accuracy is flagged unreliable instead of judged', () => {
  assert.deepEqual(checkLocation(ev({ latitude: at(5000), longitude: 73.8567, accuracyMeters: 800 }), office), { check: 'UNRELIABLE', flags: ['LOW_ACCURACY'] });
});

test('the slack scales with a large radius', () => {
  assert.equal(slackMeters(1000), 250);
  assert.equal(slackMeters(50), 100);
});
