import { randomBytes } from 'node:crypto';
import type { Auth } from 'firebase-admin/auth';
import { Timestamp, type DocumentData } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';
import { nowOf, type BaseDeps } from '../core/runtime';
import { wellFormed } from './authorize';
import { parsePublicKey, signedPayload, verifySignature, type DeviceAction, type ParsedPublicKey } from './crypto';
import {
  auditCollection, BEGIN_LIMIT, BEGIN_WINDOW_MS, BLOCKED_AUDIT_INTERVAL_MS, CHALLENGES, CHALLENGE_TTL_MS, CHANGE_REQUESTS_PER_DAY, DEVICE_LIMITS, REQUESTS,
  MAX_CODE_ATTEMPTS, TX_OPTIONS, boundedText, codeMatches, codeRef, enforcementRef, idOf, ms, optionalBool, parseMetadata, periodRef, reasonOf, registryRef, strictObject, writeAudit, type DeviceMetadata,
} from './model';

export interface DeviceDeps extends BaseDeps {
  auth: Auth;
}

const limitRef = (db: BaseDeps['db'], uid: string) => db.collection(DEVICE_LIMITS).doc(uid);

// ---------------------------------------------------------------- beginDeviceAuth
export async function beginDeviceAuth(deps: DeviceDeps, uid: string, data: unknown) {
  strictObject(data, []);
  const now = nowOf(deps);
  const nowMs = now.getTime();
  const nonce = randomBytes(32).toString('base64url');
  const chRef = deps.db.collection(CHALLENGES).doc();
  const lRef = limitRef(deps.db, uid);
  await deps.db.runTransaction(async (tx) => {
    const cur = (await tx.get(lRef)).data() ?? {};
    const inWindow = typeof cur.beginWindowStartMs === 'number' && nowMs - cur.beginWindowStartMs < BEGIN_WINDOW_MS;
    const count = (inWindow ? (cur.beginCount as number) : 0) + 1;
    if (count > BEGIN_LIMIT) throw new AppError('resource-exhausted', 'rate_limited', 'Too many requests. Try again later.');
    tx.set(lRef, { beginWindowStartMs: inWindow ? cur.beginWindowStartMs : nowMs, beginCount: count }, { merge: true });
    tx.create(chRef, {
      uid, nonce, createdAt: Timestamp.fromDate(now), expiresAt: Timestamp.fromMillis(nowMs + CHALLENGE_TTL_MS), usedAt: null,
    });
  }, TX_OPTIONS);
  return { challengeId: chRef.id, nonce, expiresAtMs: nowMs + CHALLENGE_TTL_MS };
}

// ---------------------------------------------------------------- proof of possession
interface Proof {
  challengeId: string;
  key: ParsedPublicKey;
}

/**
 * Validates the shape, the challenge (exists, this uid, unused, unexpired) and the signature. The challenge is consumed
 * again (authoritatively) inside the caller's transaction; a wrong signature burns it (best effort).
 */
async function verifyProof(deps: DeviceDeps, uid: string, action: DeviceAction, o: Record<string, unknown>): Promise<Proof> {
  const challengeId = idOf(o.challengeId, 'invalid_challenge');
  const key = parsePublicKey(o.publicKey);
  const ref = deps.db.collection(CHALLENGES).doc(challengeId);
  const d = (await ref.get()).data();
  const bad = () => new AppError('failed-precondition', 'challenge_invalid', 'The sign-in challenge is not valid. Please try again.');
  if (!d || d.uid !== uid) throw bad();
  if (d.usedAt) throw bad();
  if (!(d.expiresAt instanceof Timestamp) || d.expiresAt.toMillis() <= nowOf(deps).getTime()) {
    throw new AppError('failed-precondition', 'challenge_expired', 'The sign-in challenge expired. Please try again.');
  }
  const payload = signedPayload(action, uid, challengeId, String(d.nonce), key.fingerprint);
  if (!verifySignature(key.key, payload, o.signature)) {
    await ref.update({ usedAt: Timestamp.fromDate(nowOf(deps)) }).catch(() => undefined);
    throw new AppError('permission-denied', 'invalid_signature', 'Device verification failed.');
  }
  return { challengeId, key };
}

