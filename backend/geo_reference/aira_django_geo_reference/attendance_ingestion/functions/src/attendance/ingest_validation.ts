import { createHash } from 'node:crypto';
import {
  CLASSIFICATIONS, EVENT_TYPES, MAX_ACCURACY_M, OFFICE_ID, REJECTED_DEBUG_VALUES, SOURCES, validCombination,
  type Classification, type EventType, type Source,
} from './ingest_policy';

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const ALLOWED_KEYS = [
  'id', 'employeeUid', 'projectId', 'environment', 'officeId', 'officeConfigVersion', 'registrationGeneration',
  'type', 'detectedAtMs', 'source', 'classification', 'monitoringMode', 'latitude', 'longitude', 'accuracyMeters', 'attempt',
];

/** A structurally valid event (not yet checked against the server's world). */
export interface ParsedEvent {
  id: string;
  employeeUid: string;
  projectId: string;
  environment: string;
  officeVersion: number;
  registrationGeneration: number;
  type: EventType;
  detectedAtMs: number;
  source: Source;
  classification: Classification;
  latitude: number | null;
  longitude: number | null;
  accuracyMeters: number | null;
}

export type ParseResult = { ok: true; event: ParsedEvent } | { ok: false; code: string };

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

/** Extracts the id for the result entry even when the event is otherwise unusable. */
export function safeEventId(raw: unknown): string | null {
  const id = raw !== null && typeof raw === 'object' ? (raw as Record<string, unknown>).id : undefined;
  return typeof id === 'string' && UUID_V4.test(id) ? id : null;
}

/** Pure, per-event structural validation. Returns a sanitized machine-readable rejection code. */
export function parseEvent(raw: unknown): ParseResult {
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) return { ok: false, code: 'INVALID_EVENT' };
  const e = raw as Record<string, unknown>;
  if (Object.keys(e).some((k) => !ALLOWED_KEYS.includes(k))) return { ok: false, code: 'UNEXPECTED_FIELD' };
  if (typeof e.id !== 'string' || !UUID_V4.test(e.id)) return { ok: false, code: 'INVALID_EVENT_ID' };

  // Debug / lab / legacy material is refused before anything else is interpreted.
  if (REJECTED_DEBUG_VALUES.includes(String(e.source)) || REJECTED_DEBUG_VALUES.includes(String(e.classification))) {
    return { ok: false, code: 'DEBUG_EVENT' };
  }
  if (e.monitoringMode !== undefined && e.monitoringMode !== 'EMPLOYEE') return { ok: false, code: 'UNSUPPORTED_MONITORING_MODE' };

  if (typeof e.employeeUid !== 'string' || e.employeeUid.length === 0 || e.employeeUid.length > 128) return { ok: false, code: 'INVALID_EMPLOYEE' };
  if (typeof e.projectId !== 'string' || e.projectId.length === 0 || e.projectId.length > 64) return { ok: false, code: 'INVALID_PROJECT' };
  if (typeof e.environment !== 'string' || !['production', 'emulator'].includes(e.environment)) return { ok: false, code: 'INVALID_ENVIRONMENT' };
  if (e.officeId !== OFFICE_ID) return { ok: false, code: 'UNKNOWN_OFFICE' };
  if (!Number.isInteger(e.officeConfigVersion) || (e.officeConfigVersion as number) < 1 || (e.officeConfigVersion as number) > 1_000_000) {
    return { ok: false, code: 'INVALID_OFFICE_VERSION' };
  }
  if (!Number.isInteger(e.registrationGeneration) || (e.registrationGeneration as number) < 0 || (e.registrationGeneration as number) > 1_000_000_000) {
    return { ok: false, code: 'INVALID_REGISTRATION_GENERATION' };
  }
  if (!(EVENT_TYPES as readonly string[]).includes(e.type as string)) return { ok: false, code: 'INVALID_EVENT_TYPE' };
  if (!(SOURCES as readonly string[]).includes(e.source as string)) return { ok: false, code: 'INVALID_SOURCE' };
  if (!(CLASSIFICATIONS as readonly string[]).includes(e.classification as string)) return { ok: false, code: 'INVALID_CLASSIFICATION' };
  if (!validCombination(e.source as Source, e.classification as Classification, e.type as EventType)) {
    return { ok: false, code: 'INVALID_CLASSIFICATION_COMBINATION' };
  }
  if (!Number.isInteger(e.detectedAtMs) || (e.detectedAtMs as number) <= 0) return { ok: false, code: 'INVALID_TIMESTAMP' };

  // Coordinates are optional but come as a valid pair or not at all.
  const has = (v: unknown) => v !== undefined && v !== null;
  if (has(e.latitude) !== has(e.longitude)) return { ok: false, code: 'INCOMPLETE_COORDINATES' };
  let latitude: number | null = null;
  let longitude: number | null = null;
  if (has(e.latitude)) {
    if (!isNum(e.latitude) || !isNum(e.longitude) || e.latitude < -90 || e.latitude > 90 || e.longitude < -180 || e.longitude > 180) {
      return { ok: false, code: 'INVALID_COORDINATES' };
    }
    latitude = e.latitude;
    longitude = e.longitude;
  }
  let accuracyMeters: number | null = null;
  if (has(e.accuracyMeters)) {
    if (!isNum(e.accuracyMeters) || e.accuracyMeters < 0 || e.accuracyMeters > MAX_ACCURACY_M) return { ok: false, code: 'INVALID_ACCURACY' };
    accuracyMeters = e.accuracyMeters;
  }
  if (e.attempt !== undefined && !Number.isInteger(e.attempt)) return { ok: false, code: 'INVALID_EVENT' };

  return {
    ok: true,
    event: {
      id: e.id, employeeUid: e.employeeUid, projectId: e.projectId, environment: e.environment,
      officeVersion: e.officeConfigVersion as number, registrationGeneration: e.registrationGeneration as number,
      type: e.type as EventType, detectedAtMs: e.detectedAtMs as number, source: e.source as Source,
      classification: e.classification as Classification, latitude, longitude, accuracyMeters,
    },
  };
}

/**
 * Canonical identity of an event's IMMUTABLE content (the idempotency comparison). It covers
 * everything the device detected; `attempt`, project and environment are transport/routing
 * assertions and are not part of the identity. Absent optionals normalize to null; numbers are
 * compared exactly as the IEEE doubles that were sent.
 */
export function canonicalHash(e: ParsedEvent): string {
  return createHash('sha256')
    .update(JSON.stringify([
      e.id, e.employeeUid, OFFICE_ID, e.officeVersion, e.registrationGeneration, e.type, e.detectedAtMs,
      e.source, e.classification, e.latitude, e.longitude, e.accuracyMeters,
    ]))
    .digest('hex');
}

/** Great-circle distance in meters (haversine). */
export function distanceMeters(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const R = 6_371_000;
  const rad = (d: number) => (d * Math.PI) / 180;
  const dLat = rad(lat2 - lat1);
  const dLng = rad(lng2 - lng1);
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
}
