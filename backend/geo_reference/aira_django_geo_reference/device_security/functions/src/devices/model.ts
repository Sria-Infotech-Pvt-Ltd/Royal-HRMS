import { Timestamp, type DocumentReference, type Firestore, type Transaction } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';

export const REGISTRY = 'employee_devices';
export const CHALLENGES = 'device_challenges';
export const REQUESTS = 'device_change_requests';
export const AUDIT = 'device_audit';
export const DEVICE_LIMITS = 'device_limits'; // server-only counters
export const ENFORCEMENT = 'device_enforcement'; // immutable fail-closed marker per employee
export const ENROLLMENT_CODES = 'device_enrollment_codes'; // server-only: salted hash of the single-use enrollment code
export const MAX_CODE_ATTEMPTS = 5;
export const DEFAULT_WINDOW_HOURS = 1;
export const MAX_WINDOW_HOURS = 24;

export const CHALLENGE_TTL_MS = 5 * 60_000;
export const BEGIN_LIMIT = 10;
export const BEGIN_WINDOW_MS = 5 * 60_000;
export const CHANGE_REQUESTS_PER_DAY = 3;
export const BLOCKED_AUDIT_INTERVAL_MS = 10 * 60_000;
export const TX_OPTIONS = { maxAttempts: 30 } as const;

export type AuditType =
  | 'enforcement_enabled' | 'registered' | 'authenticated_blocked' | 'change_requested' | 'change_cancelled'
  | 'change_approved' | 'change_rejected' | 'revoked' | 'enrollment_opened' | 'enrollment_consumed' | 'late_upload_flagged' | 'enforcement_disabled';

export const enforcementRef = (db: Firestore, uid: string) => db.collection(ENFORCEMENT).doc(uid);
export const codeRef = (db: Firestore, uid: string) => db.collection(ENROLLMENT_CODES).doc(uid);
export const registryRef = (db: Firestore, uid: string) => db.collection(REGISTRY).doc(uid);
export const periodRef = (db: Firestore, uid: string, authVersion: number) =>
  registryRef(db, uid).collection('periods').doc(String(authVersion));
export const auditCollection = (db: Firestore, uid: string) => db.collection(AUDIT).doc(uid).collection('events');

export const shortFingerprint = (fp: string | null | undefined) => (fp ? fp.slice(0, 12) : null);

export function writeAudit(
  tx: Transaction,
  db: Firestore,
  uid: string,
  at: Timestamp,
  type: AuditType,
  o: { byUid?: string | null; byRole: 'employee' | 'admin' | 'system'; fingerprint?: string | null; details?: Record<string, unknown> },
): void {
  tx.create(auditCollection(db, uid).doc(), {
    type, atServer: at, byUid: o.byUid ?? null, byRole: o.byRole,
    fingerprintShort: shortFingerprint(o.fingerprint), details: o.details ?? {},
  });
}

export const ms = (t: unknown): number | null => (t instanceof Timestamp ? t.toMillis() : null);

// ---------------------------------------------------------------- input validation
const invalid = (reason: string) => new AppError('invalid-argument', reason, 'Please check the request.');

export function strictObject(data: unknown, allowed: readonly string[], required: readonly string[] = []): Record<string, unknown> {
  const raw = data === undefined || data === null ? {} : data;
  if (typeof raw !== 'object' || Array.isArray(raw)) throw invalid('invalid_request');
  const o = raw as Record<string, unknown>;
  if (Object.keys(o).some((k) => !allowed.includes(k))) throw invalid('unexpected_field');
  for (const k of required) if (o[k] === undefined) throw invalid('invalid_request');
  return o;
}

const ID = /^[A-Za-z0-9_-]{1,128}$/;
export function idOf(v: unknown, reason = 'invalid_id'): string {
  if (typeof v !== 'string' || !ID.test(v)) throw invalid(reason);
  return v;
}

const CONTROL = /[\u0000-\u001f\u007f]/;
export function boundedText(v: unknown, min: number, max: number, reason: string): string {
  if (typeof v !== 'string') throw invalid(reason);
  const t = v.trim();
  if (t.length < min || t.length > max || CONTROL.test(t)) throw invalid(reason);
  return t;
}

export const reasonOf = (v: unknown) => boundedText(v, 3, 300, 'invalid_reason');

export interface DeviceMetadata { manufacturer: string; model: string; androidVersion: string; appVersion: string }
export function parseMetadata(v: unknown): DeviceMetadata {
  const o = strictObject(v, ['manufacturer', 'model', 'androidVersion', 'appVersion'], ['manufacturer', 'model', 'androidVersion', 'appVersion']);
  const f = (k: string) => boundedText(o[k], 1, 64, 'invalid_metadata');
  return { manufacturer: f('manufacturer'), model: f('model'), androidVersion: f('androidVersion'), appVersion: f('appVersion') };
}

export function optionalBool(v: unknown, reason: string): boolean {
  if (v === undefined) return false;
  if (typeof v !== 'boolean') throw invalid(reason);
  return v;
}

export function windowHoursOf(v: unknown, fallback = DEFAULT_WINDOW_HOURS): number {
  if (v === undefined) return fallback;
  if (typeof v !== 'number' || !Number.isInteger(v) || v < 1 || v > MAX_WINDOW_HOURS) throw invalid('invalid_window');
  return v;
}

export type Ref = DocumentReference;

// ---------------------------------------------------------------- enrollment codes
import { createHash, randomBytes, randomInt, timingSafeEqual } from 'node:crypto';

const CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'; // 32 symbols, no look-alikes
/** 8 symbols (40 bits), shown as XXXX-XXXX. */
export function newEnrollmentCode(): string {
  let c = '';
  for (let i = 0; i < 8; i++) c += CODE_ALPHABET[randomInt(CODE_ALPHABET.length)];
  return `${c.slice(0, 4)}-${c.slice(4)}`;
}
export const normalizeCode = (v: string) => v.replace(/[\s-]/g, '').toUpperCase();
export const newSalt = () => randomBytes(16).toString('base64');
export const hashCode = (code: string, salt: string) => createHash('sha256').update(normalizeCode(code) + salt).digest('hex');
export function codeMatches(code: string, salt: string, expectedHex: string): boolean {
  const a = Buffer.from(hashCode(code, salt), 'hex');
  const b = Buffer.from(expectedHex, 'hex');
  return a.length === b.length && timingSafeEqual(a, b);
}
