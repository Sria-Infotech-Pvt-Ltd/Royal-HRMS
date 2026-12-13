import { randomUUID } from 'node:crypto';
import type { Auth } from 'firebase-admin/auth';
import { FieldValue, Timestamp, type Firestore } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';
import { TRANSITIONS, appendTransition, headRef } from './eligibility';
import {
  inputHash,
  validateCreateInput,
  validateSetActiveInput,
  validateUpdateInput,
  type CreateEmployeeInput,
} from '../core/validation';

export const USERS = 'users';
export const RESERVATIONS = 'employee_id_reservations'; // server-only
export const PROVISIONING = 'employee_provisioning'; // server-only
export const LEASE_MS = 60_000;

/** Test seam: `failpoint(name)` may throw to simulate a failure at that step. Never set in production. */
export interface Deps {
  auth: Auth;
  db: Firestore;
  now?: () => Date;
  leaseMs?: number;
  failpoint?: (step: string) => void | Promise<void>;
}

export interface EmployeeProfile {
  uid: string;
  employeeId: string;
  fullName: string;
  email: string;
  role: string;
  isActive: boolean;
  createdAt: string;
  updatedAt: string;
}

const nowOf = (d: Deps) => (d.now ? d.now() : new Date());
const step = async (d: Deps, name: string) => d.failpoint?.(name);

type OpState = 'reserved' | 'completed' | 'failed' | 'abandoned';
interface Operation {
  requestId: string;
  adminUid: string;
  employeeId: string;
  email: string;
  fullName: string;
  isActive: boolean;
  inputHash: string;
  uid: string; // chosen up-front: proves ownership of the Auth account on retries
  state: OpState;
  failureReason?: string;
  leaseUntil: Timestamp;
  attempts: number;
}

function toProfile(uid: string, d: FirebaseFirestore.DocumentData): EmployeeProfile {
  const iso = (v: unknown) => (v instanceof Timestamp ? v.toDate().toISOString() : '');
  return {
    uid,
    employeeId: d.employeeId,
    fullName: d.fullName,
    email: d.email,
    role: d.role,
    isActive: d.isActive,
    createdAt: iso(d.createdAt),
    updatedAt: iso(d.updatedAt),
  };
}

const DUPLICATE = {
  duplicate_email: () =>
    new AppError('already-exists', 'duplicate_email', 'An account with this email already exists.', {
      email: 'Already in use.',
    }),
  duplicate_employee_id: () =>
    new AppError('already-exists', 'duplicate_employee_id', 'This employee ID is already in use.', {
      employeeId: 'Already in use.',
    }),
} as const;

const requestConflict = () =>
  new AppError('failed-precondition', 'request_conflict', 'This request ID was already used for different details.');
const inProgress = () =>
  new AppError('aborted', 'in_progress', 'This employee is already being created. Try again in a moment.');
const incomplete = () =>
  new AppError(
    'unavailable',
    'provisioning_incomplete',
    'Creating the employee could not be completed. Try again to finish it.',
  );

