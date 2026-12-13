import { randomUUID } from 'node:crypto';
import { initializeApp, getApps } from 'firebase-admin/app';
import { getAuth } from 'firebase-admin/auth';
import { FieldValue, Timestamp, getFirestore } from 'firebase-admin/firestore';
import type { Deps } from '../src/employees/employee_service';
import { appendTransition, headRef, type Provenance } from '../src/employees/eligibility';

// Safety: tests only ever talk to LOCAL emulators of the demo project.
export const PROJECT_ID = 'demo-geo-attendance';
const local = (name: string, fallback: string) => {
  const v = process.env[name] ?? fallback;
  const host = v.replace(/^https?:\/\//, '').split(':')[0];
  if (!['localhost', '127.0.0.1', '::1', '0.0.0.0'].includes(host)) {
    throw new Error(`${name}=${v} is not a local emulator. Refusing to run.`);
  }
  return v;
};
process.env.GCLOUD_PROJECT = PROJECT_ID;
process.env.FIREBASE_AUTH_EMULATOR_HOST = local('FIREBASE_AUTH_EMULATOR_HOST', '127.0.0.1:9099');
process.env.FIRESTORE_EMULATOR_HOST = local('FIRESTORE_EMULATOR_HOST', '127.0.0.1:8080');
export const FUNCTIONS_HOST = local('FUNCTIONS_EMULATOR_HOST', '127.0.0.1:5001');
export const PASSWORD = 'Backend#Test1';

if (getApps().length === 0) initializeApp({ projectId: PROJECT_ID });
export const auth = getAuth();
export const db = getFirestore();

/** Every test run uses its own prefix, so cleanup only touches test-owned data. */
export const RUN = `bt${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;
let n = 0;
export const uniq = () => `${RUN}x${++n}`;
export const requestId = () => `req-${randomUUID()}`;
export const employeeIdOf = (u = uniq()) => `E-${u}`.toUpperCase().slice(0, 32);
export const emailOf = (u = uniq()) => `${u}@demo.test`;

const owned = { uids: new Set<string>(), docs: new Set<string>() };

export async function makeUser(
  role: 'admin' | 'employee' | 'superuser',
  opts: {
    isActive?: boolean; withProfile?: boolean; authDisabled?: boolean; createdAt?: Date;
    /** Eligibility history: 'provisioned' (default for employees, complete since createdAt), 'baseline' (verified from `historyAt`), or none. */
    history?: 'provisioned' | 'baseline' | 'none'; historyAt?: Date;
  } = {},
): Promise<{ uid: string; email: string; employeeId: string }> {
  const u = uniq();
  const uid = `${u}-${role}`;
  const email = emailOf(u);
  const employeeId = employeeIdOf(u);
  await auth.createUser({ uid, email, password: PASSWORD, disabled: opts.authDisabled ?? false });
  owned.uids.add(uid);
  if (opts.withProfile !== false) {
    await db.collection('users').doc(uid).set({
      employeeId, fullName: `Test ${role} ${u}`, email, role,
      isActive: opts.isActive ?? true,
      createdAt: opts.createdAt ? Timestamp.fromDate(opts.createdAt) : FieldValue.serverTimestamp(),
      updatedAt: FieldValue.serverTimestamp(),
    });
    owned.docs.add(`users/${uid}`);
    const kind = opts.history ?? (role === 'employee' ? 'provisioned' : 'none');
    if (kind !== 'none') {
      const at = opts.historyAt ?? opts.createdAt ?? new Date();
      const prov: Provenance = kind === 'provisioned' ? 'PROVISIONED' : 'BASELINE';
      await db.runTransaction(async (tx) => {
        const head = await tx.get(headRef(db, uid));
        appendTransition(tx, db, uid, head, {
          isActive: opts.isActive ?? true, previousIsActive: null, effectiveAt: at,
          cause: kind === 'provisioned' ? 'PROVISIONED' : 'BASELINE_MIGRATION', changedBy: 'system:test', operationId: 'test',
        }, prov);
      });
    }
  }
  return { uid, email, employeeId };
}

export function own(...paths: string[]) {
  paths.forEach((p) => owned.docs.add(p));
}

export function deps(over: Partial<Deps> & { projectId?: string } = {}): Deps & { projectId?: string } {
  return { auth, db, ...over };
}

export function createInput(over: Record<string, unknown> = {}) {
  const u = uniq();
  const input = {
    employeeId: employeeIdOf(u), fullName: 'Asha Verma', email: emailOf(u),
    password: PASSWORD, isActive: true, requestId: requestId(), ...over,
  };
  own(`employee_provisioning/${input.requestId}`, `employee_id_reservations/${String(input.employeeId).trim().toUpperCase()}`);
  return input;
}

/** Tracks everything a createEmployee run may have produced so it can be cleaned up. */
export async function trackCreated(uid: string, requestIdValue: string, employeeId: string) {
  owned.uids.add(uid);
  own(`users/${uid}`, `employee_provisioning/${requestIdValue}`, `employee_id_reservations/${employeeId}`);
}

export async function cleanupOwned() {
  // Anything created by createEmployee: find operations by our request prefix is not possible,
  // so track via the operation documents we registered plus users matching the run prefix.
  const users = await db.collection('users').get();
  for (const d of users.docs) if (d.id.includes(RUN) || String(d.data().email).includes(RUN)) {
    owned.docs.add(`users/${d.id}`); owned.uids.add(d.id);
  }
  const ops = await db.collection('employee_provisioning').get();
  for (const d of ops.docs) if (String(d.data().email).includes(RUN)) {
    owned.docs.add(`employee_provisioning/${d.id}`);
    owned.docs.add(`employee_id_reservations/${d.data().employeeId}`);
    if (d.data().uid) owned.uids.add(d.data().uid);
  }
  // Attendance events and rate-limit documents created for this run's employees.
  const events = await db.collection('attendance_events').where('employeeUid', '>=', RUN).where('employeeUid', '<', `${RUN}\uf8ff`).get();
  for (const d of events.docs) owned.docs.add(`attendance_events/${d.id}`);
  for (const uid of owned.uids) owned.docs.add(`ingest_limits/${uid}`);
  for (const uid of owned.uids) await db.recursiveDelete(headRef(db, uid)).catch(() => undefined);
  // Aggregation bookkeeping and the daily summaries produced for this run's employees.
  for (const uid of owned.uids) {
    await db.doc(`aggregation_work/${uid}`).delete().catch(() => undefined);
    const days = await db.collection('daily_attendance').where('employeeUid', '==', uid).get().catch(() => undefined);
    for (const d of days?.docs ?? []) await d.ref.delete().catch(() => undefined);
  }
  for (const p of owned.docs) {
    try { await db.doc(p).delete(); } catch { /* invalid or already gone */ }
  }
  for (const uid of owned.uids) await auth.deleteUser(uid).catch(() => undefined);
}

export async function idToken(email: string, password = PASSWORD): Promise<string> {
  const res = await fetch(
    `http://${process.env.FIREBASE_AUTH_EMULATOR_HOST}/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=fake`,
    { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email, password, returnSecureToken: true }) },
  );
  const body = (await res.json()) as { idToken?: string; error?: { message: string } };
  if (!body.idToken) throw new Error(`sign-in failed: ${body.error?.message}`);
  return body.idToken;
}

