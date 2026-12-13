import { createHash } from 'node:crypto';
import { AppError } from './errors';

// ---- Shared rules (the Flutter client mirrors these; the server is authoritative) ----
//
// Employee ID: 2-32 chars, ASCII letters/digits, `-` and `_` (not first). Stored and
// reserved in UPPER CASE, so "emp-001" and "EMP-001" are the same ID (case-insensitive
// uniqueness). The normalized form is a valid Firestore document ID (no `/`, no `.`).
export const EMPLOYEE_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{1,31}$/;
export const FULL_NAME_MIN = 2;
export const FULL_NAME_MAX = 100;
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;
export const REQUEST_ID_PATTERN = /^[A-Za-z0-9_-]{16,64}$/;
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export interface CreateEmployeeInput {
  employeeId: string; // normalized
  fullName: string;
  email: string; // normalized (trimmed, lower case)
  password: string;
  isActive: boolean;
  requestId: string;
}

type Raw = Record<string, unknown>;

function invalid(fields: Record<string, string>): never {
  throw new AppError('invalid-argument', 'validation', 'Please check the entered information.', fields);
}

export function requireObject(data: unknown): Raw {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    invalid({ _: 'Invalid request.' });
  }
  return data as Raw;
}

/** Rejects any key that is not explicitly allowed (this blocks `role`, `isAdmin`, ...). */
export function rejectUnexpectedKeys(raw: Raw, allowed: readonly string[]): void {
  const extra = Object.keys(raw).filter((k) => !allowed.includes(k));
  if (extra.length > 0) {
    throw new AppError(
      'invalid-argument',
      'unexpected_field',
      'The request contains fields that are not allowed.',
      Object.fromEntries(extra.map((k) => [k, 'Not allowed.'])),
    );
  }
}

export function normalizeEmployeeId(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const t = value.trim();
  return EMPLOYEE_ID_PATTERN.test(t) ? t.toUpperCase() : null;
}

export function normalizeFullName(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const t = value.trim().normalize('NFC');
  const len = [...t].length;
  if (len < FULL_NAME_MIN || len > FULL_NAME_MAX) return null;
  if (/\p{C}/u.test(t)) return null; // control / format / unassigned characters
  return t;
}

export function normalizeEmail(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const t = value.trim().toLowerCase();
  if (t.length > 254 || !EMAIL_PATTERN.test(t)) return null;
  if (t.split('@')[0].length > 64) return null;
  return t;
}

export function isValidPassword(value: unknown): value is string {
  return typeof value === 'string' && value.length >= PASSWORD_MIN && value.length <= PASSWORD_MAX;
}

export function isValidRequestId(value: unknown): value is string {
  return typeof value === 'string' && REQUEST_ID_PATTERN.test(value);
}

export function validateCreateInput(data: unknown): CreateEmployeeInput {
  const raw = requireObject(data);
  rejectUnexpectedKeys(raw, ['employeeId', 'fullName', 'email', 'password', 'isActive', 'requestId']);
  const errors: Record<string, string> = {};
  const employeeId = normalizeEmployeeId(raw.employeeId);
  if (employeeId === null) errors.employeeId = 'Use 2-32 letters, numbers, "-" or "_".';
  const fullName = normalizeFullName(raw.fullName);
  if (fullName === null) errors.fullName = `Enter a name of ${FULL_NAME_MIN}-${FULL_NAME_MAX} characters.`;
  const email = normalizeEmail(raw.email);
  if (email === null) errors.email = 'Enter a valid email address.';
  if (!isValidPassword(raw.password)) errors.password = `Use ${PASSWORD_MIN}-${PASSWORD_MAX} characters.`;
  if (typeof raw.isActive !== 'boolean') errors.isActive = 'Must be true or false.';
  if (!isValidRequestId(raw.requestId)) errors.requestId = 'Invalid request identifier.';
  if (Object.keys(errors).length > 0) invalid(errors);
  return {
    employeeId: employeeId!,
    fullName: fullName!,
    email: email!,
    password: raw.password as string,
    isActive: raw.isActive as boolean,
    requestId: raw.requestId as string,
  };
}

/**
 * Hash of the NON-secret input. Identifies "the same request"; a reused
 * requestId with a different hash is rejected. The password is excluded.
 */
export function inputHash(i: Pick<CreateEmployeeInput, 'employeeId' | 'fullName' | 'email' | 'isActive'>): string {
  return createHash('sha256')
    .update(JSON.stringify([i.employeeId, i.fullName, i.email, i.isActive]))
    .digest('hex');
}

export function validateUid(value: unknown): string {
  if (typeof value !== 'string' || value.length === 0 || value.length > 128 || value.includes('/')) {
    invalid({ uid: 'Invalid employee.' });
  }
  return value;
}

export function validateUpdateInput(data: unknown): { uid: string; fullName: string } {
  const raw = requireObject(data);
  rejectUnexpectedKeys(raw, ['uid', 'fullName']);
  const uid = validateUid(raw.uid);
  const fullName = normalizeFullName(raw.fullName);
  if (fullName === null) invalid({ fullName: `Enter a name of ${FULL_NAME_MIN}-${FULL_NAME_MAX} characters.` });
  return { uid, fullName: fullName! };
}

export function validateSetActiveInput(data: unknown): { uid: string; isActive: boolean } {
  const raw = requireObject(data);
  rejectUnexpectedKeys(raw, ['uid', 'isActive']);
  const uid = validateUid(raw.uid);
  if (typeof raw.isActive !== 'boolean') invalid({ isActive: 'Must be true or false.' });
  return { uid, isActive: raw.isActive as boolean };
}
