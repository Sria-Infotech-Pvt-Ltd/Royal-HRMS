import { createHash, createPublicKey, verify, type KeyObject } from 'node:crypto';
import { AppError } from '../core/errors';

/** Application id bound into every signed payload (trusted constant, never taken from the client). */
export const APP_ID = process.env.DEVICE_AUTH_APP_ID ?? 'com.sriainfotech.geoattendance';

export type DeviceAction = 'auth' | 'change';
const PREFIX: Record<DeviceAction, string> = {
  auth: 'geo-attendance-device-auth-v1',
  change: 'geo-attendance-device-change-v1',
};

const BASE64 = /^[A-Za-z0-9+/_-]+={0,2}$/;
const MAX_KEY_B64 = 256;
const MAX_SIG_B64 = 160;

function invalid(reason: string): AppError {
  return new AppError('invalid-argument', reason, 'Please check the request.');
}

/** Decodes base64 (standard or url-safe alphabet) with a size cap. */
export function decodeBase64(value: unknown, maxChars: number, reason: string): Buffer {
  if (typeof value !== 'string' || value.length === 0 || value.length > maxChars || !BASE64.test(value)) throw invalid(reason);
  const buf = Buffer.from(value, 'base64');
  if (buf.length === 0) throw invalid(reason);
  return buf;
}

/** Lowercase hex SHA-256 of the SPKI DER. ALWAYS computed by the server. */
export function fingerprintOf(spkiDer: Buffer): string {
  return createHash('sha256').update(spkiDer).digest('hex');
}

export interface ParsedPublicKey {
  spki: Buffer;
  key: KeyObject;
  fingerprint: string;
  /** Canonical standard base64 of the SPKI DER. */
  publicKeyB64: string;
}

/** Accepts only an EC P-256 (prime256v1) public key in SPKI DER form. */
export function parsePublicKey(publicKeyB64: unknown): ParsedPublicKey {
  const spki = decodeBase64(publicKeyB64, MAX_KEY_B64, 'invalid_public_key');
  let key: KeyObject;
  try {
    key = createPublicKey({ key: spki, format: 'der', type: 'spki' });
  } catch {
    throw invalid('invalid_public_key');
  }
  if (key.asymmetricKeyType !== 'ec' || key.asymmetricKeyDetails?.namedCurve !== 'prime256v1') throw invalid('invalid_public_key');
  // Canonical form must round-trip (rejects trailing garbage the parser might tolerate).
  const canonical = key.export({ format: 'der', type: 'spki' }) as Buffer;
  if (!canonical.equals(spki)) throw invalid('invalid_public_key');
  return { spki, key, fingerprint: fingerprintOf(spki), publicKeyB64: spki.toString('base64') };
}

/** The exact UTF-8 string the device signs. */
export function signedPayload(action: DeviceAction, uid: string, challengeId: string, nonce: string, fingerprint: string): string {
  return [PREFIX[action], uid, challengeId, nonce, fingerprint, APP_ID].join('\n');
}

/** ECDSA P-256 / SHA-256 over the payload; the signature is ASN.1 DER (Android `SHA256withECDSA`). */
export function verifySignature(key: KeyObject, payload: string, signatureB64: unknown): boolean {
  const sig = decodeBase64(signatureB64, MAX_SIG_B64, 'invalid_signature');
  try {
    return verify('sha256', Buffer.from(payload, 'utf8'), key, sig);
  } catch {
    return false;
  }
}
