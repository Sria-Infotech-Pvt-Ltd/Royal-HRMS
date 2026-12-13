import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash, createPrivateKey, generateKeyPairSync, sign } from 'node:crypto';
import { APP_ID, fingerprintOf, parsePublicKey, signedPayload, verifySignature } from '../src/devices/crypto';
import { assertDeviceAuthorized } from '../src/devices/authorize';
import { assertBatchProof, batchProofMessage, canonicalEvents, doubleBitsHex, parseDeviceProof } from '../src/devices/batch_proof';

const ec = () => generateKeyPairSync('ec', { namedCurve: 'prime256v1' });
const spkiB64 = (k: ReturnType<typeof ec>) => (k.publicKey.export({ format: 'der', type: 'spki' }) as Buffer).toString('base64');
const sig = (k: ReturnType<typeof ec>, payload: string, dsaEncoding: 'der' | 'ieee-p1363' = 'der') =>
  sign('sha256', Buffer.from(payload, 'utf8'), { key: k.privateKey, dsaEncoding }).toString('base64');

test('signed payload is the exact documented UTF-8 string', () => {
  assert.equal(
    signedPayload('auth', 'uid1', 'chal1', 'nonce1', 'ff00', ),
    `geo-attendance-device-auth-v1\nuid1\nchal1\nnonce1\nff00\n${APP_ID}`,
  );
  assert.equal(signedPayload('change', 'u', 'c', 'n', 'f').split('\n')[0], 'geo-attendance-device-change-v1');
  assert.equal(APP_ID, 'com.sriainfotech.geoattendance');
});

test('fingerprint is lowercase hex SHA-256 of the SPKI DER, recomputed from the key', () => {
  const k = ec();
  const parsed = parsePublicKey(spkiB64(k));
  const expected = createHash('sha256').update(k.publicKey.export({ format: 'der', type: 'spki' }) as Buffer).digest('hex');
  assert.equal(parsed.fingerprint, expected);
  assert.match(parsed.fingerprint, /^[0-9a-f]{64}$/);
  assert.equal(fingerprintOf(parsed.spki), expected);
  assert.notEqual(parsePublicKey(spkiB64(ec())).fingerprint, expected, 'two keys never share a fingerprint');
});

test('only EC P-256 SPKI keys are accepted', () => {
  const reject = (v: unknown) => assert.throws(() => parsePublicKey(v), (e: { reason?: string }) => e.reason === 'invalid_public_key', String(v).slice(0, 20));
  const rsa = generateKeyPairSync('rsa', { modulusLength: 2048 });
  reject((rsa.publicKey.export({ format: 'der', type: 'spki' }) as Buffer).toString('base64'));
  const p384 = generateKeyPairSync('ec', { namedCurve: 'secp384r1' });
  reject((p384.publicKey.export({ format: 'der', type: 'spki' }) as Buffer).toString('base64'));
  const ed = generateKeyPairSync('ed25519');
  reject((ed.publicKey.export({ format: 'der', type: 'spki' }) as Buffer).toString('base64'));
  reject('');
  reject('not base64!!');
  reject(12345);
  reject(undefined);
  reject('A'.repeat(300));
  reject(Buffer.from('garbage').toString('base64'));
  const good = Buffer.from(spkiB64(ec()), 'base64');
  reject(Buffer.concat([good, Buffer.from([0, 0, 0])]).toString('base64')); // trailing bytes
});

test('signature verification: valid, wrong payload, wrong key, wrong encoding, garbage', () => {
  const a = ec();
  const b = ec();
  const key = parsePublicKey(spkiB64(a)).key;
  const payload = signedPayload('auth', 'u1', 'c1', 'n1', 'fp');
  assert.equal(verifySignature(key, payload, sig(a, payload)), true);
  assert.equal(verifySignature(key, payload + 'x', sig(a, payload)), false, 'different payload');
  assert.equal(verifySignature(key, signedPayload('auth', 'u2', 'c1', 'n1', 'fp'), sig(a, payload)), false, 'different uid');
  assert.equal(verifySignature(key, signedPayload('change', 'u1', 'c1', 'n1', 'fp'), sig(a, payload)), false, 'different action');
  assert.equal(verifySignature(key, payload, sig(b, payload)), false, 'different key');
  assert.equal(verifySignature(key, payload, sig(a, payload, 'ieee-p1363')), false, 'raw r||s is not DER');
  assert.throws(() => verifySignature(key, payload, ''), (e: { reason?: string }) => e.reason === 'invalid_signature');
  assert.equal(verifySignature(key, payload, Buffer.from('zz').toString('base64')), false);
});