export async function signInResult(email: string, password = PASSWORD): Promise<string> {
  try {
    await idToken(email, password);
    return 'ok';
  } catch (e) {
    return (e as Error).message.replace('sign-in failed: ', '');
  }
}

export interface CallResult { status: number; code?: string; reason?: string; data?: any; raw: string }
export async function callFn(name: string, data: unknown, token?: string): Promise<CallResult> {
  const res = await fetch(`http://${FUNCTIONS_HOST}/${PROJECT_ID}/asia-south1/${name}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ data }),
  });
  const raw = await res.text();
  let body: any = {};
  try { body = JSON.parse(raw); } catch { /* keep raw */ }
  return { status: res.status, code: body.error?.status, reason: body.error?.details?.reason, data: body.result, raw };
}


/**
 * Office and history tests rewrite singleton documents (office/main, office_history/*). They must only
 * ever run against an ISOLATED emulator, never a developer's default-port session.
 */
export async function resetOfficeState(): Promise<void> {
  const port = (process.env.FIRESTORE_EMULATOR_HOST ?? '').split(':').pop();
  if (port === '8080' && process.env.ALLOW_DEFAULT_EMULATOR_PORTS !== '1') {
    throw new Error('Refusing to reset office state on the default Firestore emulator port 8080. Use the isolated emulator (firebase.integration.json).');
  }
  await db.doc('office/main').delete();
  await db.doc('office_history_meta/main').delete();
  const hist = await db.collection('office_history').get();
  for (const d of hist.docs) await d.ref.delete();
}

export const officeInput = (over: Record<string, unknown> = {}) => ({
  name: 'Head Office', latitude: 18.5204, longitude: 73.8567, radiusMeters: 150, timezone: 'Asia/Kolkata',
  isActive: true, expectedVersion: 0, ...over,
});

export function eventPayload(uid: string, over: Record<string, unknown> = {}, now = Date.now()) {
  return {
    id: randomUUID(), employeeUid: uid, projectId: PROJECT_ID, environment: 'emulator', officeId: 'main',
    officeConfigVersion: 2, registrationGeneration: 3, type: 'CHECK_IN', detectedAtMs: now - 60_000,
    source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', latitude: 18.5204, longitude: 73.8567,
    accuracyMeters: 12, attempt: 1, ...over,
  };
}