function consumeChallenge(tx: FirebaseFirestore.Transaction, snap: FirebaseFirestore.DocumentSnapshot, uid: string, now: Timestamp): void {
  const d = snap.data();
  if (!d || d.uid !== uid || d.usedAt || !(d.expiresAt instanceof Timestamp) || d.expiresAt.toMillis() <= now.toMillis()) {
    throw new AppError('failed-precondition', 'challenge_invalid', 'The sign-in challenge is not valid. Please try again.');
  }
  tx.update(snap.ref, { usedAt: now });
}

const deviceView = (d: DocumentData) => ({
  manufacturer: d.manufacturer, model: d.model, androidVersion: d.androidVersion, appVersion: d.appVersion,
  registeredAtMs: ms(d.registeredAt), attested: d.attested === true,
});

type Restricted = 'OTHER_DEVICE_REGISTERED' | 'ENROLLMENT_CODE_REQUIRED' | 'ENROLLMENT_CODE_INVALID';

type Outcome =
  | { state: 'unrestricted'; adminRollback?: { auditId: string; atMs: number } }
  | { state: 'authorized'; authVersion: number; device: ReturnType<typeof deviceView>; firstRegistration: boolean }
  | { state: 'restricted'; reason: Restricted; registeredDevice: { manufacturer: string; model: string; registeredAtMs: number | null } | null;
      pendingRequest: { id: string; status: string; createdAtMs: number | null } | null };

/**
 * Server-side proof that binding was removed by the explicit audited admin action (never by a missing/edited registry):
 * the marker is gone (caller checked), the registry exists with `enforced === false`, the latest `enforcement_disabled` audit
 * event is not older than the registry's last update (the disable itself writes both with one timestamp; any later edit of
 * the registry voids the proof) and no `enforcement_enabled` event is newer than that disable.
 */
async function findAdminRollback(
  tx: FirebaseFirestore.Transaction, db: BaseDeps['db'], uid: string, reg: DocumentData | undefined,
): Promise<{ auditId: string; atMs: number } | undefined> {
  const snap = await tx.get(auditCollection(db, uid).where('type', 'in', ['enforcement_disabled', 'enforcement_enabled']));
  if (!reg || reg.enforced !== false || !(reg.updatedAt instanceof Timestamp)) return undefined;
  let disabled: { id: string; atMs: number } | null = null;
  let enabledAtMs = 0;
  for (const d of snap.docs) {
    const at = ms(d.data().atServer);
    if (at === null) continue;
    if (d.data().type === 'enforcement_disabled') {
      if (!disabled || at > disabled.atMs) disabled = { id: d.id, atMs: at };
    } else if (at > enabledAtMs) enabledAtMs = at;
  }
  if (!disabled || disabled.atMs < reg.updatedAt.toMillis() || enabledAtMs > disabled.atMs) return undefined;
  return { auditId: disabled.id, atMs: disabled.atMs };
}

