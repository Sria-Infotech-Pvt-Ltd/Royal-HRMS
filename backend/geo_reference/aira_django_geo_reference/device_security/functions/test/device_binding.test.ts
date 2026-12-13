import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign, type KeyObject } from 'node:crypto';
import { Timestamp } from 'firebase-admin/firestore';
import { PASSWORD, auth, callFn, cleanupOwned, db, deps, eventPayload, idToken, makeUser, officeInput, resetOfficeState } from './support';
import { saveOffice } from '../src/office/office_service';
import { signedPayload } from '../src/devices/crypto';
import { batchProofMessage, canonicalEvents } from '../src/devices/batch_proof';

// REAL callables over HTTP on the Functions emulator + Auth/Firestore emulators (isolated ports).
const DAY = 24 * 3_600_000;
const trackedUids = new Set<string>();

after(async () => {
  for (const uid of trackedUids) {
    await db.recursiveDelete(db.collection('employee_devices').doc(uid)).catch(() => undefined);
    await db.recursiveDelete(db.collection('device_audit').doc(uid)).catch(() => undefined);
    await db.doc(`device_limits/${uid}`).delete().catch(() => undefined);
    await db.doc(`device_enforcement/${uid}`).delete().catch(() => undefined);
    await db.doc(`device_enrollment_codes/${uid}`).delete().catch(() => undefined);
    for (const col of ['device_challenges', 'device_change_requests']) {
      const s = await db.collection(col).where('uid', '==', uid).get();
      for (const d of s.docs) await d.ref.delete();
    }
  }
  await cleanupOwned();
  await resetOfficeState();
});
beforeEach(async () => {
  await resetOfficeState();
  await saveOffice(deps(), 'adminA', officeInput());
});

interface Dev { priv: KeyObject; pub: string; model: string }
const newDevice = (model = 'Pixel 8'): Dev => {
  const k = generateKeyPairSync('ec', { namedCurve: 'prime256v1' });
  return { priv: k.privateKey, pub: (k.publicKey.export({ format: 'der', type: 'spki' }) as Buffer).toString('base64'), model };
};
const fpOf = (d: Dev) => require('node:crypto').createHash('sha256').update(Buffer.from(d.pub, 'base64')).digest('hex') as string;
const meta = (d: Dev) => ({ manufacturer: 'Acme', model: d.model, androidVersion: '14', appVersion: '1.0.0+1' });
const signWith = (d: Dev, payload: string) => sign('sha256', Buffer.from(payload, 'utf8'), { key: d.priv, dsaEncoding: 'der' }).toString('base64');

async function employee() {
  const u = await makeUser('employee', { createdAt: new Date(Date.now() - 30 * DAY) });
  trackedUids.add(u.uid);
  return { ...u, token: await idToken(u.email, PASSWORD) };
}
async function admin() {
  const u = await makeUser('admin');
  return { ...u, token: await idToken(u.email, PASSWORD) };
}
type Emp = Awaited<ReturnType<typeof employee>>;

const begin = async (e: Emp) => (await callFn('beginDeviceAuth', {}, e.token)).data as { challengeId: string; nonce: string; expiresAtMs: number };

/** begin + sign + completeDeviceAuth */
async function complete(e: Emp, d: Dev, over: { action?: 'auth' | 'change'; uid?: string; code?: string; mutate?: (body: Record<string, unknown>) => void } = {}) {
  const ch = await begin(e);
  const payload = signedPayload(over.action ?? 'auth', over.uid ?? e.uid, ch.challengeId, ch.nonce, fpOf(d));
  const body: Record<string, unknown> = { challengeId: ch.challengeId, publicKey: d.pub, signature: signWith(d, payload), metadata: meta(d), ...(over.code ? { enrollmentCode: over.code } : {}) };
  over.mutate?.(body);
  return { ch, body, res: await callFn('completeDeviceAuth', body, e.token) };
}
async function change(e: Emp, d: Dev, reason?: string) {
  const ch = await begin(e);
  const payload = signedPayload('change', e.uid, ch.challengeId, ch.nonce, fpOf(d));
  return callFn('requestDeviceChange', { challengeId: ch.challengeId, publicKey: d.pub, signature: signWith(d, payload), metadata: meta(d), ...(reason ? { reason } : {}) }, e.token);
}
async function sessionFull(customToken: string): Promise<{ idToken: string; refreshToken: string }> {
  const res = await fetch(`http://${process.env.FIREBASE_AUTH_EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key=fake`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ token: customToken, returnSecureToken: true }),
  });
  const body = (await res.json()) as { idToken?: string; refreshToken?: string };
  assert.ok(body.idToken && body.refreshToken, 'custom token sign-in');
  return { idToken: body.idToken!, refreshToken: body.refreshToken! };
}
async function refreshed(refreshToken: string): Promise<string> {
  const res = await fetch(`http://${process.env.FIREBASE_AUTH_EMULATOR_HOST}/securetoken.googleapis.com/v1/token?key=fake`, {
    method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: `grant_type=refresh_token&refresh_token=${encodeURIComponent(refreshToken)}`,
  });
  const body = (await res.json()) as { id_token?: string };
  assert.ok(body.id_token, 'refresh');
  return body.id_token!;
}
async function sessionFrom(customToken: string): Promise<string> {
  const res = await fetch(`http://${process.env.FIREBASE_AUTH_EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key=fake`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ token: customToken, returnSecureToken: true }),
  });
  const body = (await res.json()) as { idToken?: string };
  assert.ok(body.idToken, 'custom token sign-in');
  return body.idToken!;
}
const claimsOf = (idTok: string) => JSON.parse(Buffer.from(idTok.split('.')[1], 'base64url').toString());
const enable = (a: { token: string }, uid: string) => callFn('adminEnableDeviceBinding', { uid }, a.token);
const issueCode = async (a: { token: string }, uid: string, windowHours?: number): Promise<string> => {
  const r = await callFn('adminOpenEnrollment', { uid, ...(windowHours ? { windowHours } : {}) }, a.token);
  assert.equal(r.status, 200, r.raw);
  return r.data.enrollmentCode as string;
};
const registry = async (uid: string) => (await db.doc(`employee_devices/${uid}`).get()).data()!;
const auditTypes = async (uid: string) => (await db.collection('device_audit').doc(uid).collection('events').get()).docs.map((d) => d.data().type as string);
const ingest = (token: string, events: unknown[], deviceProof?: unknown) =>
  callFn('ingestAttendanceEvents', { schemaVersion: 1, events, ...(deviceProof ? { deviceProof } : {}) }, token);
/** Signs a batch exactly as documented (docs/architecture/device_binding.md section 7). */
const proofFor = (d: Dev, uid: string, events: unknown[]) => {
  const msg = batchProofMessage(uid, fpOf(d), canonicalEvents(events)!);
  return { v: 2, fingerprint: fpOf(d), signature: signWith(d, msg) };
};
const ingestSigned = (token: string, d: Dev, uid: string, events: unknown[]) => ingest(token, events, proofFor(d, uid, events));

