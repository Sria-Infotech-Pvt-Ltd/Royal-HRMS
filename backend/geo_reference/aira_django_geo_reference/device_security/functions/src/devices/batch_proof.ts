import { createHash } from 'node:crypto';
import { AppError } from '../core/errors';
import { parsePublicKey, verifySignature } from './crypto';
import { DEVICE_NOT_AUTHORIZED, type DeviceGate } from './authorize';

export const BATCH_PROOF_VERSION = 2;
export const BATCH_PROOF_PREFIX = 'geo-attendance-ingest-v2';
const STRING_FIELDS = ['id', 'employeeUid', 'projectId', 'environment', 'officeId'] as const;
const NO_NUMBER = '-';

/** 16 lowercase hex digits of the big-endian IEEE-754 binary64 of `v` (exact, language independent). */
export function doubleBitsHex(v: number): string {
  const b = Buffer.alloc(8);
  b.writeDoubleBE(v);
  return b.toString('hex');
}

/**
 * Canonical v2 line of one event (docs/architecture/device_binding.md section 7.3). Fields, in this order, joined by `|`:
 * `id|employeeUid|projectId|environment|officeId|officeConfigVersion|registrationGeneration|type|detectedAtMs|source|classification|monitoringMode|latitude|longitude|accuracyMeters`
 * - strings verbatim (must not contain `|` or newline); `monitoringMode` absent == `EMPLOYEE` (the server's own reading);
 * - integers (officeConfigVersion, registrationGeneration, detectedAtMs) in base 10 (safe integers only);
 * - latitude, longitude, accuracyMeters: the 16 lowercase hex digits of the IEEE-754 binary64 bits of the number (NOT a decimal
 *   string: decimal shortest-repr differs between runtimes); absent or null is the explicit marker `-`.
 * `attempt` is deliberately excluded: it is a retry counter that changes on every redelivery of the same immutable event.
 * Returns null when an event cannot be rendered unambiguously.
 */
export function canonicalEventLine(o: Record<string, unknown>): string | null {
  const text = (v: unknown): string | null => (typeof v === 'string' && !/[|\n]/.test(v) ? v : null);
  const int = (v: unknown): string | null => (typeof v === 'number' && Number.isSafeInteger(v) ? String(v) : null);
  const optNum = (v: unknown): string | null => {
    if (v === undefined || v === null) return NO_NUMBER;
    return typeof v === 'number' && Number.isFinite(v) ? doubleBitsHex(v) : null;
  };
  const parts = [
    ...STRING_FIELDS.map((f) => text(o[f])), int(o.officeConfigVersion), int(o.registrationGeneration), text(o.type), int(o.detectedAtMs),
    text(o.source), text(o.classification), text(o.monitoringMode === undefined ? 'EMPLOYEE' : o.monitoringMode),
    optNum(o.latitude), optNum(o.longitude), optNum(o.accuracyMeters),
  ];
  return parts.some((p) => p === null) ? null : parts.join('|');
}

/** Events' lines sorted by `id` (code-unit order), joined by `\n`. Null when any event is unrenderable. */
export function canonicalEvents(events: unknown[]): string | null {
  const rows: { id: string; line: string }[] = [];
  for (const e of events) {
    if (e === null || typeof e !== 'object' || Array.isArray(e)) return null;
    const line = canonicalEventLine(e as Record<string, unknown>);
    if (line === null) return null;
    rows.push({ id: (e as Record<string, unknown>).id as string, line });
  }
  rows.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return rows.map((r) => r.line).join('\n');
}

export function batchProofMessage(uid: string, fingerprint: string, canonical: string): string {
  return `${BATCH_PROOF_PREFIX}\n${uid}\n${fingerprint}\n${createHash('sha256').update(canonical, 'utf8').digest('hex')}`;
}

export interface DeviceProof { v: 2; fingerprint: string; signature: string }

/** Parses the optional top-level `deviceProof`. Shape errors are request errors; absence is returned as null. */
export function parseDeviceProof(raw: unknown): DeviceProof | null {
  if (raw === undefined) return null;
  const bad = () => new AppError('invalid-argument', 'invalid_device_proof', 'Please check the request.');
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) throw bad();
  const o = raw as Record<string, unknown>;
  if (Object.keys(o).some((k) => !['v', 'fingerprint', 'signature'].includes(k))) throw bad();
  if (o.v !== BATCH_PROOF_VERSION || typeof o.fingerprint !== 'string' || !/^[0-9a-f]{64}$/.test(o.fingerprint) || typeof o.signature !== 'string') throw bad();
  return { v: 2, fingerprint: o.fingerprint, signature: o.signature };
}

/**
 * For enforced employees the batch must be signed by the session's device key. Missing, mismatching or invalid proof is a
 * request-level DEVICE_NOT_AUTHORIZED. Unenforced employees need none.
 */
export function assertBatchProof(gate: DeviceGate | undefined, uid: string, events: unknown[], proof: DeviceProof | null): void {
  if (!gate || gate.kind === 'unenforced') return;
  const denied = () => new AppError('permission-denied', DEVICE_NOT_AUTHORIZED, 'This device is not authorized for this account.');
  if (!proof || proof.fingerprint !== gate.fingerprint) throw denied();
  const canonical = canonicalEvents(events);
  if (canonical === null) throw denied();
  let ok = false;
  try {
    const key = parsePublicKey(gate.publicKey);
    ok = key.fingerprint === gate.fingerprint && verifySignature(key.key, batchProofMessage(uid, gate.fingerprint, canonical), proof.signature);
  } catch {
    ok = false;
  }
  if (!ok) throw denied();
}