// ---------------------------------------------------------------------------
// createEmployee
//
// Auth and Firestore cannot share a transaction, so provisioning is a durable,
// resumable state machine keyed by the client's requestId:
//
//   1. (tx)  claim: validate ownership/idempotency, check duplicates, reserve the
//            employee ID, record the operation + the Auth UID chosen up-front.
//   2. Auth  create user (DISABLED) with that UID.      -> cannot sign in yet
//   3. (tx)  create users/{uid} profile.                 -> still cannot sign in
//   4. Auth  enable user (only when the employee is requested active).
//   5. (tx)  mark operation completed, reservation active.
//   6. confirm Auth + profile state, return the profile.
//
// Any failure after step 1 leaves the record in place and releases the lease so
// the SAME requestId resumes where it stopped. The password is only ever held in
// memory for this call; it is not stored in any document or log.
// ---------------------------------------------------------------------------
export async function createEmployee(
  deps: Deps,
  adminUid: string,
  data: unknown,
): Promise<EmployeeProfile> {
  const input = validateCreateInput(data);
  const hash = inputHash(input);
  const claim = await claimOperation(deps, adminUid, input, hash);
  if (claim.kind === 'completed') {
    // Replay of a finished request: return the CURRENT profile (it may have been edited since).
    const snap = await deps.db.collection(USERS).doc(claim.op.uid).get();
    if (!snap.exists) throw incomplete();
    return toProfile(claim.op.uid, snap.data()!);
  }
  const op = claim.op;

  try {
    await step(deps, 'after_reserve');
    await ensureAuthUser(deps, op, input.password);
    await step(deps, 'after_auth_create');
    await ensureProfile(deps, op);
    await step(deps, 'after_profile');
    if (op.isActive) {
      await deps.auth.updateUser(op.uid, { disabled: false });
    }
    await step(deps, 'after_enable');
    await deps.db.runTransaction(async (tx) => {
      const resRef = deps.db.collection(RESERVATIONS).doc(op.employeeId);
      const res = await tx.get(resRef);
      tx.update(deps.db.collection(PROVISIONING).doc(op.requestId), {
        state: 'completed',
        updatedAt: FieldValue.serverTimestamp(),
      });
      if (res.exists && res.data()?.requestId === op.requestId) {
        tx.update(resRef, { state: 'active', uid: op.uid, updatedAt: FieldValue.serverTimestamp() });
      }
    });
    return await readConfirmed(deps, op.uid, op.isActive);
  } catch (e) {
    if (e instanceof AppError && (e.reason === 'duplicate_email' || e.reason === 'duplicate_employee_id')) {
      throw e;
    }
    await releaseLease(deps, op.requestId).catch(() => undefined);
    if (e instanceof AppError) throw e;
    throw incomplete();
  }
}

async function claimOperation(
  deps: Deps,
  adminUid: string,
  input: CreateEmployeeInput,
  hash: string,
): Promise<{ kind: 'completed' | 'resume'; op: Operation }> {
  const { db } = deps;
  const now = nowOf(deps);
  return db.runTransaction(async (tx) => {
    const opRef = db.collection(PROVISIONING).doc(input.requestId);
    const resRef = db.collection(RESERVATIONS).doc(input.employeeId);
    const [opSnap, resSnap, idUsers] = await Promise.all([
      tx.get(opRef),
      tx.get(resRef),
      tx.get(db.collection(USERS).where('employeeId', '==', input.employeeId).limit(1)),
    ]);

    if (opSnap.exists) {
      const op = opSnap.data() as Operation;
      if (op.adminUid !== adminUid || op.inputHash !== hash) throw requestConflict();
      if (op.state === 'completed') return { kind: 'completed' as const, op };
      if (op.state === 'failed') {
        const make = DUPLICATE[op.failureReason as keyof typeof DUPLICATE];
        throw make ? make() : incomplete();
      }
      if (op.state === 'abandoned') throw incomplete();
      if (op.leaseUntil.toMillis() > now.getTime()) throw inProgress();
      const next = { ...op, leaseUntil: Timestamp.fromMillis(now.getTime() + (deps.leaseMs ?? LEASE_MS)), attempts: op.attempts + 1 };
      tx.update(opRef, { leaseUntil: next.leaseUntil, attempts: next.attempts, updatedAt: FieldValue.serverTimestamp() });
      return { kind: 'resume' as const, op: next };
    }

    // New request: the employee ID must be free.
    if (!idUsers.empty) throw DUPLICATE.duplicate_employee_id();
    let staleOwner: FirebaseFirestore.DocumentReference | null = null;
    if (resSnap.exists) {
      const ownerId = resSnap.data()?.requestId as string | undefined;
      const ownerSnap = ownerId ? await tx.get(db.collection(PROVISIONING).doc(ownerId)) : null;
      const owner = ownerSnap?.exists ? (ownerSnap.data() as Operation) : null;
      const reclaimable =
        owner !== null &&
        (owner.state === 'failed' ||
          owner.state === 'abandoned' ||
          (owner.state === 'reserved' && owner.leaseUntil.toMillis() < now.getTime() && !(await authUserExists(deps, owner.uid))));
      if (!reclaimable) throw DUPLICATE.duplicate_employee_id();
      if (owner!.state === 'reserved') staleOwner = ownerSnap!.ref;
    }

    const op: Operation = {
      requestId: input.requestId,
      adminUid,
      employeeId: input.employeeId,
      email: input.email,
      fullName: input.fullName,
      isActive: input.isActive,
      inputHash: hash,
      uid: `emp-${randomUUID().replace(/-/g, '')}`,
      state: 'reserved',
      leaseUntil: Timestamp.fromMillis(now.getTime() + (deps.leaseMs ?? LEASE_MS)),
      attempts: 1,
    };
    if (staleOwner) tx.update(staleOwner, { state: 'abandoned', updatedAt: FieldValue.serverTimestamp() });
    tx.set(resRef, {
      employeeId: input.employeeId,
      requestId: input.requestId,
      state: 'reserved',
      createdAt: FieldValue.serverTimestamp(),
      updatedAt: FieldValue.serverTimestamp(),
    });
    tx.set(opRef, { ...op, createdAt: FieldValue.serverTimestamp(), updatedAt: FieldValue.serverTimestamp() });
    return { kind: 'resume' as const, op };
  });
}