/** Enabled + registered device A; returns session token for A. */
async function enrolled(model = 'Pixel 8') {
  const a = await admin();
  const e = await employee();
  assert.equal((await enable(a, e.uid)).status, 200);
  const dev = newDevice(model);
  const code = await issueCode(a, e.uid);
  const r = await complete(e, dev, { code });
  assert.equal(r.res.data.state, 'authorized', r.res.raw);
  return { a, e, dev, session: await sessionFrom(r.res.data.customToken) };
}

// ---------------------------------------------------------------- registration
test('unrestricted: an employee without a registry document gets no token and nothing is written', async () => {
  const e = await employee();
  const r = await complete(e, newDevice());
  assert.equal(r.res.status, 200, r.res.raw);
  assert.deepEqual(r.res.data, { state: 'unrestricted' });
  assert.equal((await db.doc(`employee_devices/${e.uid}`).get()).exists, false);
});

test('password alone never registers: restricted ENROLLMENT_CODE_REQUIRED; with the admin code the device registers; same device again is authorized', async () => {
  const a = await admin();
  const e = await employee();
  assert.equal((await enable(a, e.uid)).status, 200);
  assert.equal((await registry(e.uid)).status, 'unenrolled');
  assert.equal((await db.doc(`device_enforcement/${e.uid}`).get()).exists, true, 'immutable marker written');
  const d1 = newDevice();
  const none = await complete(e, d1);
  assert.equal(none.res.data.state, 'restricted');
  assert.equal(none.res.data.reason, 'ENROLLMENT_CODE_REQUIRED');
  assert.equal(none.res.data.customToken, undefined);
  assert.equal((await registry(e.uid)).status, 'unenrolled');
  const code = await issueCode(a, e.uid);
  assert.match(code, /^[A-Z2-9]{4}-[A-Z2-9]{4}$/);
  const stored = (await db.doc(`device_enrollment_codes/${e.uid}`).get()).data()!;
  assert.ok(!JSON.stringify(stored).includes(code.replace('-', '')), 'only a salted hash is stored');
  assert.match(stored.hash, /^[0-9a-f]{64}$/);
  const first = await complete(e, d1, { code });
  assert.equal(first.res.data.state, 'authorized', first.res.raw);
  assert.equal(first.res.data.firstRegistration, true);
  assert.equal(first.res.data.authVersion, 1);
  assert.equal(first.res.data.device.model, d1.model);
  const sess = claimsOf(await sessionFrom(first.res.data.customToken));
  assert.equal(sess.dev, fpOf(d1));
  assert.equal(sess.dv, 1);
  assert.equal(claimsOf(e.token).dev, undefined, 'the password session has no device claim');
  const reg = await registry(e.uid);
  assert.equal(reg.status, 'active');
  assert.equal(reg.active.fingerprint, fpOf(d1), 'fingerprint recomputed server-side');
  assert.equal(reg.enrollment, null);
  const second = await complete(e, d1);
  assert.equal(second.res.data.state, 'authorized');
  assert.equal(second.res.data.firstRegistration, false);
  assert.ok(!JSON.stringify(second.res.data).includes('publicKey'));
  const types = await auditTypes(e.uid);
  assert.equal(types.filter((t) => t === 'registered').length, 1);
  for (const t of ['enforcement_enabled', 'enrollment_opened', 'enrollment_consumed']) assert.ok(types.includes(t), t);
  assert.equal((await db.collection(`employee_devices/${e.uid}/periods`).get()).size, 1);
  assert.equal((await db.doc(`employee_devices/${e.uid}/periods/1`).get()).data()!.publicKey, d1.pub);
});

test('enrollment code: single use, wrong uid, expiry, attempt limit (burned), replaced by a new code', async () => {
  const a = await admin();
  const e = await employee();
  const f = await employee();
  await enable(a, e.uid);
  await enable(a, f.uid);
  const code = await issueCode(a, e.uid);
  // another employee's session cannot use it (codes are bound to the uid)
  const wrongUid = await complete(f, newDevice(), { code });
  assert.equal(wrongUid.res.data.reason, 'ENROLLMENT_CODE_INVALID');
  assert.equal((await registry(f.uid)).status, 'unenrolled');
  // case/dash-insensitive entry works; single use
  const ok = await complete(e, newDevice(), { code: code.replace('-', ' ').toLowerCase() });
  assert.equal(ok.res.data.state, 'authorized', ok.res.raw);
  await callFn('adminRevokeDevice', { uid: e.uid, reason: 'Switching phones' }, a.token);
  const reuse = await complete(e, newDevice(), { code });
  assert.equal(reuse.res.data.reason, 'ENROLLMENT_CODE_INVALID', 'a used code is indistinguishable from a wrong one');
  // expiry
  const code2 = await issueCode(a, e.uid, 1);
  await db.doc(`device_enrollment_codes/${e.uid}`).update({ expiresAt: Timestamp.fromMillis(Date.now() - 1000) });
  assert.equal((await complete(e, newDevice(), { code: code2 })).res.data.reason, 'ENROLLMENT_CODE_INVALID');
  // attempt limit: 5 wrong attempts burn even the right code
  const code3 = await issueCode(a, e.uid, 1);
  for (let i = 0; i < 5; i++) assert.equal((await complete(e, newDevice(), { code: 'WRONG-CODE' })).res.data.reason, 'ENROLLMENT_CODE_INVALID');
  const burned = (await db.doc(`device_enrollment_codes/${e.uid}`).get()).data()!;
  assert.equal(burned.attempts, 5);
  assert.ok(burned.burnedAt);
  assert.equal((await complete(e, newDevice(), { code: code3 })).res.data.reason, 'ENROLLMENT_CODE_INVALID');
  assert.equal((await registry(e.uid)).status, 'revoked');
  // a fresh code works again; window bounds are validated
  assert.equal((await callFn('adminOpenEnrollment', { uid: e.uid, windowHours: 25 }, a.token)).reason, 'invalid_window');
  assert.equal((await callFn('adminOpenEnrollment', { uid: e.uid, windowHours: 0 }, a.token)).reason, 'invalid_window');
  const code4 = await issueCode(a, e.uid);
  const exp = (await db.doc(`device_enrollment_codes/${e.uid}`).get()).data()!.expiresAt.toMillis() - Date.now();
  assert.ok(exp > 55 * 60_000 && exp <= 60 * 60_000, 'default window is 1 hour');
  assert.equal((await complete(e, newDevice(), { code: code4 })).res.data.state, 'authorized');
});

test('a second device is blocked and sees only manufacturer/model/registeredAt; same model string is still a distinct device', async () => {
  const { e, dev } = await enrolled('Same Model');
  const other = newDevice('Same Model');
  assert.notEqual(fpOf(other), fpOf(dev));
  const r = await complete(e, other);
  assert.equal(r.res.data.state, 'restricted');
  assert.equal(r.res.data.reason, 'OTHER_DEVICE_REGISTERED');
  assert.deepEqual(Object.keys(r.res.data.registeredDevice).sort(), ['manufacturer', 'model', 'registeredAtMs']);
  assert.equal(r.res.data.registeredDevice.model, 'Same Model');
  assert.equal(r.res.data.pendingRequest, null);
  assert.equal(r.res.data.customToken, undefined);
  assert.ok(!r.res.raw.includes(fpOf(dev)) && !r.res.raw.includes(dev.pub), 'no key material of the registered device is returned');
  assert.equal((await registry(e.uid)).active.fingerprint, fpOf(dev), 'never overwritten');
});

