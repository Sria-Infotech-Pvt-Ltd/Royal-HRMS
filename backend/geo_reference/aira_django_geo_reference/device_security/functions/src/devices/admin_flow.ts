import { Timestamp, type DocumentData, type Transaction } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';
import { nowOf, type BaseDeps } from '../core/runtime';
import {
  AUDIT, REQUESTS, TX_OPTIONS, codeRef, enforcementRef, hashCode, idOf, ms, newEnrollmentCode, newSalt, periodRef, reasonOf, registryRef, shortFingerprint,
  strictObject, windowHoursOf, writeAudit,
} from './model';

type Db = BaseDeps['db'];

async function requireEmployeeTarget(db: Db, uid: string): Promise<void> {
  const d = (await db.collection('users').doc(uid).get()).data();
  if (!d || d.role !== 'employee') throw new AppError('not-found', 'employee_not_found', 'Employee not found.');
}

const needReg = (reg: DocumentData | undefined): DocumentData => {
  if (!reg || reg.enforced !== true) throw new AppError('failed-precondition', 'binding_not_enabled', 'Device registration is not enabled for this employee.');
  return reg;
};

/** Closes the active period (server time) and marks the registry revoked. Caller has done ALL its reads already. */
function revokeWrites(tx: Transaction, db: Db, uid: string, reg: DocumentData, now: Timestamp, adminUid: string, reason: string, pending: DocumentData | null) {
  const active = reg.active as DocumentData;
  const newVersion = (reg.authVersion as number) + 1;
  tx.set(periodRef(db, uid, reg.authVersion), { revokedAt: now, revokedReason: reason, revokedBy: adminUid }, { merge: true });
  tx.update(registryRef(db, uid), { status: 'revoked', active: null, authVersion: newVersion, enrollment: null, pendingRequestId: null, updatedAt: now });
  if (pending && typeof reg.pendingRequestId === 'string') {
    tx.update(db.collection(REQUESTS).doc(reg.pendingRequestId), {
      status: 'cancelled', decidedAt: now, decidedBy: adminUid, decisionReason: 'superseded by device revocation',
    });
  }
  writeAudit(tx, db, uid, now, 'revoked', {
    byUid: adminUid, byRole: 'admin', fingerprint: active.fingerprint, details: { reason, authVersion: newVersion },
  });
}

async function readPending(tx: Transaction, db: Db, reg: DocumentData | undefined): Promise<DocumentData | null> {
  if (!reg || typeof reg.pendingRequestId !== 'string') return null;
  const s = await tx.get(db.collection(REQUESTS).doc(reg.pendingRequestId));
  const d = s.data();
  return d && d.status === 'pending' ? d : null;
}

// ---------------------------------------------------------------- enable / disable
export async function adminEnableDeviceBinding(deps: BaseDeps, adminUid: string, data: unknown) {
  const o = strictObject(data, ['uid'], ['uid']);
  const uid = idOf(o.uid, 'invalid_uid');
  await requireEmployeeTarget(deps.db, uid);
  const now = Timestamp.fromDate(nowOf(deps));
  const rRef = registryRef(deps.db, uid);
  const mRef = enforcementRef(deps.db, uid);
  await deps.db.runTransaction(async (tx) => {
    const snap = await tx.get(rRef);
    const marker = await tx.get(mRef);
    const reg = snap.data();
    if (snap.exists && reg?.enforced === true && marker.exists) throw new AppError('already-exists', 'already_enabled', 'Device registration is already enabled.');
    if (snap.exists && reg) {
      // Re-enabling (or repairing a marker-less registry): keep the existing device state.
      tx.update(rRef, { enforced: true, updatedAt: now });
    } else {
      tx.create(rRef, {
        enforced: true, status: 'unenrolled', authVersion: 0, enrollment: null, active: null,
        pendingRequestId: null, lastRequestId: null, createdAt: now, updatedAt: now,
      });
    }
    // Immutable fail-closed marker: only adminDisableDeviceBinding removes it.
    if (!marker.exists) tx.create(mRef, { enabledAt: now, enabledBy: adminUid });
    writeAudit(tx, deps.db, uid, now, 'enforcement_enabled', { byUid: adminUid, byRole: 'admin', details: {} });
  }, TX_OPTIONS);
  return { uid, enforced: true, status: 'unenrolled' as const };
}