async function authUserExists(deps: Deps, uid: string): Promise<boolean> {
  try {
    await deps.auth.getUser(uid);
    return true;
  } catch (e) {
    if ((e as { code?: string }).code === 'auth/user-not-found') return false;
    throw e;
  }
}

async function ensureAuthUser(deps: Deps, op: Operation, password: string): Promise<void> {
  try {
    const existing = await deps.auth.getUser(op.uid);
    // The UID was chosen by this operation, but verify before trusting it.
    if (existing.email !== op.email) throw new AppError('internal', 'ownership_mismatch', 'Provisioning state is inconsistent.');
    return;
  } catch (e) {
    if ((e as { code?: string }).code !== 'auth/user-not-found') throw e;
  }
  try {
    await deps.auth.createUser({
      uid: op.uid,
      email: op.email,
      password,
      displayName: op.fullName,
      disabled: true,
    });
  } catch (e) {
    if ((e as { code?: string }).code === 'auth/email-already-exists') {
      await failPermanently(deps, op, 'duplicate_email');
      throw DUPLICATE.duplicate_email();
    }
    throw e;
  }
}

/** Terminal failure (nothing of ours exists in Auth): mark failed and release the ID if we still own it. */
async function failPermanently(deps: Deps, op: Operation, reason: keyof typeof DUPLICATE): Promise<void> {
  await deps.db.runTransaction(async (tx) => {
    const resRef = deps.db.collection(RESERVATIONS).doc(op.employeeId);
    const res = await tx.get(resRef);
    tx.update(deps.db.collection(PROVISIONING).doc(op.requestId), {
      state: 'failed',
      failureReason: reason,
      updatedAt: FieldValue.serverTimestamp(),
    });
    if (res.exists && res.data()?.requestId === op.requestId) tx.delete(resRef);
  });
}

async function ensureProfile(deps: Deps, op: Operation): Promise<void> {
  await deps.db.runTransaction(async (tx) => {
    const ref = deps.db.collection(USERS).doc(op.uid);
    const [snap, head] = await Promise.all([tx.get(ref), tx.get(headRef(deps.db, op.uid))]);
    if (snap.exists) {
      const d = snap.data()!;
      if (d.employeeId !== op.employeeId || d.email !== op.email) {
        throw new AppError('internal', 'ownership_mismatch', 'Provisioning state is inconsistent.');
      }
      return; // already written (with its history) by an earlier attempt: nothing is duplicated
    }
    tx.create(ref, {
      employeeId: op.employeeId,
      fullName: op.fullName,
      email: op.email,
      role: 'employee',
      isActive: op.isActive,
      createdAt: FieldValue.serverTimestamp(),
      updatedAt: FieldValue.serverTimestamp(),
    });
    // The initial eligibility record commits in the SAME transaction as the profile, so a profile never exists without it.
    // The Auth account is still DISABLED here (it is enabled only after this step), so nobody can sign in, and therefore
    // nobody can record attendance, before the history starts. If provisioning is abandoned, cleanup removes both.
    appendTransition(
      tx, deps.db, op.uid, head,
      {
        isActive: op.isActive, previousIsActive: null, effectiveAt: nowOf(deps), cause: 'PROVISIONED',
        changedBy: op.adminUid, operationId: op.requestId,
      },
      'PROVISIONED',
    );
  });
}

async function releaseLease(deps: Deps, requestId: string): Promise<void> {
  await deps.db.collection(PROVISIONING).doc(requestId).update({
    leaseUntil: Timestamp.fromMillis(0),
    updatedAt: FieldValue.serverTimestamp(),
  });
}