test('concurrent first registrations: exactly one wins', async () => {
  const a = await admin();
  const e = await employee();
  await enable(a, e.uid);
  const code = await issueCode(a, e.uid);
  const devices = Array.from({ length: 10 }, (_, i) => newDevice(`Race ${i}`));
  const challenges: Awaited<ReturnType<typeof begin>>[] = [];
  for (let i = 0; i < devices.length; i++) challenges.push(await begin(e));
  const results = await Promise.all(devices.map((d, i) => {
    const payload = signedPayload('auth', e.uid, challenges[i].challengeId, challenges[i].nonce, fpOf(d));
    return callFn('completeDeviceAuth', { challengeId: challenges[i].challengeId, publicKey: d.pub, signature: signWith(d, payload), metadata: meta(d), enrollmentCode: code }, e.token);
  }));
  const winners = results.filter((r) => r.data?.state === 'authorized');
  const losers = results.filter((r) => r.data?.state === 'restricted');
  assert.equal(winners.length, 1, results.map((r) => r.raw.slice(0, 80)).join('\n'));
  assert.equal(losers.length, 9);
  assert.ok(losers.every((r) => r.data.reason === 'OTHER_DEVICE_REGISTERED' || r.data.reason === 'ENROLLMENT_CODE_INVALID'));
  const winnerIdx = results.indexOf(winners[0]);
  assert.equal((await registry(e.uid)).active.fingerprint, fpOf(devices[winnerIdx]));
  assert.equal((await registry(e.uid)).authVersion, 1);
  assert.equal((await db.collection(`employee_devices/${e.uid}/periods`).get()).size, 1);
  assert.equal((await auditTypes(e.uid)).filter((t) => t === 'registered').length, 1);
});

// ---------------------------------------------------------------- proof of possession
test('proof failures: wrong signature, wrong uid in payload, other key, reused/expired/foreign challenge, replay, bad key, extra fields', async () => {
  const a = await admin();
  const e = await employee();
  await enable(a, e.uid);
  const d = newDevice();

  const wrongSig = await complete(e, d, { mutate: (b) => { b.signature = signWith(newDevice(), 'x'); } });
  assert.equal(wrongSig.res.code, 'PERMISSION_DENIED');
  assert.equal(wrongSig.res.reason, 'invalid_signature');
  const wrongUid = await complete(e, d, { uid: 'someone-else' });
  assert.equal(wrongUid.res.reason, 'invalid_signature');
  const wrongAction = await complete(e, d, { action: 'change' });
  assert.equal(wrongAction.res.reason, 'invalid_signature');
  const otherKey = newDevice(); // signature by key B but presenting key A
  const ch = await begin(e);
  const p = signedPayload('auth', e.uid, ch.challengeId, ch.nonce, fpOf(d));
  assert.equal((await callFn('completeDeviceAuth', { challengeId: ch.challengeId, publicKey: d.pub, signature: signWith(otherKey, p), metadata: meta(d) }, e.token)).reason, 'invalid_signature');
  assert.equal((await db.doc(`employee_devices/${e.uid}`).get()).data()!.status, 'unenrolled', 'nothing registered by failures');

  // a failed signature burned its challenge
  assert.equal((await callFn('completeDeviceAuth', wrongSig.body, e.token)).reason, 'challenge_invalid');

  // success, then replay of the identical (valid) request
  const ok = await complete(e, d, { code: await issueCode(a, e.uid) });
  assert.equal(ok.res.data.state, 'authorized');
  const replay = await callFn('completeDeviceAuth', ok.body, e.token);
  assert.equal(replay.code, 'FAILED_PRECONDITION');
  assert.equal(replay.reason, 'challenge_invalid');

  // another employee cannot use this employee's challenge
  const f = await employee();
  await enable(a, f.uid);
  const ch2 = await begin(e);
  const body2 = { challengeId: ch2.challengeId, publicKey: d.pub, signature: signWith(d, signedPayload('auth', f.uid, ch2.challengeId, ch2.nonce, fpOf(d))), metadata: meta(d) };
  assert.equal((await callFn('completeDeviceAuth', body2, f.token)).reason, 'challenge_invalid');

  // expired
  const ch3 = await begin(e);
  await db.doc(`device_challenges/${ch3.challengeId}`).update({ expiresAt: Timestamp.fromMillis(Date.now() - 1000) });
  const body3 = { challengeId: ch3.challengeId, publicKey: d.pub, signature: signWith(d, signedPayload('auth', e.uid, ch3.challengeId, ch3.nonce, fpOf(d))), metadata: meta(d) };
  assert.equal((await callFn('completeDeviceAuth', body3, e.token)).reason, 'challenge_expired');

  // input validation
  const bad = async (mutate: (b: Record<string, unknown>) => void) => {
    const body: Record<string, unknown> = { challengeId: 'abcdefghij0123456789', publicKey: d.pub, signature: 'AAAA', metadata: meta(d) };
    mutate(body);
    return callFn('completeDeviceAuth', body, e.token);
  };
  assert.equal((await bad((b) => { b.fingerprint = 'abc'; })).reason, 'unexpected_field');
  assert.equal((await bad((b) => { b.publicKey = 'AAAA'; })).reason, 'invalid_public_key');
  assert.equal((await bad((b) => { b.metadata = { ...meta(d), model: 'x'.repeat(65) }; })).reason, 'invalid_metadata');
  assert.equal((await bad((b) => { b.metadata = { ...meta(d), extra: 1 }; })).reason, 'unexpected_field');
  assert.equal((await bad((b) => { delete b.signature; })).reason, 'invalid_request');
  assert.equal((await bad((b) => { b.challengeId = '../x'; })).reason, 'invalid_challenge');
  assert.equal((await bad((b) => { b.enrollmentCode = 'x'.repeat(33); })).reason, 'invalid_enrollment_code');
});

test('workflow callables require an active employee; unauthenticated and admins are refused', async () => {
  const a = await admin();
  assert.equal((await callFn('beginDeviceAuth', {})).code, 'UNAUTHENTICATED');
  assert.equal((await callFn('beginDeviceAuth', {}, a.token)).reason, 'not_employee');
  const inactive = await makeUser('employee', { isActive: false });
  trackedUids.add(inactive.uid);
  assert.equal((await callFn('beginDeviceAuth', {}, await idToken(inactive.email))).reason, 'inactive');
});