// ---------------------------------------------------------------- completeDeviceAuth
export async function completeDeviceAuth(deps: DeviceDeps, uid: string, data: unknown) {
  const o = strictObject(data, ['challengeId', 'publicKey', 'signature', 'metadata', 'attested', 'enrollmentCode'], ['challengeId', 'publicKey', 'signature', 'metadata']);
  const meta = parseMetadata(o.metadata);
  const attested = optionalBool(o.attested, 'invalid_attested');
  const code = o.enrollmentCode === undefined ? null : boundedText(o.enrollmentCode, 1, 32, 'invalid_enrollment_code');
  const proof = await verifyProof(deps, uid, 'auth', o);
  const fp = proof.key.fingerprint;

  const now = Timestamp.fromDate(nowOf(deps));
  const nowMs = now.toMillis();
  const rRef = registryRef(deps.db, uid);
  const cRef = deps.db.collection(CHALLENGES).doc(proof.challengeId);
  const lRef = limitRef(deps.db, uid);
  const kRef = codeRef(deps.db, uid);
  const mRef = enforcementRef(deps.db, uid);

  const outcome = await deps.db.runTransaction(async (tx): Promise<Outcome> => {
    const chSnap = await tx.get(cRef);
    const regSnap = await tx.get(rRef);
    const marker = await tx.get(mRef);
    const lim = (await tx.get(lRef)).data() ?? {};
    const codeSnap = await tx.get(kRef);
    const reg = regSnap.data();
    // All reads happen before the first write (Firestore transaction rule).
    let pending: { id: string; status: string; createdAtMs: number | null } | null = null;
    if (reg && typeof reg.pendingRequestId === 'string') {
      const p = await tx.get(deps.db.collection(REQUESTS).doc(reg.pendingRequestId));
      const pd = p.data();
      if (pd && pd.uid === uid && pd.status === 'pending') pending = { id: p.id, status: 'pending', createdAtMs: ms(pd.createdAt) };
    }
    const unrestricted = !marker.exists && (!reg || reg.enforced !== true);
    // Rollback proof (read BEFORE the first write): only an audited admin disable, newer than the registry's last state.
    const rollback = unrestricted ? await findAdminRollback(tx, deps.db, uid, reg) : undefined;
    consumeChallenge(tx, chSnap, uid, now);
    if (unrestricted) return rollback ? { state: 'unrestricted', adminRollback: rollback } : { state: 'unrestricted' };
    // Fail closed: enforcement exists but the registry cannot be trusted.
    if (!wellFormed(reg)) throw new AppError('failed-precondition', 'DEVICE_BINDING_INCONSISTENT', 'Device registration needs administrator attention.');

    const status = reg.status;
    const authVersion = reg.authVersion;
    const active = reg.active as DocumentData | null;

    const restrict = (reason: Restricted): Outcome => {
      const last = typeof lim.lastBlockedAuditAtMs === 'number' ? lim.lastBlockedAuditAtMs : 0;
      if (nowMs - last >= BLOCKED_AUDIT_INTERVAL_MS) {
        tx.set(lRef, { lastBlockedAuditAtMs: nowMs }, { merge: true });
        writeAudit(tx, deps.db, uid, now, 'authenticated_blocked', {
          byUid: uid, byRole: 'employee', fingerprint: fp, details: { reason, manufacturer: meta.manufacturer, model: meta.model },
        });
      }
      return {
        state: 'restricted', reason, pendingRequest: pending,
        registeredDevice: reason === 'OTHER_DEVICE_REGISTERED' && active
          ? { manufacturer: active.manufacturer, model: active.model, registeredAtMs: ms(active.registeredAt) } : null,
      };
    };

    if (status === 'active' && active) {
      if (active.fingerprint === fp) {
        tx.update(rRef, {
          'active.lastAuthenticatedAt': now, 'active.androidVersion': meta.androidVersion, 'active.appVersion': meta.appVersion,
          'active.attested': attested || active.attested === true, updatedAt: now,
        });
        return { state: 'authorized', authVersion, firstRegistration: false, device: deviceView({ ...active, ...meta }) };
      }
      return restrict('OTHER_DEVICE_REGISTERED');
    }

    // No registered device: ONLY an administrator-issued, single-use enrollment code registers one.
    if (code === null) return restrict('ENROLLMENT_CODE_REQUIRED');
    const rec = codeSnap.data();
    const live = !!rec && typeof rec.hash === 'string' && typeof rec.salt === 'string' && !rec.usedAt && !rec.burnedAt
      && rec.expiresAt instanceof Timestamp && rec.expiresAt.toMillis() > nowMs;
    // Always hash and compare (constant time) so valid/invalid records are not distinguishable by timing.
    const match = codeMatches(code, live ? rec!.salt : 'x', live ? rec!.hash : '00'.repeat(32));
    if (!live) return restrict('ENROLLMENT_CODE_INVALID');
    if (!match) {
      const attempts = (typeof rec!.attempts === 'number' ? rec!.attempts : 0) + 1;
      tx.update(kRef, attempts >= MAX_CODE_ATTEMPTS ? { attempts, burnedAt: now } : { attempts });
      if (attempts >= MAX_CODE_ATTEMPTS) tx.update(rRef, { enrollment: null, updatedAt: now });
      return restrict('ENROLLMENT_CODE_INVALID');
    }

    const newVersion = authVersion + 1;
    const device = {
      fingerprint: fp, publicKey: proof.key.publicKeyB64, ...meta, registeredAt: now, lastAuthenticatedAt: now, attested, registeredVia: 'admin_enrollment',
    };
    tx.update(rRef, { status: 'active', authVersion: newVersion, active: device, enrollment: null, updatedAt: now });
    tx.update(kRef, { usedAt: now, hash: null, salt: null });
    tx.create(periodRef(deps.db, uid, newVersion), {
      fingerprint: fp, publicKey: proof.key.publicKeyB64, authVersion: newVersion, effectiveFrom: now, revokedAt: null, revokedReason: null, revokedBy: null,
      metadata: { ...meta, attested, registeredVia: 'admin_enrollment' },
    });
    writeAudit(tx, deps.db, uid, now, 'registered', { byUid: uid, byRole: 'employee', fingerprint: fp, details: { registeredVia: 'admin_enrollment', ...meta, attested } });
    writeAudit(tx, deps.db, uid, now, 'enrollment_consumed', { byUid: uid, byRole: 'employee', fingerprint: fp, details: { openedBy: rec!.openedBy ?? null } });
    return { state: 'authorized', authVersion: newVersion, firstRegistration: true, device: deviceView(device) };
  }, TX_OPTIONS);

  if (outcome.state !== 'authorized') return outcome;
  // Developer claims live only on the session created from THIS token (device-scoped; see docs).
  const customToken = await deps.auth.createCustomToken(uid, { dev: fp, dv: outcome.authVersion });
  return { ...outcome, customToken };
}