/** Confirms the requested state really exists before reporting success. */
async function readConfirmed(deps: Deps, uid: string, wantActive: boolean): Promise<EmployeeProfile> {
  const [user, snap] = await Promise.all([deps.auth.getUser(uid), deps.db.collection(USERS).doc(uid).get()]);
  const d = snap.data();
  if (!snap.exists || !d || d.isActive !== wantActive || user.disabled !== !wantActive) throw incomplete();
  return toProfile(uid, d);
}

// ---------------------------------------------------------------------------
// updateEmployee: full name only. Firestore first (source of truth for the app),
// then the Auth displayName. A repeat of the same call is idempotent.
// ---------------------------------------------------------------------------
async function loadEmployee(deps: Deps, uid: string): Promise<FirebaseFirestore.DocumentData> {
  const snap = await deps.db.collection(USERS).doc(uid).get();
  if (!snap.exists) throw new AppError('not-found', 'not_found', 'Employee not found.');
  const d = snap.data()!;
  if (d.role !== 'employee') {
    throw new AppError('failed-precondition', 'target_not_employee', 'Only employee accounts can be managed here.');
  }
  return d;
}

export async function updateEmployee(deps: Deps, _adminUid: string, data: unknown): Promise<EmployeeProfile> {
  const { uid, fullName } = validateUpdateInput(data);
  await loadEmployee(deps, uid);
  const ref = deps.db.collection(USERS).doc(uid);
  await deps.db.runTransaction(async (tx) => {
    const snap = await tx.get(ref);
    if (snap.data()?.role !== 'employee') {
      throw new AppError('failed-precondition', 'target_not_employee', 'Only employee accounts can be managed here.');
    }
    if (snap.data()?.fullName !== fullName) {
      tx.update(ref, { fullName, updatedAt: FieldValue.serverTimestamp() });
    }
  });
  await step(deps, 'after_name_firestore');
  try {
    await deps.auth.updateUser(uid, { displayName: fullName });
  } catch (e) {
    if ((e as { code?: string }).code !== 'auth/user-not-found') throw incomplete();
  }
  const after = await ref.get();
  if (after.data()?.fullName !== fullName) throw incomplete();
  return toProfile(uid, after.data()!);
}

// ---------------------------------------------------------------------------
// setEmployeeActive. Ordering is chosen so a partial failure is always safe:
//   deactivate: Firestore isActive=false + history (rules + app deny access) -> Auth disabled -> revoke refresh tokens.
//   activate:   Auth enabled -> Firestore isActive=true + history.   (access only after the profile flips)
// Every step is idempotent, so retrying the same call converges.
//
// EFFECTIVE POINT (precisely): `effectiveAt` is a clock reading of THIS instance taken inside the transaction callback, just BEFORE the
// commit (re-read on every transaction retry) — it is not Firestore's commit timestamp. The profile flip and the eligibility transition
// commit atomically in that transaction. Historical judgements use `effectiveAt` (inclusive); authorization (rules, callables, ingestion's
// "currently active" check) changes at the commit a few milliseconds later. Anything near a transition is flagged for review by ingestion
// (clock tolerance), never treated as certain. The Auth enable/disable/revoke steps harden the state but do not define it.
// A repeated request for the state the profile already has changes nothing and appends nothing.
// ---------------------------------------------------------------------------
export async function setEmployeeActive(deps: Deps, adminUid: string, data: unknown): Promise<EmployeeProfile> {
  const { uid, isActive } = validateSetActiveInput(data);
  await loadEmployee(deps, uid);
  const ref = deps.db.collection(USERS).doc(uid);
  const applyProfile = async () => {
    await deps.db.runTransaction(async (tx) => {
      const [snap, head, admin] = await Promise.all([
        tx.get(ref), tx.get(headRef(deps.db, uid)), tx.get(deps.db.collection(USERS).doc(adminUid)),
      ]);
      if (snap.data()?.role !== 'employee') {
        throw new AppError('failed-precondition', 'target_not_employee', 'Only employee accounts can be managed here.');
      }
      if (snap.data()?.isActive === isActive) return; // unchanged: no write, no history
      // The administrator must STILL be an active administrator at the moment the change commits.
      const a = admin.data();
      if (!admin.exists || !a || a.role !== 'admin' || a.isActive !== true) {
        throw new AppError('permission-denied', 'not_admin', 'You do not have permission to do that.');
      }
      const previous = snap.data()?.isActive === true;
      tx.update(ref, { isActive, updatedAt: FieldValue.serverTimestamp() });
      // A legacy employee without history gets a BASELINE: verified from this moment, earlier time stays UNKNOWN.
      appendTransition(
        tx, deps.db, uid, head,
        {
          isActive, previousIsActive: previous, effectiveAt: nowOf(deps),
          cause: head.exists ? 'STATUS_CHANGE' : 'BASELINE_FIRST_CHANGE', changedBy: adminUid, operationId: `set-active:${uid}`,
        },
        'BASELINE',
      );
    });
  };
  const convergeAuth = async (wantActive: boolean) => {
    await deps.auth.updateUser(uid, { disabled: !wantActive });
    if (!wantActive) await deps.auth.revokeRefreshTokens(uid);
  };
  try {
    if (isActive) {
      await deps.auth.updateUser(uid, { disabled: false });
      await step(deps, 'after_auth_state');
      await applyProfile();
    } else {
      await applyProfile();
      await step(deps, 'after_profile_state');
      await deps.auth.updateUser(uid, { disabled: true });
      await step(deps, 'after_auth_state');
      await deps.auth.revokeRefreshTokens(uid);
    }
    // A concurrent OPPOSING request may have committed after ours. The profile is the source of truth: bring Auth in line
    // with the LATEST committed state, and tell this caller its request was superseded instead of reporting a false success.
    const latest = (await ref.get()).data()?.isActive === true;
    if (latest !== isActive) {
      await convergeAuth(latest);
      throw new AppError('aborted', 'status_superseded', 'Another status change was applied at the same time. Check the current status.');
    }
  } catch (e) {
    if (e instanceof AppError) throw e;
    throw new AppError(
      'unavailable',
      'status_incomplete',
      'The status change could not be completed. Try again to finish it.',
    );
  }
  try {
    return await readConfirmed(deps, uid, isActive);
  } catch {
    // Auth and profile do not agree YET (for example a concurrent opposing request is still finishing): a retry converges.
    throw new AppError('unavailable', 'status_incomplete', 'The status change could not be completed. Try again to finish it.');
  }
}