test('beginDeviceAuth is limited to 10 per 5 minutes', async () => {
  const e = await employee();
  for (let i = 0; i < 10; i++) assert.equal((await callFn('beginDeviceAuth', {}, e.token)).status, 200);
  const r = await callFn('beginDeviceAuth', {}, e.token);
  assert.equal(r.code, 'RESOURCE_EXHAUSTED');
});

// ---------------------------------------------------------------- change requests
test('change request flow: pending, duplicate blocked, restricted sees pending, cancel, status, rate limit 3/day', async () => {
  const { a, e, dev } = await enrolled();
  void a;
  const b = newDevice('Second');
  const r1 = await change(e, b, 'Lost my phone');
  assert.equal(r1.status, 200, r1.raw);
  assert.equal(r1.data.status, 'pending');
  const dup = await change(e, newDevice());
  assert.equal(dup.code, 'ALREADY_EXISTS');
  assert.equal(dup.reason, 'ALREADY_PENDING');
  const same = await change(e, dev);
  assert.ok(['already_registered_device', 'ALREADY_PENDING'].includes(same.reason!), same.raw);
  // the pending request authorizes nothing
  const blocked = await complete(e, b);
  assert.equal(blocked.res.data.state, 'restricted');
  assert.equal(blocked.res.data.pendingRequest.id, r1.data.requestId);
  assert.equal(blocked.res.data.pendingRequest.status, 'pending');
  const st = await callFn('getDeviceChangeStatus', {}, e.token);
  assert.equal(st.data.request.status, 'pending');
  // another employee cannot cancel it (and cannot tell it exists)
  const other = await employee();
  assert.equal((await callFn('cancelDeviceChange', { requestId: r1.data.requestId }, other.token)).code, 'NOT_FOUND');
  const cancel = await callFn('cancelDeviceChange', { requestId: r1.data.requestId }, e.token);
  assert.equal(cancel.data.status, 'cancelled');
  assert.equal((await callFn('cancelDeviceChange', { requestId: r1.data.requestId }, e.token)).reason, 'request_not_pending');
  assert.equal((await callFn('getDeviceChangeStatus', {}, e.token)).data.request.status, 'cancelled');
  // rate limit: 3 per day (r1 was the first)
  const r2 = await change(e, newDevice());
  assert.equal(r2.status, 200, r2.raw);
  await callFn('cancelDeviceChange', { requestId: r2.data.requestId }, e.token);
  const r3 = await change(e, newDevice());
  assert.equal(r3.status, 200, r3.raw);
  await callFn('cancelDeviceChange', { requestId: r3.data.requestId }, e.token);
  const r4 = await change(e, newDevice());
  assert.equal(r4.code, 'RESOURCE_EXHAUSTED');
  const types = await auditTypes(e.uid);
  assert.equal(types.filter((t) => t === 'change_requested').length, 3);
  assert.equal(types.filter((t) => t === 'change_cancelled').length, 3);
});

test('change request needs proof of possession and an enforced, active binding', async () => {
  const { e } = await enrolled();
  const d = newDevice();
  const ch = await begin(e);
  const authPayload = signedPayload('auth', e.uid, ch.challengeId, ch.nonce, fpOf(d)); // wrong action
  const r = await callFn('requestDeviceChange', { challengeId: ch.challengeId, publicKey: d.pub, signature: signWith(d, authPayload), metadata: meta(d) }, e.token);
  assert.equal(r.reason, 'invalid_signature');
  const free = await employee(); // no registry
  assert.equal((await change(free, d)).reason, 'binding_not_enabled');
});

// ---------------------------------------------------------------- admin flows
test('approve: replaces the device atomically, bumps authVersion, closes the period, audits; old device is then restricted', async () => {
  const { a, e, dev } = await enrolled();
  const b = newDevice('New Phone');
  const req = await change(e, b, 'Upgraded');
  const approve = await callFn('adminReviewDeviceChange', { requestId: req.data.requestId, decision: 'approve', reason: 'Verified in person' }, a.token);
  assert.equal(approve.data.status, 'approved', approve.raw);
  const reg = await registry(e.uid);
  assert.equal(reg.authVersion, 2);
  assert.equal(reg.active.fingerprint, fpOf(b), 'exactly the requested fingerprint');
  assert.equal(reg.pendingRequestId, null);
  assert.equal(reg.active.registeredVia, 'admin_approval');
  const p1 = (await db.doc(`employee_devices/${e.uid}/periods/1`).get()).data()!;
  assert.equal(p1.fingerprint, fpOf(dev));
  assert.ok(p1.revokedAt instanceof Timestamp);
  assert.equal(p1.revokedBy, a.uid);
  const p2 = (await db.doc(`employee_devices/${e.uid}/periods/2`).get()).data()!;
  assert.equal(p2.fingerprint, fpOf(b));
  assert.equal(p2.revokedAt, null);
  assert.equal((await db.doc(`device_change_requests/${req.data.requestId}`).get()).data()!.status, 'approved');
  assert.ok((await auditTypes(e.uid)).includes('change_approved'));
  const nb = await complete(e, b);
  assert.equal(nb.res.data.state, 'authorized');
  assert.equal(nb.res.data.authVersion, 2);
  const old = await complete(e, dev);
  assert.equal(old.res.data.state, 'restricted');
  assert.equal(old.res.data.reason, 'OTHER_DEVICE_REGISTERED');
  // approving twice is refused
  assert.equal((await callFn('adminReviewDeviceChange', { requestId: req.data.requestId, decision: 'approve', reason: 'again' }, a.token)).reason, 'request_not_pending');
});

test('reject keeps the device; reason is required; non-admin and the requesting device cannot approve', async () => {
  const { a, e, session } = await enrolled();
  const b = newDevice();
  const req = await change(e, b);
  const id = req.data.requestId;
  assert.equal((await callFn('adminReviewDeviceChange', { requestId: id, decision: 'approve', reason: 'ok' }, e.token)).reason, 'not_admin');
  assert.equal((await callFn('adminReviewDeviceChange', { requestId: id, decision: 'approve', reason: 'ok' }, session)).reason, 'not_admin');
  const viaB = await complete(e, b); // the requesting device has no session at all
  assert.equal(viaB.res.data.customToken, undefined);
  assert.equal((await callFn('adminReviewDeviceChange', { requestId: id, decision: 'approve', reason: 'ok' })).code, 'UNAUTHENTICATED');
  assert.equal((await callFn('adminReviewDeviceChange', { requestId: id, decision: 'reject', reason: 'xx' }, a.token)).reason, 'invalid_reason');
  assert.equal((await callFn('adminReviewDeviceChange', { requestId: id, decision: 'maybe', reason: 'xxx' }, a.token)).reason, 'invalid_decision');
  const rej = await callFn('adminReviewDeviceChange', { requestId: id, decision: 'reject', reason: 'Not verified' }, a.token);
  assert.equal(rej.data.status, 'rejected');
  const reg = await registry(e.uid);
  assert.equal(reg.authVersion, 1);
  assert.equal(reg.pendingRequestId, null);
  const st = await callFn('getDeviceChangeStatus', {}, e.token);
  assert.equal(st.data.request.status, 'rejected');
  assert.equal(st.data.request.decisionReason, 'Not verified');
  assert.ok((await auditTypes(e.uid)).includes('change_rejected'));
});