// assertDeviceAuthorized with a fake Firestore (pure decision logic)
function fakeDb(reg: unknown, period?: unknown, marker = reg !== undefined) {
  const snap = (data: unknown, exists = data !== undefined) => ({ exists, get: async () => ({ exists, data: () => data }) });
  return {
    collection: (name: string) => ({
      doc: () => (name === 'device_enforcement' ? snap(marker ? {} : undefined) : { ...snap(reg), collection: () => ({ doc: () => snap(period) }) }),
    }),
  } as never;
}
const active = (fp: string, v: number) => ({ enforced: true, status: 'active', authVersion: v, active: { fingerprint: fp, publicKey: 'pk' } });
const denies = (p: Promise<unknown>) => assert.rejects(p, (e: { code?: string; reason?: string }) => e.code === 'permission-denied' && e.reason === 'DEVICE_NOT_AUTHORIZED');

test('gate: no marker and no registry / enforced=false passes without any claim', async () => {
  assert.deepEqual(await assertDeviceAuthorized(fakeDb(undefined), 'u', undefined), { kind: 'unenforced' });
  assert.deepEqual(await assertDeviceAuthorized(fakeDb({ enforced: false, status: 'active', authVersion: 1 }, undefined, false), 'u', {}), { kind: 'unenforced' });
});

test('gate: enforced requires matching dev, dv and an active registry', async () => {
  const db = fakeDb(active('fpA', 2));
  assert.deepEqual(await assertDeviceAuthorized(db, 'u', { dev: 'fpA', dv: 2 }), { kind: 'authorized', fingerprint: 'fpA', publicKey: 'pk' });
  for (const t of [undefined, {}, { dev: 'fpA' }, { dv: 2 }, { dev: 'fpB', dv: 2 }, { dev: 'fpA', dv: 1 }, { dev: 'fpA', dv: '2' }, { dev: 7, dv: 2 }]) {
    await denies(assertDeviceAuthorized(db, 'u', t as never));
  }
  await denies(assertDeviceAuthorized(fakeDb({ enforced: true, status: 'revoked', authVersion: 3, active: null }), 'u', { dev: 'fpA', dv: 3 }));
});

test('gate fails CLOSED: the marker exists but the registry is missing, malformed, inconsistent or not enforced', async () => {
  const claims = { dev: 'fpA', dv: 2 };
  await denies(assertDeviceAuthorized(fakeDb(undefined, undefined, true), 'u', claims)); // registry deleted
  for (const bad of [
    { ...active('fpA', 2), enforced: false }, { ...active('fpA', 2), active: null }, { ...active('fpA', 2), authVersion: '2' },
    { ...active('fpA', 2), status: 'weird' }, { foo: 1 }, { ...active('fpA', 2), active: { fingerprint: 'fpA' } },
  ]) await denies(assertDeviceAuthorized(fakeDb(bad, undefined, true), 'u', claims));
  // a registry flagged enforced without a marker still enforces
  await denies(assertDeviceAuthorized(fakeDb({ ...active('fpA', 2), active: null }, undefined, false), 'u', claims));
});

test('gate: a closed period of the claimed fingerprint/version yields the former-device decision; an open one does not', async () => {
  const reg = { enforced: true, status: 'active', authVersion: 2, active: { fingerprint: 'fpB', publicKey: 'pkB' } };
  const { Timestamp } = await import('firebase-admin/firestore');
  const closed = { fingerprint: 'fpA', publicKey: 'pkA', revokedAt: Timestamp.fromMillis(5000) };
  assert.deepEqual(await assertDeviceAuthorized(fakeDb(reg, closed), 'u', { dev: 'fpA', dv: 1 }), { kind: 'former', revokedAtMs: 5000, fingerprint: 'fpA', publicKey: 'pkA' });
  await denies(assertDeviceAuthorized(fakeDb(reg, { fingerprint: 'fpA', publicKey: 'pkA', revokedAt: null }), 'u', { dev: 'fpA', dv: 1 }));
  await denies(assertDeviceAuthorized(fakeDb(reg, { ...closed, fingerprint: 'other' }), 'u', { dev: 'fpA', dv: 1 }));
  await denies(assertDeviceAuthorized(fakeDb(reg, undefined), 'u', { dev: 'fpA', dv: 1 }));
});

