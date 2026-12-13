import type { Firestore } from 'firebase-admin/firestore';
import { Timestamp } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';
import { enforcementRef, periodRef, registryRef } from './model';

/**
 * Result of the device gate for an employee data request.
 * - `unenforced`: no marker and no enforced registry (exactly today's behavior).
 * - `authorized`: the session belongs to the currently registered device; `publicKey` verifies the batch proof.
 * - `former`: the session belongs to a device whose authorization ended at `revokedAtMs`; only the late-flush rule may accept
 *   its (older) events, always flagged. `publicKey` is the period's key.
 */
export type DeviceGate =
  | { kind: 'unenforced' }
  | { kind: 'authorized'; fingerprint: string; publicKey: string }
  | { kind: 'former'; revokedAtMs: number; fingerprint: string; publicKey: string };

export const DEVICE_NOT_AUTHORIZED = 'DEVICE_NOT_AUTHORIZED';
const denied = () => new AppError('permission-denied', DEVICE_NOT_AUTHORIZED, 'This device is not authorized for this account.');

type TokenClaims = Record<string, unknown>;

/** A registry we can reason about. Anything else, once enforcement exists, is treated as a denial (fail closed). */
export function wellFormed(reg: Record<string, unknown> | undefined): reg is Record<string, unknown> & { status: string; authVersion: number } {
  if (!reg || reg.enforced !== true) return false;
  if (typeof reg.authVersion !== 'number' || !Number.isInteger(reg.authVersion) || reg.authVersion < 0) return false;
  if (reg.status === 'active') {
    const a = reg.active as { fingerprint?: unknown; publicKey?: unknown } | null;
    return !!a && typeof a.fingerprint === 'string' && typeof a.publicKey === 'string';
  }
  return (reg.status === 'unenrolled' || reg.status === 'revoked') && reg.active === null;
}

/**
 * Live check against the registry document (a revocation applies on the next request, not at token expiry).
 * Enforcement exists when the immutable marker `device_enforcement/{uid}` exists OR the registry says `enforced`.
 * With enforcement: a missing/malformed/inconsistent registry denies; otherwise
 * `token.dev === active.fingerprint && token.dv === authVersion && status === 'active'`.
 * A revoked/replaced device's session (fingerprint+authVersion in a CLOSED period) yields `former`.
 */
export async function assertDeviceAuthorized(db: Firestore, uid: string, token: TokenClaims | undefined): Promise<DeviceGate> {
  const [marker, regSnap] = await Promise.all([enforcementRef(db, uid).get(), registryRef(db, uid).get()]);
  const reg = regSnap.data();
  if (!marker.exists && (!reg || reg.enforced !== true)) return { kind: 'unenforced' };
  if (!wellFormed(reg)) throw denied();
  const dev = token?.dev;
  const dv = token?.dv;
  if (typeof dev !== 'string' || typeof dv !== 'number' || !Number.isInteger(dv)) throw denied();
  const active = reg.active as { fingerprint: string; publicKey: string } | null;
  if (reg.status === 'active' && active && active.fingerprint === dev && reg.authVersion === dv) {
    return { kind: 'authorized', fingerprint: dev, publicKey: active.publicKey };
  }
  const period = (await periodRef(db, uid, dv).get()).data();
  if (period && period.fingerprint === dev && period.revokedAt instanceof Timestamp && typeof period.publicKey === 'string') {
    return { kind: 'former', revokedAtMs: period.revokedAt.toMillis(), fingerprint: dev, publicKey: period.publicKey };
  }
  throw denied();
}