/** The explicit, audited rollback: removes enforcement (marker deleted, registry kept with enforced=false). */
export async function adminDisableDeviceBinding(deps: BaseDeps, adminUid: string, data: unknown) {
  const o = strictObject(data, ['uid', 'reason'], ['uid', 'reason']);
  const uid = idOf(o.uid, 'invalid_uid');
  const reason = reasonOf(o.reason);
  const now = Timestamp.fromDate(nowOf(deps));
  const rRef = registryRef(deps.db, uid);
  const mRef = enforcementRef(deps.db, uid);
  await deps.db.runTransaction(async (tx) => {
    const snap = await tx.get(rRef);
    const marker = await tx.get(mRef);
    const code = await tx.get(codeRef(deps.db, uid));
    if (!snap.exists && !marker.exists) throw new AppError('failed-precondition', 'binding_not_enabled', 'Device registration is not enabled for this employee.');
    if (snap.exists) tx.update(rRef, { enforced: false, enrollment: null, updatedAt: now });
    if (marker.exists) tx.delete(mRef);
    if (code.exists) tx.delete(code.ref);
    writeAudit(tx, deps.db, uid, now, 'enforcement_disabled', { byUid: adminUid, byRole: 'admin', details: { reason } });
  }, TX_OPTIONS);
  return { uid, enforced: false };
}

// ---------------------------------------------------------------- review
export async function adminReviewDeviceChange(deps: BaseDeps, adminUid: string, data: unknown) {
  const o = strictObject(data, ['requestId', 'decision', 'reason'], ['requestId', 'decision', 'reason']);
  const requestId = idOf(o.requestId, 'invalid_request_id');
  if (o.decision !== 'approve' && o.decision !== 'reject') throw new AppError('invalid-argument', 'invalid_decision', 'Please check the request.');
  const decision = o.decision;
  const reason = reasonOf(o.reason);
  const now = Timestamp.fromDate(nowOf(deps));
  const reqRef = deps.db.collection(REQUESTS).doc(requestId);

  const result = await deps.db.runTransaction(async (tx) => {
    const reqSnap = await tx.get(reqRef);
    const rd = reqSnap.data();
    if (!rd) throw new AppError('not-found', 'request_not_found', 'Request not found.');
    const uid = rd.uid as string;
    const rRef = registryRef(deps.db, uid);
    const reg = (await tx.get(rRef)).data();
    if (rd.status !== 'pending') throw new AppError('failed-precondition', 'request_not_pending', 'The request is no longer pending.');
    const requested = rd.requested as DocumentData;

    if (decision === 'reject') {
      tx.update(reqRef, { status: 'rejected', decidedAt: now, decidedBy: adminUid, decisionReason: reason });
      if (reg?.pendingRequestId === requestId) tx.update(rRef, { pendingRequestId: null, updatedAt: now });
      writeAudit(tx, deps.db, uid, now, 'change_rejected', { byUid: adminUid, byRole: 'admin', fingerprint: requested.fingerprint, details: { requestId, reason } });
      return { uid, requestId, status: 'rejected' as const };
    }

    const r = needReg(reg);
    if (r.pendingRequestId !== requestId || r.authVersion !== rd.authVersionAtRequest) {
      throw new AppError('failed-precondition', 'request_stale', 'The registered device changed since this request. Reject it and ask for a new one.');
    }
    const active = r.active as DocumentData | null;
    const newVersion = (r.authVersion as number) + 1;
    if (active) {
      tx.set(periodRef(deps.db, uid, r.authVersion), { revokedAt: now, revokedReason: `replaced: ${reason}`, revokedBy: adminUid }, { merge: true });
    }
    const device = {
      fingerprint: requested.fingerprint, publicKey: requested.publicKey, manufacturer: requested.manufacturer, model: requested.model,
      androidVersion: requested.androidVersion, appVersion: requested.appVersion, registeredAt: now, lastAuthenticatedAt: null,
      attested: requested.attested === true, registeredVia: 'admin_approval',
    };
    tx.update(rRef, { status: 'active', active: device, authVersion: newVersion, enrollment: null, pendingRequestId: null, updatedAt: now });
    tx.create(periodRef(deps.db, uid, newVersion), {
      fingerprint: requested.fingerprint, publicKey: requested.publicKey, authVersion: newVersion, effectiveFrom: now, revokedAt: null, revokedReason: null, revokedBy: null,
      metadata: { manufacturer: requested.manufacturer, model: requested.model, androidVersion: requested.androidVersion, appVersion: requested.appVersion, registeredVia: 'admin_approval' },
    });
    tx.update(reqRef, { status: 'approved', decidedAt: now, decidedBy: adminUid, decisionReason: reason });
    writeAudit(tx, deps.db, uid, now, 'change_approved', {
      byUid: adminUid, byRole: 'admin', fingerprint: requested.fingerprint,
      details: { requestId, reason, previousFingerprintShort: shortFingerprint(active?.fingerprint), authVersion: newVersion },
    });
    return { uid, requestId, status: 'approved' as const };
  }, TX_OPTIONS);
  return result;
}