// ---------------------------------------------------------------------------
// Operator recovery: clean up provisioning that was started but never finished
// and whose lease expired before `staleBefore`. Ownership-checked: an Auth user
// is only deleted when its UID was chosen by the operation, its email matches the
// operation and it is still disabled. Completed/enabled accounts are left alone.
// ---------------------------------------------------------------------------
export async function cleanupStaleProvisioning(
  deps: Deps,
  staleBefore: Date,
): Promise<{ abandoned: string[]; skipped: string[] }> {
  const snaps = await deps.db
    .collection(PROVISIONING)
    .where('leaseUntil', '<', Timestamp.fromDate(staleBefore))
    .get();
  const abandoned: string[] = [];
  const skipped: string[] = [];
  for (const s of snaps.docs) {
    const op = s.data() as Operation;
    if (op.state !== 'reserved') continue;
    let authOk = true;
    try {
      const u = await deps.auth.getUser(op.uid);
      if (u.email === op.email && u.disabled) await deps.auth.deleteUser(op.uid);
      else authOk = false;
    } catch (e) {
      if ((e as { code?: string }).code !== 'auth/user-not-found') authOk = false;
    }
    if (!authOk) {
      skipped.push(op.requestId);
      continue;
    }
    await deps.db.runTransaction(async (tx) => {
      const profRef = deps.db.collection(USERS).doc(op.uid);
      const resRef = deps.db.collection(RESERVATIONS).doc(op.employeeId);
      const [prof, res, trans] = await Promise.all([
        tx.get(profRef), tx.get(resRef), tx.get(headRef(deps.db, op.uid).collection(TRANSITIONS)),
      ]);
      if (prof.exists && prof.data()?.employeeId === op.employeeId && prof.data()?.email === op.email) {
        tx.delete(profRef);
        // The history of an abandoned provisioning is removed with its profile: no misleading eligibility survives.
        trans.docs.forEach((t) => tx.delete(t.ref));
        tx.delete(headRef(deps.db, op.uid));
      }
      if (res.exists && res.data()?.requestId === op.requestId) tx.delete(resRef);
      tx.update(s.ref, { state: 'abandoned', updatedAt: FieldValue.serverTimestamp() });
    });
    abandoned.push(op.requestId);
  }
  return { abandoned, skipped };
}