// ---------------------------------------------------------------- requestDeviceChange
export async function requestDeviceChange(deps: DeviceDeps, uid: string, data: unknown) {
  const o = strictObject(data, ['challengeId', 'publicKey', 'signature', 'metadata', 'reason', 'attested'], ['challengeId', 'publicKey', 'signature', 'metadata']);
  const meta: DeviceMetadata = parseMetadata(o.metadata);
  const attested = optionalBool(o.attested, 'invalid_attested');
  const reason = o.reason === undefined ? null : reasonOf(o.reason);
  const proof = await verifyProof(deps, uid, 'change', o);
  const fp = proof.key.fingerprint;

  const now = Timestamp.fromDate(nowOf(deps));
  const rRef = registryRef(deps.db, uid);
  const cRef = deps.db.collection(CHALLENGES).doc(proof.challengeId);
  const lRef = limitRef(deps.db, uid);
  const reqRef = deps.db.collection(REQUESTS).doc();
  const day = now.toDate().toISOString().slice(0, 10);

  await deps.db.runTransaction(async (tx) => {
    const chSnap = await tx.get(cRef);
    const regSnap = await tx.get(rRef);
    const lim = (await tx.get(lRef)).data() ?? {};
    consumeChallenge(tx, chSnap, uid, now);
    const reg = regSnap.data();
    if (!regSnap.exists || !reg || reg.enforced !== true) {
      throw new AppError('failed-precondition', 'binding_not_enabled', 'Device registration is not required for this account.');
    }
    const active = reg.active as DocumentData | null;
    if (reg.status !== 'active' || !active) {
      throw new AppError('failed-precondition', 'no_registered_device', 'No device is registered. Ask your administrator.');
    }
    if (active.fingerprint === fp) throw new AppError('failed-precondition', 'already_registered_device', 'This device is already registered.');
    if (typeof reg.pendingRequestId === 'string') throw new AppError('already-exists', 'ALREADY_PENDING', 'A device change request is already pending.');
    const used = lim.changeDayKey === day ? (lim.changeCount as number) : 0;
    if (used >= CHANGE_REQUESTS_PER_DAY) throw new AppError('resource-exhausted', 'rate_limited', 'Too many requests. Try again tomorrow.');

    tx.set(lRef, { changeDayKey: day, changeCount: used + 1 }, { merge: true });
    tx.create(reqRef, {
      uid, status: 'pending', existingFingerprint: active.fingerprint, authVersionAtRequest: reg.authVersion,
      requested: { fingerprint: fp, publicKey: proof.key.publicKeyB64, ...meta, attested },
      reason, createdAt: now, decidedAt: null, decidedBy: null, decisionReason: null,
    });
    tx.update(rRef, { pendingRequestId: reqRef.id, lastRequestId: reqRef.id, updatedAt: now });
    writeAudit(tx, deps.db, uid, now, 'change_requested', {
      byUid: uid, byRole: 'employee', fingerprint: fp, details: { requestId: reqRef.id, manufacturer: meta.manufacturer, model: meta.model },
    });
  }, TX_OPTIONS);
  return { requestId: reqRef.id, status: 'pending' as const, createdAtMs: now.toMillis() };
}