// ---------------------------------------------------------------- revoke / enrollment / change
export async function adminRevokeDevice(deps: BaseDeps, adminUid: string, data: unknown) {
  const o = strictObject(data, ['uid', 'reason'], ['uid', 'reason']);
  const uid = idOf(o.uid, 'invalid_uid');
  const reason = reasonOf(o.reason);
  const now = Timestamp.fromDate(nowOf(deps));
  await deps.db.runTransaction(async (tx) => {
    const reg = needReg((await tx.get(registryRef(deps.db, uid))).data());
    const pending = await readPending(tx, deps.db, reg);
    if (reg.status !== 'active' || !reg.active) throw new AppError('failed-precondition', 'no_active_device', 'No device is registered for this employee.');
    revokeWrites(tx, deps.db, uid, reg, now, adminUid, reason, pending);
  }, TX_OPTIONS);
  return { uid, status: 'revoked' as const };
}

/** Issues a NEW single-use code (replacing any earlier one). Only the salted hash is stored; the plaintext is returned once. */
function openEnrollmentWrites(tx: Transaction, db: Db, uid: string, now: Timestamp, adminUid: string, hours: number, reason: string | null) {
  const expiresAt = Timestamp.fromMillis(now.toMillis() + hours * 3_600_000);
  const code = newEnrollmentCode();
  const salt = newSalt();
  tx.set(codeRef(db, uid), {
    uid, hash: hashCode(code, salt), salt, attempts: 0, createdAt: now, expiresAt, openedBy: adminUid, usedAt: null, burnedAt: null,
  });
  tx.update(registryRef(db, uid), { enrollment: { opensAt: now, expiresAt, openedBy: adminUid }, updatedAt: now });
  writeAudit(tx, db, uid, now, 'enrollment_opened', { byUid: adminUid, byRole: 'admin', details: { windowHours: hours, reason } });
  return { code, expiresAt };
}