test('revoke: nobody can reclaim by themselves; only an admin-issued code re-enrolls', async () => {
  const { a, e, dev } = await enrolled();
  assert.equal((await callFn('adminRevokeDevice', { uid: e.uid, reason: 'no' }, a.token)).reason, 'invalid_reason');
  assert.equal((await callFn('adminRevokeDevice', { uid: e.uid, reason: 'Phone lost' }, e.token)).reason, 'not_admin');
  const rv = await callFn('adminRevokeDevice', { uid: e.uid, reason: 'Phone lost' }, a.token);
  assert.equal(rv.data.status, 'revoked', rv.raw);
  const reg = await registry(e.uid);
  assert.equal(reg.status, 'revoked');
  assert.equal(reg.active, null);
  assert.equal(reg.authVersion, 2);
  for (const d of [dev, newDevice()]) {
    const r = await complete(e, d);
    assert.equal(r.res.data.state, 'restricted');
    assert.equal(r.res.data.reason, 'ENROLLMENT_CODE_REQUIRED');
    assert.equal(r.res.data.registeredDevice, null);
  }
  assert.equal((await callFn('adminRevokeDevice', { uid: e.uid, reason: 'Phone lost' }, a.token)).reason, 'no_active_device');
  assert.equal((await callFn('adminOpenEnrollment', { uid: e.uid }, e.token)).reason, 'not_admin');
  const code = await issueCode(a, e.uid, 2);
  const nd = newDevice('Replacement');
  const claimed = await complete(e, nd, { code });
  assert.equal(claimed.res.data.state, 'authorized');
  assert.equal(claimed.res.data.authVersion, 3);
  assert.equal((await registry(e.uid)).enrollment, null, 'enrollment consumed');
  assert.equal((await registry(e.uid)).active.registeredVia, 'admin_enrollment');
  assert.equal((await complete(e, newDevice(), { code })).res.data.reason, 'OTHER_DEVICE_REGISTERED');
  assert.equal((await callFn('adminOpenEnrollment', { uid: e.uid }, a.token)).reason, 'device_active');
  const types = await auditTypes(e.uid);
  for (const t of ['revoked', 'enrollment_opened', 'enrollment_consumed', 'registered']) assert.ok(types.includes(t), t);
});

test('adminChangeRegisteredDevice = revoke + open enrollment; enable is refused when already enabled; reads are shaped', async () => {
  const { a, e, dev } = await enrolled();
  assert.equal((await enable(a, e.uid)).reason, 'already_enabled');
  assert.equal((await enable(a, 'not-an-employee-uid-xyz')).reason, 'employee_not_found');
  assert.equal((await callFn('adminEnableDeviceBinding', { uid: e.uid, enrollmentMode: 'first_use' }, a.token)).reason, 'unexpected_field');
  const get1 = await callFn('adminGetEmployeeDevice', { uid: e.uid }, a.token);
  assert.equal(get1.data.status, 'active');
  assert.equal(get1.data.device.model, dev.model);
  assert.ok(!get1.raw.includes(dev.pub) && !get1.raw.includes(fpOf(dev)), 'only a short fingerprint reaches the admin UI');
  assert.equal((await callFn('adminGetEmployeeDevice', { uid: e.uid }, e.token)).reason, 'not_admin');
  const ch = await callFn('adminChangeRegisteredDevice', { uid: e.uid, reason: 'Employee replaced phone', windowHours: 4 }, a.token);
  assert.equal(ch.status, 200, ch.raw);
  const reg = await registry(e.uid);
  assert.equal(reg.status, 'revoked');
  assert.ok(reg.enrollment.expiresAt);
  const nd = newDevice();
  assert.equal((await complete(e, nd, { code: ch.data.enrollmentCode })).res.data.state, 'authorized');
  const hist = await callFn('adminListDeviceHistory', { uid: e.uid }, a.token);
  assert.equal(hist.data.periods.length, 2);
  assert.ok(hist.data.events.length >= 4);
  assert.equal((await callFn('adminListDeviceHistory', { uid: e.uid }, e.token)).reason, 'not_admin');
  assert.equal((await callFn('adminGetEmployeeDevice', { uid: 'never-enabled-uid' }, a.token)).data.enabled, false);
});

test('adminListPendingDeviceChanges lists pending requests for administrators only', async () => {
  const { a, e } = await enrolled();
  const req = await change(e, newDevice('Pending Phone'), 'Switching');
  const list = await callFn('adminListPendingDeviceChanges', {}, a.token);
  const mine = list.data.requests.find((r: { id: string }) => r.id === req.data.requestId);
  assert.ok(mine);
  assert.equal(mine.requested.model, 'Pending Phone');
  assert.equal(mine.uid, e.uid);
  // Reviewers can compare: the employee's CURRENT registered device is included (display metadata only, no keys).
  assert.ok(mine.current && typeof mine.current.model === 'string');
  assert.equal(mine.current.publicKey, undefined);
  assert.equal((await callFn('adminListPendingDeviceChanges', {}, e.token)).reason, 'not_admin');
});

test('revoking cancels a pending request and a stale approval is refused', async () => {
  const { a, e } = await enrolled();
  const req = await change(e, newDevice());
  await callFn('adminRevokeDevice', { uid: e.uid, reason: 'Security incident' }, a.token);
  const dr = (await db.doc(`device_change_requests/${req.data.requestId}`).get()).data()!;
  assert.equal(dr.status, 'cancelled');
  assert.equal((await callFn('adminReviewDeviceChange', { requestId: req.data.requestId, decision: 'approve', reason: 'late' }, a.token)).reason, 'request_not_pending');
});

test('authorized/blocked audit: blocked attempts are throttled (not spammed)', async () => {
  const { e } = await enrolled();
  for (let i = 0; i < 3; i++) await complete(e, newDevice());
  const types = await auditTypes(e.uid);
  assert.equal(types.filter((t) => t === 'authenticated_blocked').length, 1);
});