// ---------------------------------------------------------------- cancelDeviceChange / status
export async function cancelDeviceChange(deps: DeviceDeps, uid: string, data: unknown) {
  const o = strictObject(data, ['requestId'], ['requestId']);
  const requestId = idOf(o.requestId, 'invalid_request_id');
  const now = Timestamp.fromDate(nowOf(deps));
  const rRef = registryRef(deps.db, uid);
  const reqRef = deps.db.collection(REQUESTS).doc(requestId);
  await deps.db.runTransaction(async (tx) => {
    const reqSnap = await tx.get(reqRef);
    const regSnap = await tx.get(rRef);
    const rd = reqSnap.data();
    // Someone else's (or a missing) request is reported identically: no information leaks.
    if (!rd || rd.uid !== uid) throw new AppError('not-found', 'request_not_found', 'Request not found.');
    if (rd.status !== 'pending') throw new AppError('failed-precondition', 'request_not_pending', 'The request is no longer pending.');
    tx.update(reqRef, { status: 'cancelled', decidedAt: now, decidedBy: uid, decisionReason: 'cancelled by employee' });
    if (regSnap.data()?.pendingRequestId === requestId) tx.update(rRef, { pendingRequestId: null, updatedAt: now });
    writeAudit(tx, deps.db, uid, now, 'change_cancelled', { byUid: uid, byRole: 'employee', details: { requestId } });
  }, TX_OPTIONS);
  return { requestId, status: 'cancelled' as const };
}

export async function getDeviceChangeStatus(deps: DeviceDeps, uid: string, data: unknown) {
  strictObject(data, []);
  const reg = (await registryRef(deps.db, uid).get()).data();
  const id = reg?.lastRequestId;
  if (typeof id !== 'string') return { request: null };
  const d = (await deps.db.collection(REQUESTS).doc(id).get()).data();
  if (!d || d.uid !== uid) return { request: null };
  return {
    request: {
      id, status: d.status, createdAtMs: ms(d.createdAt), decidedAtMs: ms(d.decidedAt),
      decisionReason: d.status === 'rejected' || d.status === 'approved' ? d.decisionReason ?? null : null,
    },
  };
}