export async function adminOpenEnrollment(deps: BaseDeps, adminUid: string, data: unknown) {
  const o = strictObject(data, ['uid', 'windowHours', 'reason'], ['uid']);
  const uid = idOf(o.uid, 'invalid_uid');
  const hours = windowHoursOf(o.windowHours);
  const reason = o.reason === undefined ? null : reasonOf(o.reason);
  const now = Timestamp.fromDate(nowOf(deps));
  const r = await deps.db.runTransaction(async (tx) => {
    const reg = needReg((await tx.get(registryRef(deps.db, uid))).data());
    if (reg.status === 'active') throw new AppError('failed-precondition', 'device_active', 'A device is registered. Use Change Registered Device or Revoke.');
    return openEnrollmentWrites(tx, deps.db, uid, now, adminUid, hours, reason);
  }, TX_OPTIONS);
  return { uid, enrollmentCode: r.code, enrollmentExpiresAtMs: r.expiresAt.toMillis() };
}

export async function adminChangeRegisteredDevice(deps: BaseDeps, adminUid: string, data: unknown) {
  const o = strictObject(data, ['uid', 'reason', 'windowHours'], ['uid', 'reason']);
  const uid = idOf(o.uid, 'invalid_uid');
  const reason = reasonOf(o.reason);
  const hours = windowHoursOf(o.windowHours);
  const now = Timestamp.fromDate(nowOf(deps));
  const r = await deps.db.runTransaction(async (tx) => {
    const reg = needReg((await tx.get(registryRef(deps.db, uid))).data());
    const pending = await readPending(tx, deps.db, reg);
    if (reg.status === 'active' && reg.active) revokeWrites(tx, deps.db, uid, reg, now, adminUid, reason, pending);
    return openEnrollmentWrites(tx, deps.db, uid, now, adminUid, hours, reason);
  }, TX_OPTIONS);
  return { uid, status: 'revoked' as const, enrollmentCode: r.code, enrollmentExpiresAtMs: r.expiresAt.toMillis() };
}

// ---------------------------------------------------------------- reads (admin-shaped)
const requestView = (id: string, d: DocumentData) => ({
  id, uid: d.uid, status: d.status, createdAtMs: ms(d.createdAt), decidedAtMs: ms(d.decidedAt), decidedBy: d.decidedBy ?? null,
  decisionReason: d.decisionReason ?? null, reason: d.reason ?? null,
  existingFingerprintShort: shortFingerprint(d.existingFingerprint),
  requested: {
    manufacturer: d.requested?.manufacturer, model: d.requested?.model, androidVersion: d.requested?.androidVersion,
    appVersion: d.requested?.appVersion, attested: d.requested?.attested === true, fingerprintShort: shortFingerprint(d.requested?.fingerprint),
  },
});

export async function adminGetEmployeeDevice(deps: BaseDeps, _adminUid: string, data: unknown) {
  const o = strictObject(data, ['uid'], ['uid']);
  const uid = idOf(o.uid, 'invalid_uid');
  const reg = (await registryRef(deps.db, uid).get()).data();
  if (!reg) return { enabled: false };
  const a = reg.active as DocumentData | null;
  const e = reg.enrollment as DocumentData | null;
  let pendingRequest: ReturnType<typeof requestView> | null = null;
  if (typeof reg.pendingRequestId === 'string') {
    const s = await deps.db.collection(REQUESTS).doc(reg.pendingRequestId).get();
    if (s.exists && s.data()!.status === 'pending') pendingRequest = requestView(s.id, s.data()!);
  }
  return {
    enabled: true, enforced: reg.enforced === true, status: reg.status, authVersion: reg.authVersion,
    enrollment: e ? { opensAtMs: ms(e.opensAt), expiresAtMs: ms(e.expiresAt) } : null,
    device: a ? {
      manufacturer: a.manufacturer, model: a.model, androidVersion: a.androidVersion, appVersion: a.appVersion,
      registeredAtMs: ms(a.registeredAt), lastAuthenticatedAtMs: ms(a.lastAuthenticatedAt), attested: a.attested === true,
      registeredVia: a.registeredVia, fingerprintShort: shortFingerprint(a.fingerprint),
    } : null,
    pendingRequest,
  };
}