// ---------------------------------------------------------------- disable / fail closed
test('adminDisableDeviceBinding: audited rollback removes the marker; deleting or corrupting the registry after enforcement is denied, never unrestricted', async () => {
  const { a, e, dev, session } = await enrolled();
  const ev = () => eventPayload(e.uid, { officeConfigVersion: 1 });
  const first = [ev()];
  assert.equal((await ingestSigned(session, dev, e.uid, first)).data.results[0].outcome, 'accepted');

  // corruption / deletion: the marker remains, so the employee is denied (password-only session AND the device session)
  const saved = await registry(e.uid);
  await db.doc(`employee_devices/${e.uid}`).delete();
  for (const tok of [e.token, session]) assert.equal((await ingest(tok, [ev()])).reason, 'DEVICE_NOT_AUTHORIZED');
  assert.equal((await complete(e, dev)).res.reason, 'DEVICE_BINDING_INCONSISTENT');
  await db.doc(`employee_devices/${e.uid}`).set({ ...saved, active: null });
  assert.equal((await ingest(session, [ev()])).reason, 'DEVICE_NOT_AUTHORIZED');
  await db.doc(`employee_devices/${e.uid}`).set({ ...saved, enforced: false });
  assert.equal((await ingest(e.token, [ev()])).reason, 'DEVICE_NOT_AUTHORIZED', 'enforced=false with a marker is inconsistent, not a rollback');
  await db.doc(`employee_devices/${e.uid}`).set(saved);

  // explicit audited rollback
  assert.equal((await callFn('adminDisableDeviceBinding', { uid: e.uid, reason: 'no' }, a.token)).reason, 'invalid_reason');
  assert.equal((await callFn('adminDisableDeviceBinding', { uid: e.uid, reason: 'Pilot rollback' }, e.token)).reason, 'not_admin');
  assert.equal((await callFn('adminDisableDeviceBinding', { uid: e.uid, reason: 'Pilot rollback' }, session)).reason, 'not_admin');
  assert.equal((await callFn('adminDisableDeviceBinding', { uid: e.uid, reason: 'Pilot rollback' }, a.token)).status, 200);
  assert.equal((await db.doc(`device_enforcement/${e.uid}`).get()).exists, false);
  assert.equal((await registry(e.uid)).enforced, false);
  assert.ok((await auditTypes(e.uid)).includes('enforcement_disabled'));
  assert.equal((await ingest(e.token, [ev()])).data.results[0].outcome, 'accepted', 'password-only session works again after rollback');
  assert.equal((await complete(e, newDevice())).res.data.state, 'unrestricted');
  assert.equal((await callFn('adminDisableDeviceBinding', { uid: 'never-enabled-1', reason: 'Nothing here' }, a.token)).reason, 'binding_not_enabled');
  // re-enable keeps the device state and rewrites the marker
  assert.equal((await enable(a, e.uid)).status, 200);
  assert.equal((await db.doc(`device_enforcement/${e.uid}`).get()).exists, true);
  assert.equal((await ingest(e.token, [ev()])).reason, 'DEVICE_NOT_AUTHORIZED');
  assert.equal((await ingestSigned(session, dev, e.uid, [ev()])).data.results[0].outcome, 'accepted');
});

// ---------------------------------------------------------------- claims isolation
test('claims: survive token refresh on the device session; a new password session on another phone lacks them; replacement fails the old session on the very next request', async () => {
  const { a, e, dev } = await enrolled();
  const r = await complete(e, dev);
  const full = await sessionFull(r.res.data.customToken);
  const before = claimsOf(full.idToken);
  const after = claimsOf(await refreshed(full.refreshToken));
  assert.equal(before.dev, fpOf(dev));
  assert.equal(after.dev, before.dev, 'dev claim survives a token refresh');
  assert.equal(after.dv, before.dv);
  assert.equal(after.user_id ?? after.sub, before.user_id ?? before.sub);
  const refreshedIdToken = await refreshed(full.refreshToken);
  const evA = eventPayload(e.uid, { officeConfigVersion: 1 });
  assert.equal((await ingestSigned(refreshedIdToken, dev, e.uid, [evA])).data.results[0].outcome, 'accepted');

  // another phone: a fresh password session has no developer claims
  const otherPhone = await idToken(e.email, PASSWORD);
  assert.equal(claimsOf(otherPhone).dev, undefined);
  assert.equal(claimsOf(otherPhone).dv, undefined);
  assert.equal((await ingest(otherPhone, [eventPayload(e.uid, { officeConfigVersion: 1 })])).reason, 'DEVICE_NOT_AUTHORIZED');
  assert.equal((await ingestSigned(otherPhone, dev, e.uid, [eventPayload(e.uid, { officeConfigVersion: 1 })])).reason, 'DEVICE_NOT_AUTHORIZED', 'a proof alone (without the device session) is not enough either');

  // replacement: authVersion++ -> the very next request of the old session fails the live check
  const nd = newDevice('Replacement');
  const req = await change(e, nd);
  await callFn('adminReviewDeviceChange', { requestId: req.data.requestId, decision: 'approve', reason: 'Replaced' }, a.token);
  const revokedAt = (await db.doc(`employee_devices/${e.uid}/periods/1`).get()).data()!.revokedAt.toMillis() as number;
  const stale = eventPayload(e.uid, { officeConfigVersion: 1, detectedAtMs: revokedAt });
  const res = await ingestSigned(refreshedIdToken, dev, e.uid, [stale]);
  assert.equal(res.data.results[0].outcome, 'rejected', 'old session is only a former device now: new events are rejected');
  assert.equal(res.data.results[0].code, 'DEVICE_NOT_AUTHORIZED');
  assert.equal((await db.doc(`attendance_events/${stale.id}`).get()).exists, false);
  // the old session cannot be refreshed into the new authorization either (its dv is stale)
  const reRefreshed = await refreshed(full.refreshToken);
  assert.equal(claimsOf(reRefreshed).dv, 1);
});

// ---------------------------------------------------------------- ingestion enforcement
test('ingestion: authorized device ok; password-only and bogus-claim sessions denied; unenforced unchanged; account isolation', async () => {
  const { e, dev, session } = await enrolled();
  const ev1 = [eventPayload(e.uid, { officeConfigVersion: 1 })];
  const ok = await ingestSigned(session, dev, e.uid, ev1);
  assert.equal(ok.status, 200, ok.raw);
  assert.equal(ok.data.results[0].outcome, 'accepted');

  const pw = await ingest(e.token, [eventPayload(e.uid, { officeConfigVersion: 1 })]);
  assert.equal(pw.code, 'PERMISSION_DENIED');
  assert.equal(pw.reason, 'DEVICE_NOT_AUTHORIZED');
  assert.equal((await db.collection('attendance_events').where('employeeUid', '==', e.uid).get()).size, 1);
  const pwSigned = await ingestSigned(e.token, dev, e.uid, [eventPayload(e.uid, { officeConfigVersion: 1 })]);
  assert.equal(pwSigned.reason, 'DEVICE_NOT_AUTHORIZED');

  const fp = (await registry(e.uid)).active.fingerprint;
  const bogus = await sessionFrom(await auth.createCustomToken(e.uid, { dev: 'deadbeef', dv: 1 }));
  assert.equal((await ingestSigned(bogus, dev, e.uid, [eventPayload(e.uid, { officeConfigVersion: 1 })])).reason, 'DEVICE_NOT_AUTHORIZED');
  const staleVersion = await sessionFrom(await auth.createCustomToken(e.uid, { dev: fp, dv: 99 }));
  assert.equal((await ingestSigned(staleVersion, dev, e.uid, [eventPayload(e.uid, { officeConfigVersion: 1 })])).reason, 'DEVICE_NOT_AUTHORIZED');

  // account isolation
  const other = await enrolled('Other Phone');
  const crossed = await sessionFrom(await auth.createCustomToken(e.uid, { dev: (await registry(other.e.uid)).active.fingerprint, dv: 1 }));
  assert.equal((await ingestSigned(crossed, other.dev, e.uid, [eventPayload(e.uid, { officeConfigVersion: 1 })])).reason, 'DEVICE_NOT_AUTHORIZED');
  const mismatch = await ingestSigned(session, dev, e.uid, [eventPayload(other.e.uid, { officeConfigVersion: 1 })]);
  assert.equal(mismatch.data.results[0].code, 'EMPLOYEE_MISMATCH');

  // unenforced employee: no proof needed
  const free = await employee();
  assert.equal((await ingest(free.token, [eventPayload(free.uid, { officeConfigVersion: 1 })])).data.results[0].outcome, 'accepted');
});