// ---------------------------------------------------------------- signed upload batches (published test vector, see docs)
const VBASE = {
  employeeUid: 'uidVec1', projectId: 'demo-geo-attendance', environment: 'emulator', officeId: 'main', officeConfigVersion: 2, registrationGeneration: 3,
  source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', monitoringMode: 'EMPLOYEE', attempt: 3,
};
const VECTOR = {
  pkcs8: 'MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgX+cDjnYq3HihQb6gJ1a2PNYqSQJkXrtbdnCckRU8F/ChRANCAAQKpD1ehj2sLzVxjrzAQu5Yse3OCd3sW+LHjQOv3RJIAA4O8aT4V6YcNP0Mnv/m0OC/BsfivxYQx7nycfv9UAjL',
  spki: 'MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAECqQ9XoY9rC81cY68wELuWLHtzgnd7Fvix40Dr90SSAAODvGk+FemHDT9DJ7/5tDgvwbH4r8WEMe58nH7/VAIyw==',
  fingerprint: 'c90784778b3038ef189dcdcdd32bca74657f70c3545b2a1c93261ca340b01d9a',
  uid: 'uidVec1',
  events: [
    { ...VBASE, id: 'b2f1c3d4-0000-4000-8000-000000000002', type: 'CHECK_OUT', detectedAtMs: 1766000600000 },
    { ...VBASE, id: 'a1f1c3d4-0000-4000-8000-000000000001', type: 'CHECK_IN', detectedAtMs: 1766000000000, latitude: 17.462511, longitude: 78.3817, accuracyMeters: 13.241999626159668 },
  ] as Record<string, unknown>[],
  canonical: 'a1f1c3d4-0000-4000-8000-000000000001|uidVec1|demo-geo-attendance|emulator|main|2|3|CHECK_IN|1766000000000|GEOFENCE_TRANSITION|BOUNDARY_TRANSITION|EMPLOYEE|403176671ef30a4e|4053986dc5d63886|402a7be760000000\nb2f1c3d4-0000-4000-8000-000000000002|uidVec1|demo-geo-attendance|emulator|main|2|3|CHECK_OUT|1766000600000|GEOFENCE_TRANSITION|BOUNDARY_TRANSITION|EMPLOYEE|-|-|-',
  message: 'geo-attendance-ingest-v2\nuidVec1\nc90784778b3038ef189dcdcdd32bca74657f70c3545b2a1c93261ca340b01d9a\nef837eceb7ba5a06b7bd4d56e0bf4c78ee63ab58a69dfb81e206685a611ab879',
  signature: 'MEUCIQD8yfuLrSVrMzBKWj9GH2m/OJ3o1mlnPUxg+3hyRdfbPAIgYMBF1Sk/YDMxnTF0jSVnW8FqgOzdCxW4byHqn3tT2aM=',
};

test('published batch-proof vector: canonical string, message and the recorded signature all verify', () => {
  assert.equal(canonicalEvents(VECTOR.events), VECTOR.canonical, 'sorted by id, v2 fields, double bits, \\n joined');
  assert.equal(batchProofMessage(VECTOR.uid, VECTOR.fingerprint, VECTOR.canonical), VECTOR.message);
  const key = parsePublicKey(VECTOR.spki);
  assert.equal(key.fingerprint, VECTOR.fingerprint);
  assert.equal(verifySignature(key.key, VECTOR.message, VECTOR.signature), true, 'the vector signature (made with the private key below) verifies');
  const priv = createPrivateKey({ key: Buffer.from(VECTOR.pkcs8, 'base64'), format: 'der', type: 'pkcs8' });
  const fresh = sign('sha256', Buffer.from(VECTOR.message, 'utf8'), { key: priv, dsaEncoding: 'der' }).toString('base64');
  assert.equal(verifySignature(key.key, VECTOR.message, fresh), true);
});