export async function adminListDeviceHistory(deps: BaseDeps, _adminUid: string, data: unknown) {
  const o = strictObject(data, ['uid'], ['uid']);
  const uid = idOf(o.uid, 'invalid_uid');
  const [periods, events, requests] = await Promise.all([
    registryRef(deps.db, uid).collection('periods').orderBy('authVersion', 'desc').limit(50).get(),
    deps.db.collection(AUDIT).doc(uid).collection('events').orderBy('atServer', 'desc').limit(100).get(),
    deps.db.collection(REQUESTS).where('uid', '==', uid).limit(50).get(),
  ]);
  // Administrator display names only (fullName; never employeeId/role/email), resolved server-side for the acting admins.
  const adminUids = new Set<string>();
  for (const e of events.docs) if (e.data().byRole === 'admin' && typeof e.data().byUid === 'string') adminUids.add(e.data().byUid);
  for (const r of requests.docs) if (typeof r.data().decidedBy === 'string' && r.data().decidedBy !== r.data().uid) adminUids.add(r.data().decidedBy);
  const names = new Map<string, string>();
  if (adminUids.size) {
    for (const u of await deps.db.getAll(...[...adminUids].map((a) => deps.db.collection('users').doc(a)))) {
      const n = u.data()?.fullName;
      if (typeof n === 'string' && n.trim()) names.set(u.id, n.trim());
    }
  }
  return {
    periods: periods.docs.map((p) => {
      const d = p.data();
      return {
        authVersion: d.authVersion, fingerprintShort: shortFingerprint(d.fingerprint), effectiveFromMs: ms(d.effectiveFrom), revokedAtMs: ms(d.revokedAt),
        revokedReason: d.revokedReason ?? null, manufacturer: d.metadata?.manufacturer ?? null, model: d.metadata?.model ?? null,
      };
    }),
    events: events.docs.map((p) => {
      const d = p.data();
      return { id: p.id, type: d.type, atMs: ms(d.atServer), byRole: d.byRole, byUid: d.byUid ?? null, byName: d.byRole === 'admin' ? names.get(d.byUid) ?? null : null, fingerprintShort: d.fingerprintShort ?? null, details: d.details ?? {} };
    }),
    requests: requests.docs.map((r) => ({ ...requestView(r.id, r.data()), decidedByName: names.get(r.data().decidedBy) ?? null })).sort((a, b) => (b.createdAtMs ?? 0) - (a.createdAtMs ?? 0)),
  };
}

export async function adminListPendingDeviceChanges(deps: BaseDeps, _adminUid: string, data: unknown) {
  strictObject(data, []);
  const snap = await deps.db.collection(REQUESTS).where('status', '==', 'pending').limit(200).get();
  const rows = snap.docs.map((d) => requestView(d.id, d.data()));
  const users = rows.length ? await deps.db.getAll(...rows.map((r) => deps.db.collection('users').doc(r.uid))) : [];
  const byUid = new Map(users.map((u) => [u.id, u.data()]));
  // The CURRENT registered device of each employee (display metadata only), so reviewers can compare current and requested.
  const regs = rows.length ? await deps.db.getAll(...rows.map((r) => registryRef(deps.db, r.uid))) : [];
  const currentByUid = new Map(
    regs.map((g) => {
      const a = (g.data()?.active ?? null) as DocumentData | null;
      return [
        g.id,
        a
          ? {
              manufacturer: a.manufacturer, model: a.model, androidVersion: a.androidVersion, appVersion: a.appVersion,
              registeredAtMs: ms(a.registeredAt), lastAuthenticatedAtMs: ms(a.lastAuthenticatedAt),
            }
          : null,
      ] as const;
    }),
  );
  return {
    requests: rows
      .map((r) => ({
        ...r,
        employeeName: byUid.get(r.uid)?.fullName ?? null,
        employeeId: byUid.get(r.uid)?.employeeId ?? null,
        current: currentByUid.get(r.uid) ?? null,
      }))
      .sort((a, b) => (a.createdAtMs ?? 0) - (b.createdAtMs ?? 0)),
  };
}