test('ingestion batch proof: missing, forged, replayed over another batch, other device key, tampered, extra event', async () => {
  const { e, dev, session } = await enrolled();
  const batch = [eventPayload(e.uid, { officeConfigVersion: 1 }), eventPayload(e.uid, { officeConfigVersion: 1, type: 'CHECK_OUT' })];
  const denied = (r: { code?: string; reason?: string }) => { assert.equal(r.code, 'PERMISSION_DENIED'); assert.equal(r.reason, 'DEVICE_NOT_AUTHORIZED'); };
  denied(await ingest(session, batch)); // missing
  denied(await ingest(session, batch, { v: 2, fingerprint: fpOf(dev), signature: signWith(newDevice(), 'x') })); // forged
  denied(await ingest(session, batch, proofFor(newDevice(), e.uid, batch))); // another key signs, claims its own fingerprint
  denied(await ingest(session, batch, { ...proofFor(dev, e.uid, batch), fingerprint: fpOf(newDevice()) })); // fingerprint mismatch
  const tampered = batch.map((x) => ({ ...x, detectedAtMs: x.detectedAtMs - 1 }));
  denied(await ingest(session, tampered, proofFor(dev, e.uid, batch)));
  denied(await ingest(session, [...batch, eventPayload(e.uid, { officeConfigVersion: 1 })], proofFor(dev, e.uid, batch))); // injected event
  assert.equal((await ingest(session, batch, { ...proofFor(dev, e.uid, batch), v: 1 })).reason, 'invalid_device_proof'); // v1 is no longer accepted
  assert.equal((await ingest(session, batch, { v: 2, fingerprint: 'zz', signature: 's' })).reason, 'invalid_device_proof');
  // forged coordinate / accuracy / classification / source / timestamp: a proof made for the original batch no longer verifies
  const originalProof = proofFor(dev, e.uid, batch);
  const forgeries: Record<string, unknown>[] = [
    { latitude: 18.5205 }, { longitude: 73.8568 }, { accuracyMeters: 1 }, { classification: 'OUTSIDE_AT_STARTUP' }, { source: 'STARTUP_RECONCILIATION' }, { detectedAtMs: batch[0].detectedAtMs + 1 },
  ];
  for (const f of forgeries) denied(await ingest(session, [{ ...batch[0], ...f }, batch[1]], originalProof));
  assert.equal((await db.collection('attendance_events').where('employeeUid', '==', e.uid).get()).size, 0);

  const proof = proofFor(dev, e.uid, batch);
  const good = await ingest(session, batch, proof);
  assert.deepEqual(good.data.results.map((x: { outcome: string }) => x.outcome), ['accepted', 'accepted']);
  // replay of the very same signed batch is idempotent (alreadyAccepted), never a duplicate
  const replay = await ingest(session, [batch[1], batch[0]], proof);
  assert.deepEqual(replay.data.results.map((x: { outcome: string }) => x.outcome), ['alreadyAccepted', 'alreadyAccepted']);
  assert.equal((await db.collection('attendance_events').where('employeeUid', '==', e.uid).get()).size, 2);
});

test('ingestion: a revocation applies to the very next request', async () => {
  const { a, e, dev, session } = await enrolled();
  assert.equal((await ingestSigned(session, dev, e.uid, [eventPayload(e.uid, { officeConfigVersion: 1 })])).data.results[0].outcome, 'accepted');
  await callFn('adminRevokeDevice', { uid: e.uid, reason: 'Lost phone' }, a.token);
  const revokedAt = (await db.doc(`employee_devices/${e.uid}/periods/1`).get()).data()!.revokedAt.toMillis() as number;
  const post = [eventPayload(e.uid, { officeConfigVersion: 1, detectedAtMs: revokedAt })];
  const r = await ingestSigned(session, dev, e.uid, post);
  assert.equal(r.data.results[0].outcome, 'rejected');
  assert.equal(r.data.results[0].code, 'DEVICE_NOT_AUTHORIZED');
  assert.equal((await db.doc(`attendance_events/${post[0].id}`).get()).exists, false);
});

test('ingestion late flush: before the replacement => accepted FLAGGED (never verified); at/after the boundary rejected; audit once per request; proof by the OLD key required', async () => {
  const { a, e, dev, session } = await enrolled();
  const nd = newDevice('Replacement');
  const req = await change(e, nd);
  await callFn('adminReviewDeviceChange', { requestId: req.data.requestId, decision: 'approve', reason: 'Replaced' }, a.token);
  const revokedAt = (await db.doc(`employee_devices/${e.uid}/periods/1`).get()).data()!.revokedAt.toMillis() as number;

  const before1 = eventPayload(e.uid, { officeConfigVersion: 1, detectedAtMs: revokedAt - 1, type: 'CHECK_IN' });
  const before2 = eventPayload(e.uid, { officeConfigVersion: 1, detectedAtMs: revokedAt - 5_000, type: 'CHECK_OUT' });
  const atBoundary = eventPayload(e.uid, { officeConfigVersion: 1, detectedAtMs: revokedAt });
  const after = eventPayload(e.uid, { officeConfigVersion: 1, detectedAtMs: revokedAt + 500 });
  const batch = [before1, before2, atBoundary, after];
  assert.equal((await ingest(session, batch)).reason, 'DEVICE_NOT_AUTHORIZED', 'no proof');
  assert.equal((await ingest(session, batch, proofFor(nd, e.uid, batch))).reason, 'DEVICE_NOT_AUTHORIZED', 'proof by the NEW key is not the old device');
  const r = await ingestSigned(session, dev, e.uid, batch);
  assert.equal(r.status, 200, r.raw);
  const out = r.data.results;
  assert.deepEqual(out.map((x: { outcome: string }) => x.outcome), ['accepted', 'accepted', 'rejected', 'rejected']);
  assert.equal(out[0].code, 'ACCEPTED_FLAGGED');
  assert.ok(out[0].flags.includes('LATE_UPLOAD_AFTER_DEVICE_REVOCATION'));
  assert.equal(out[2].code, 'DEVICE_NOT_AUTHORIZED');
  assert.equal(out[3].code, 'DEVICE_NOT_AUTHORIZED');
  const stored = (await db.doc(`attendance_events/${before1.id}`).get()).data()!;
  assert.equal(stored.validationStatus, 'FLAGGED');
  assert.ok(stored.validationFlags.includes('LATE_UPLOAD_AFTER_DEVICE_REVOCATION'));
  assert.equal((await db.doc(`attendance_events/${atBoundary.id}`).get()).exists, false);
  assert.equal((await db.doc(`attendance_events/${after.id}`).get()).exists, false);
  const lates = (await db.collection('device_audit').doc(e.uid).collection('events').where('type', '==', 'late_upload_flagged').get()).docs;
  assert.equal(lates.length, 1);
  assert.equal(lates[0].data().details.count, 2);

  const retry = await ingestSigned(session, dev, e.uid, [before1]);
  assert.equal(retry.data.results[0].outcome, 'alreadyAccepted');
  assert.equal((await db.collection('device_audit').doc(e.uid).collection('events').where('type', '==', 'late_upload_flagged').get()).size, 1);

  const ns = await sessionFrom((await complete(e, nd)).res.data.customToken);
  const good = await ingestSigned(ns, nd, e.uid, [eventPayload(e.uid, { officeConfigVersion: 1 })]);
  assert.equal(good.data.results[0].code, 'ACCEPTED');
  assert.equal((await ingest(e.token, [eventPayload(e.uid, { officeConfigVersion: 1, detectedAtMs: revokedAt - 10_000 })])).reason, 'DEVICE_NOT_AUTHORIZED');
});

