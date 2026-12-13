import type { Firestore } from 'firebase-admin/firestore';
import { AppError } from './errors';

/**
 * Admin SDK bypasses Firestore rules, so every callable authorizes the caller
 * itself against the server-side profile: signed in, profile exists, role is
 * `admin` and `isActive == true`. Fails closed on anything unexpected.
 */
export async function requireActiveAdmin(db: Firestore, uid: string | undefined): Promise<string> {
  if (!uid) throw new AppError('unauthenticated', 'unauthenticated', 'Please sign in.');
  const snap = await db.collection('users').doc(uid).get();
  const d = snap.data();
  if (!snap.exists || !d || d.role !== 'admin' || d.isActive !== true) {
    throw new AppError('permission-denied', 'not_admin', 'You do not have permission to do that.');
  }
  return uid;
}

export interface EmployeeProfile {
  uid: string;
  createdAtMs: number | null;
}

/**
 * Active employee check for the ingestion endpoint. Failure reasons are distinct so the client can
 * keep events blocked (not rejected) while an account is inactive. Administrators are refused: an
 * admin's device never produces employee attendance.
 */
export async function requireActiveEmployee(db: Firestore, uid: string | undefined): Promise<EmployeeProfile> {
  if (!uid) throw new AppError('unauthenticated', 'unauthenticated', 'Please sign in.');
  const snap = await db.collection('users').doc(uid).get();
  const d = snap.data();
  if (!snap.exists || !d) throw new AppError('permission-denied', 'no_profile', 'You do not have permission to do that.');
  if (d.role !== 'employee') throw new AppError('permission-denied', 'not_employee', 'You do not have permission to do that.');
  if (d.isActive !== true) throw new AppError('permission-denied', 'inactive', 'You do not have permission to do that.');
  const createdAt = d.createdAt as { toMillis?: () => number } | undefined;
  return { uid, createdAtMs: typeof createdAt?.toMillis === 'function' ? createdAt.toMillis() : null };
}