test('batch proof gate: valid / forged / replayed with another batch / wrong key / missing / unenforced', () => {
  const gate = { kind: 'authorized' as const, fingerprint: VECTOR.fingerprint, publicKey: VECTOR.spki };
  const proof = { v: 2 as const, fingerprint: VECTOR.fingerprint, signature: VECTOR.signature };
  assert.doesNotThrow(() => assertBatchProof(gate, VECTOR.uid, VECTOR.events, proof));
  assert.doesNotThrow(() => assertBatchProof(gate, VECTOR.uid, [...VECTOR.events].reverse(), proof), 'order-independent');
  const denied = (fn: () => void) => assert.throws(fn, (e: { reason?: string }) => e.reason === 'DEVICE_NOT_AUTHORIZED');
  denied(() => assertBatchProof(gate, VECTOR.uid, VECTOR.events, null)); // missing
  denied(() => assertBatchProof(gate, VECTOR.uid, VECTOR.events.slice(0, 1), proof)); // replay over different content
  denied(() => assertBatchProof(gate, VECTOR.uid, [...VECTOR.events, { ...VECTOR.events[0], id: 'zz' }], proof)); // injected event
  denied(() => assertBatchProof(gate, VECTOR.uid, VECTOR.events.map((e) => ({ ...e, detectedAtMs: (e.detectedAtMs as number) + 1 })), proof)); // tampered
  // every security-relevant immutable field is covered: changing any one of them invalidates the proof
  const withFirst = (patch: Record<string, unknown>) => VECTOR.events.map((e) => ((e.id as string).startsWith('a1') ? { ...e, ...patch } : e));
  const tamper: Record<string, unknown>[] = [
    { latitude: 17.462512 }, { longitude: 78.3818 }, { accuracyMeters: 13.2419996 }, { accuracyMeters: 1 }, { accuracyMeters: undefined }, { latitude: undefined, longitude: undefined },
    { classification: 'OUTSIDE_AT_STARTUP' }, { source: 'STARTUP_RECONCILIATION' }, { detectedAtMs: 1766000000001 }, { type: 'CHECK_OUT' },
    { projectId: 'other-project' }, { environment: 'production' }, { officeId: 'branch' }, { officeConfigVersion: 3 }, { registrationGeneration: 4 },
    { employeeUid: 'uidOther' }, { monitoringMode: 'LAB' }, { id: 'a1f1c3d4-0000-4000-8000-000000000009' },
  ];
  for (const t of tamper) denied(() => assertBatchProof(gate, VECTOR.uid, withFirst(t), proof));
  // absent coordinates cannot be forged in either direction (the second event has none)
  denied(() => assertBatchProof(gate, VECTOR.uid, VECTOR.events.map((e) => ((e.id as string).startsWith('b2') ? { ...e, latitude: 1, longitude: 2 } : e)), proof));
  assert.doesNotThrow(() => assertBatchProof(gate, VECTOR.uid, withFirst({ attempt: 99 }), proof), 'attempt is a retry counter and is not signed');
  assert.equal(canonicalEvents([{ ...VECTOR.events[0], latitude: Number.NaN }]), null, 'non-finite numbers are unrenderable');
  assert.equal(canonicalEvents([{ ...VECTOR.events[0], accuracyMeters: '12' }]), null, 'numbers must be numbers');
  assert.doesNotThrow(() => assertBatchProof(gate, VECTOR.uid, VECTOR.events.map((e) => { const { monitoringMode: _m, ...rest } = e; return rest; }), proof), 'absent monitoringMode is read as EMPLOYEE, like the server does');
  denied(() => assertBatchProof(gate, 'otherUid', VECTOR.events, proof)); // replay for another account
  denied(() => assertBatchProof(gate, VECTOR.uid, VECTOR.events, { ...proof, signature: sig(ec(), 'x') })); // forged
  denied(() => assertBatchProof(gate, VECTOR.uid, VECTOR.events, { ...proof, fingerprint: 'a'.repeat(64) })); // other fingerprint
  const other = ec();
  const otherSpki = spkiB64(other);
  denied(() => assertBatchProof({ ...gate, publicKey: otherSpki }, VECTOR.uid, VECTOR.events, proof)); // registry key differs
  denied(() => assertBatchProof(gate, VECTOR.uid, [{ id: 'x' }], proof)); // unrenderable events
  assert.doesNotThrow(() => assertBatchProof({ kind: 'unenforced' }, VECTOR.uid, VECTOR.events, null), 'unenforced employees need no proof');
  assert.doesNotThrow(() => assertBatchProof(undefined, VECTOR.uid, VECTOR.events, null));
});

test('deviceProof shape validation', () => {
  assert.equal(parseDeviceProof(undefined), null);
  for (const bad of [null, [], 'x', { v: 1, fingerprint: 'a'.repeat(64), signature: 's' }, { v: 3, fingerprint: 'a'.repeat(64), signature: 's' }, { v: 2, fingerprint: 'short', signature: 's' }, { v: 2, fingerprint: 'a'.repeat(64) }, { v: 2, fingerprint: 'a'.repeat(64), signature: 's', extra: 1 }]) {
    assert.throws(() => parseDeviceProof(bad), (e: { reason?: string }) => e.reason === 'invalid_device_proof');
  }
});

test('double rendering is the IEEE-754 bit pattern (shared with Kotlin IngestProofTest)', () => {
  assert.equal(doubleBitsHex(17.462511), '403176671ef30a4e');
  assert.equal(doubleBitsHex(13.241999626159668), '402a7be760000000');
  assert.equal(doubleBitsHex(Math.fround(13.242)), '402a7be760000000', 'a float widened to double is the same double');
  assert.equal(doubleBitsHex(0), '0000000000000000');
  assert.equal(doubleBitsHex(-0), '8000000000000000');
  assert.equal(doubleBitsHex(0.1), '3fb999999999999a');
  assert.equal(doubleBitsHex(-90), 'c056800000000000');
  assert.equal(doubleBitsHex(5e-324), '0000000000000001');
});