// ---------------------------------------------------------------- admin rollback proof (device_revoked flag clearing)
test('completeDeviceAuth: adminRollback only after an audited admin disable; never for missing registry, never-enabled or tampered registry', async () => {
  const { a, e, dev } = await enrolled();
  // never-enabled employee: unrestricted WITHOUT proof
  const free = await employee();
  const f = await complete(free, newDevice());
  assert.equal(f.res.data.state, 'unrestricted');
  assert.equal(f.res.data.adminRollback, undefined);

  // enforced: authorized has no rollback field; restricted neither
  const ok = await complete(e, dev);
  assert.equal(ok.res.data.state, 'authorized');
  assert.equal(ok.res.data.adminRollback, undefined);

  // registry deleted while the marker exists: inconsistent, NOT unrestricted and no proof
  const saved = await registry(e.uid);
  await db.doc(`employee_devices/${e.uid}`).delete();
  const inc = await complete(e, dev);
  assert.equal(inc.res.reason, 'DEVICE_BINDING_INCONSISTENT');
  assert.equal(inc.res.data?.state, undefined);
  await db.doc(`employee_devices/${e.uid}`).set(saved);

  // audited disable => unrestricted WITH the audit id and time
  assert.equal((await callFn('adminDisableDeviceBinding', { uid: e.uid, reason: 'Pilot rollback' }, a.token)).status, 200);
  const disabledAudit = (await db.collection('device_audit').doc(e.uid).collection('events').where('type', '==', 'enforcement_disabled').get()).docs;
  assert.equal(disabledAudit.length, 1);
  const rb = await complete(e, dev);
  assert.equal(rb.res.data.state, 'unrestricted');
  assert.equal(rb.res.data.adminRollback.auditId, disabledAudit[0].id);
  assert.equal(rb.res.data.adminRollback.atMs, disabledAudit[0].data().atServer.toMillis());

  // a manual edit of the registry after the disable voids the proof (marker absent, but not an audited state any more)
  await db.doc(`employee_devices/${e.uid}`).update({ updatedAt: Timestamp.fromMillis(Date.now() + 60_000) });
  const edited = await complete(e, dev);
  assert.equal(edited.res.data.state, 'unrestricted');
  assert.equal(edited.res.data.adminRollback, undefined);

  // registry gone entirely after the disable: unrestricted without proof
  await db.doc(`employee_devices/${e.uid}`).delete();
  const gone = await complete(e, dev);
  assert.equal(gone.res.data.state, 'unrestricted');
  assert.equal(gone.res.data.adminRollback, undefined);
});

// ---------------------------------------------------------------- challenge expiry independent of TTL deletion
test('device_challenges.expiresAt is a Firestore Timestamp and an expired, undeleted challenge is unusable', async () => {
  const e = await employee();
  const fresh = await begin(e);
  const stored = (await db.collection('device_challenges').doc(fresh.challengeId).get()).data()!;
  assert.ok(stored.expiresAt instanceof Timestamp, 'TTL policies only act on Timestamp fields');
  assert.ok(stored.createdAt instanceof Timestamp);
  assert.ok(stored.expiresAt.toMillis() > Date.now());

  // age it past its expiry WITHOUT deleting it (TTL deletion can lag by 24h+): the document still exists
  await db.collection('device_challenges').doc(fresh.challengeId).update({ expiresAt: Timestamp.fromMillis(Date.now() - 1_000) });
  assert.equal((await db.collection('device_challenges').doc(fresh.challengeId).get()).exists, true);
  const d = newDevice();
  const payload = signedPayload('auth', e.uid, fresh.challengeId, fresh.nonce, fpOf(d));
  const r = await callFn('completeDeviceAuth', { challengeId: fresh.challengeId, publicKey: d.pub, signature: signWith(d, payload), metadata: meta(d) }, e.token);
  assert.equal(r.status === 200, false);
  assert.equal(r.reason, 'challenge_expired');
  const q = await callFn('requestDeviceChange', { challengeId: fresh.challengeId, publicKey: d.pub, signature: signWith(d, signedPayload('change', e.uid, fresh.challengeId, fresh.nonce, fpOf(d))), metadata: meta(d) }, e.token);
  assert.equal(q.reason, 'challenge_expired');
  assert.equal((await db.collection('device_challenges').doc(fresh.challengeId).get()).data()!.usedAt, null, 'an expired challenge is never consumed');
});

// ---------------------------------------------------------------- admin identity in the history
test('adminListDeviceHistory returns the acting administrator fullName as byName (no employeeId/role/email)', async () => {
  const { a, e } = await enrolled();
  await callFn('adminRevokeDevice', { uid: e.uid, reason: 'Lost phone' }, a.token);
  const h = await callFn('adminListDeviceHistory', { uid: e.uid }, a.token);
  assert.equal(h.status, 200, h.raw);
  const adminName = (await db.doc(`users/${a.uid}`).get()).data()!.fullName as string;
  const revoked = h.data.events.find((x: { type: string }) => x.type === 'revoked');
  assert.equal(revoked.byName, adminName);
  assert.equal(revoked.byRole, 'admin');
  for (const ev of h.data.events.filter((x: { byRole: string }) => x.byRole !== 'admin')) assert.equal(ev.byName, null);
  assert.equal(JSON.stringify(h.data).includes(a.email), false);
  assert.equal(Object.keys(revoked).some((k) => ['employeeId', 'role', 'email'].includes(k)), false);
  // an admin whose profile has no name resolves to null (UI falls back to "administrator")
  await db.doc(`users/${a.uid}`).update({ fullName: '' });
  const h2 = await callFn('adminListDeviceHistory', { uid: e.uid }, a.token);
  assert.equal(h2.data.events.find((x: { type: string }) => x.type === 'revoked').byName, null);
});
