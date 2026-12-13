import { Timestamp } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';
import { nowOf, serverEnvironment, serverProjectId, type BaseDeps } from '../core/runtime';
import { evaluateAt, loadChain, type ChainResult } from '../employees/eligibility';
import { OFFICE_HISTORY, OFFICE_HISTORY_META, historyId } from '../office/office_service';
import {
  CLOCK_SKEW_TOLERANCE_MS, FUTURE_NO_FLAG_MS, INITIAL_INSIDE_TOLERANCE_M, LATE_DELIVERY_FLAG_MS, LOW_ACCURACY_M,
  MAX_BATCH_EVENTS, MAX_EVENT_AGE_MS, MAX_REQUEST_BYTES, MIN_DETECTED_AT_MS, SCHEMA_VERSION, slackMeters,
} from './ingest_policy';
import { canonicalHash, distanceMeters, parseEvent, safeEventId, type ParsedEvent } from './ingest_validation';
import { consumeRateLimit } from './rate_limit';
import { DEVICE_NOT_AUTHORIZED, type DeviceGate } from '../devices/authorize';
import { assertBatchProof, parseDeviceProof } from '../devices/batch_proof';
import { auditCollection } from '../devices/model';

export const ATTENDANCE_EVENTS = 'attendance_events';
const LATE_UPLOAD_FLAG = 'LATE_UPLOAD_AFTER_DEVICE_REVOCATION';

export type OutcomeName = 'accepted' | 'alreadyAccepted' | 'retryable' | 'authRequired' | 'authorizationDenied' | 'rejected';

export interface EventResult {
  index: number;
  eventId: string | null;
  outcome: OutcomeName;
  /** A sanitized machine-readable code; never a message containing data. */
  code: string;
  flags?: string[];
  /** Server `receivedAt` (ms) of the stored event, for accepted / already accepted. */
  ackedAtMs?: number;
}

export interface IngestResponse {
  schemaVersion: number;
  results: EventResult[];
}

export interface Caller {
  uid: string;
  /** The employee profile's creation time: no attendance can predate the account. */
  createdAtMs: number | null;
  /** Device-binding gate (Task 13). Absent = not enforced (direct service callers and tests). */
  device?: DeviceGate;
}

type LocationCheck = 'NOT_AVAILABLE' | 'NOT_CHECKED' | 'CONSISTENT' | 'INCONSISTENT' | 'UNRELIABLE';

interface History {
  latitude: number;
  longitude: number;
  radiusMeters: number;
  isActive: boolean;
  effectiveFromMs: number;
  validToMs: number | null;
}

type Lookup =
  | { kind: 'found'; h: History }
  | { kind: 'unverifiable' } // older than the first recorded version: genuinely unknown
  | { kind: 'unknown' } // a version that can never have existed
  | { kind: 'unavailable' }; // history not initialized yet: retry after migration

/** The geofence evidence check. Flags suspicious inputs; never rejects (structure and plausibility are separate). */
export function checkLocation(e: ParsedEvent, office: History | null): { check: LocationCheck; flags: string[] } {
  if (e.latitude === null || e.longitude === null) return { check: 'NOT_AVAILABLE', flags: [] };
  if (!office) return { check: 'NOT_CHECKED', flags: [] };
  const acc = e.accuracyMeters ?? 0;
  if (e.accuracyMeters !== null && e.accuracyMeters > LOW_ACCURACY_M) return { check: 'UNRELIABLE', flags: ['LOW_ACCURACY'] };
  const d = distanceMeters(e.latitude, e.longitude, office.latitude, office.longitude);
  const r = office.radiusMeters;
  const slack = slackMeters(r);
  let inconsistent = false;
  if (e.type === 'CHECK_IN') {
    // A boundary ENTER is reported at/near the edge (and late), so only "far outside" contradicts it.
    // A one-shot "inside" check is stricter: the whole accuracy circle must have been inside.
    const margin = e.classification === 'BOUNDARY_TRANSITION' ? slack : INITIAL_INSIDE_TOLERANCE_M;
    inconsistent = d - acc > r + margin;
  } else {
    // An EXIT reported while clearly deep inside the circle contradicts it.
    inconsistent = d + acc < r - slack;
  }
  return inconsistent ? { check: 'INCONSISTENT', flags: ['LOCATION_INCONSISTENT'] } : { check: 'CONSISTENT', flags: [] };
}

/**
 * Trusted attendance ingestion.
 *
 * The caller is authorized by the wrapper (active employee). Every event is judged independently and
 * gets exactly one result; a bad event never blocks its neighbours. Nothing is acknowledged until its
 * Firestore transaction has committed. The employee identity is ALWAYS the authenticated UID.
 */
export async function ingestAttendanceEvents(deps: BaseDeps, caller: Caller, data: unknown): Promise<IngestResponse> {
  const { events, proof } = parseRequest(data);
  // Signed batch (Task 13): enforced employees must prove the batch with the device key before anything is processed.
  assertBatchProof(caller.device, caller.uid, events, proof);
  await consumeRateLimit(deps, caller.uid, events.length);

  const project = serverProjectId(deps);
  const environment = serverEnvironment(deps);
  const lookups = new Map<number, Lookup>();
  let metaFirst: number | null | undefined;

  const loadMeta = async () => {
    if (metaFirst === undefined) {
      const m = await deps.db.collection(OFFICE_HISTORY_META).doc('main').get();
      metaFirst = m.exists ? (m.data()!.firstKnownVersion as number) : null;
    }
    return metaFirst;
  };
  const lookup = async (version: number): Promise<Lookup> => {
    const cached = lookups.get(version);
    if (cached) return cached;
    const snap = await deps.db.collection(OFFICE_HISTORY).doc(historyId(version)).get();
    let result: Lookup;
    if (snap.exists) {
      const d = snap.data()!;
      result = {
        kind: 'found',
        h: {
          latitude: d.latitude, longitude: d.longitude, radiusMeters: d.radiusMeters, isActive: d.isActive === true,
          effectiveFromMs: (d.effectiveFrom as Timestamp).toMillis(),
          validToMs: d.validTo ? (d.validTo as Timestamp).toMillis() : null,
        },
      };
    } else {
      const first = await loadMeta();
      if (first === null) result = { kind: 'unavailable' };
      else if (version < first) result = { kind: 'unverifiable' };
      else result = { kind: 'unknown' };
    }
    lookups.set(version, result);
    return result;
  };

  let chain: Promise<ChainResult> | undefined;
  const eligibility = () => (chain ??= loadChain(deps.db, caller.uid));

  const seen = new Map<string, { hash: string; result: EventResult }>();
  const results: EventResult[] = [];
  for (let index = 0; index < events.length; index++) {
    const raw = events[index];
    const eventId = safeEventId(raw);
    const result = await processEvent(deps, caller, { index, raw, eventId, project, environment, lookup, eligibility, seen });
    results.push(result);
  }
  await auditLateUploads(deps, caller, results);
  return { schemaVersion: SCHEMA_VERSION, results };
}

/** One immutable audit entry per request that produced late-flushed (flagged) events from a revoked/replaced device. */
async function auditLateUploads(deps: BaseDeps, caller: Caller, results: EventResult[]): Promise<void> {
  if (caller.device?.kind !== 'former') return;
  const count = results.filter((r) => r.outcome === 'accepted' && r.flags?.includes(LATE_UPLOAD_FLAG)).length;
  if (count === 0) return;
  try {
    await auditCollection(deps.db, caller.uid).doc().create({
      type: 'late_upload_flagged', atServer: Timestamp.fromDate(nowOf(deps)), byUid: caller.uid, byRole: 'employee',
      fingerprintShort: caller.device.fingerprint.slice(0, 12),
      details: { count, revokedAtMs: caller.device.revokedAtMs },
    });
  } catch {
    // The evidence itself is already stored and flagged; a missing audit line must never fail the request.
  }
}

function parseRequest(data: unknown): { events: unknown[]; proof: ReturnType<typeof parseDeviceProof> } {
  const invalid = (reason: string, message = 'Please check the request.') => new AppError('invalid-argument', reason, message);
  if (data === null || typeof data !== 'object' || Array.isArray(data)) throw invalid('invalid_request');
  const raw = data as Record<string, unknown>;
  if (Object.keys(raw).some((k) => k !== 'schemaVersion' && k !== 'events' && k !== 'deviceProof')) throw invalid('unexpected_field');
  if (raw.schemaVersion !== SCHEMA_VERSION) throw invalid('unsupported_schema_version');
  if (!Array.isArray(raw.events) || raw.events.length === 0) throw invalid('invalid_request');
  if (raw.events.length > MAX_BATCH_EVENTS) throw new AppError('out-of-range', 'batch_too_large', 'Too many events in one request.');
  if (Buffer.byteLength(JSON.stringify(data), 'utf8') > MAX_REQUEST_BYTES) throw new AppError('out-of-range', 'request_too_large', 'The request is too large.');
  return { events: raw.events, proof: parseDeviceProof(raw.deviceProof) };
}

interface Ctx {
  index: number;
  raw: unknown;
  eventId: string | null;
  project: string;
  environment: string;
  lookup: (version: number) => Promise<Lookup>;
  eligibility: () => Promise<ChainResult>;
  seen: Map<string, { hash: string; result: EventResult }>;
}

const reject = (c: Ctx, code: string): EventResult => ({ index: c.index, eventId: c.eventId, outcome: 'rejected', code });

async function processEvent(deps: BaseDeps, caller: Caller, c: Ctx): Promise<EventResult> {
  const parsed = parseEvent(c.raw);
  if (!parsed.ok) return reject(c, parsed.code);
  const e = parsed.event;

  // Authenticated identity is the only identity. A mismatch is reported generically (no data about anyone else).
  if (e.employeeUid !== caller.uid) return reject(c, 'EMPLOYEE_MISMATCH');
  // The client's project/environment are ASSERTIONS checked against the trusted runtime, never a selector.
  if (e.projectId !== c.project || e.environment !== c.environment) return reject(c, 'ENVIRONMENT_MISMATCH');

  const hash = canonicalHash(e);
  const earlier = c.seen.get(e.id);
  if (earlier) {
    // Same id twice in one request: identical content mirrors the first outcome; different content conflicts.
    if (earlier.hash !== hash) return reject(c, 'EVENT_CONTENT_CONFLICT');
    const r = earlier.result;
    const mirrored = r.outcome === 'accepted' ? 'alreadyAccepted' : r.outcome;
    return { ...r, index: c.index, outcome: mirrored, code: r.outcome === 'accepted' ? 'DUPLICATE_IN_REQUEST' : r.code };
  }
  const result = await judge(deps, caller, c, e, hash);
  c.seen.set(e.id, { hash, result });
  return result;
}

async function judge(deps: BaseDeps, caller: Caller, c: Ctx, e: ParsedEvent, hash: string): Promise<EventResult> {
  const flags: string[] = [];
  const now = nowOf(deps).getTime();

  // ---- an event the server ALREADY holds is answered from that record, before any time- or history-dependent rule ----
  // An identical retry must keep its original acknowledgement even if the clock moved on (TOO_OLD) or eligibility history was
  // initialized afterwards: a committed event is never turned into a rejection. The create-or-compare transaction below
  // still decides races.
  const existing = await deps.db.collection(ATTENDANCE_EVENTS).doc(e.id).get();
  if (existing.exists) {
    const d = existing.data()!;
    if (d.employeeUid !== caller.uid) return reject(c, 'EVENT_ID_CONFLICT');
    if (d.contentHash !== hash) return reject(c, 'EVENT_CONTENT_CONFLICT');
    return { index: c.index, eventId: e.id, outcome: 'alreadyAccepted', code: 'ALREADY_ACCEPTED', ackedAtMs: (d.receivedAt as Timestamp).toMillis() };
  }

  // ---- device binding (Task 13): a revoked/replaced device may only flush events detected BEFORE its authorization ended ----
  if (caller.device?.kind === 'former') {
    if (e.detectedAtMs >= caller.device.revokedAtMs) return reject(c, DEVICE_NOT_AUTHORIZED);
    flags.push(LATE_UPLOAD_FLAG);
  }

  // ---- timestamp policy (device clocks are untrusted) ----
  if (e.detectedAtMs < MIN_DETECTED_AT_MS) return reject(c, 'INVALID_TIMESTAMP');
  if (e.detectedAtMs > now + CLOCK_SKEW_TOLERANCE_MS) return reject(c, 'FUTURE_TIMESTAMP');
  if (e.detectedAtMs > now + FUTURE_NO_FLAG_MS) flags.push('CLOCK_AHEAD');
  if (now - e.detectedAtMs > MAX_EVENT_AGE_MS) return reject(c, 'TOO_OLD');
  if (now - e.detectedAtMs > LATE_DELIVERY_FLAG_MS) flags.push('LATE_DELIVERY'); // informational: offline delivery is normal
  // No employee activation history exists, but no attendance can predate the account itself.
  if (caller.createdAtMs !== null && e.detectedAtMs < caller.createdAtMs - CLOCK_SKEW_TOLERANCE_MS) {
    return reject(c, 'BEFORE_EMPLOYEE_CREATED');
  }

  // ---- historical EMPLOYEE ELIGIBILITY at the original detection time (Task 7.4.1) ----
  // Known active: eligible. Known inactive: rejected (kept on the device, never attendance). Before verified history began:
  // accepted but flagged. Within the clock tolerance of a transition: accepted but flagged. Missing/inconsistent history:
  // retryable (fail safe: nothing is accepted or rejected on a guess).
  const chainResult = await c.eligibility();
  if (chainResult.kind === 'unavailable') return { index: c.index, eventId: e.id, outcome: 'retryable', code: 'ELIGIBILITY_HISTORY_UNAVAILABLE' };
  if (chainResult.kind === 'inconsistent') return { index: c.index, eventId: e.id, outcome: 'retryable', code: 'ELIGIBILITY_HISTORY_INCONSISTENT' };
  const eligibility = evaluateAt(chainResult, e.detectedAtMs, CLOCK_SKEW_TOLERANCE_MS);
  if (eligibility.kind === 'ineligible') return reject(c, 'EMPLOYEE_INELIGIBLE_AT_DETECTION');
  if (eligibility.kind === 'unknown') flags.push('UNVERIFIED_EMPLOYEE_ELIGIBILITY');
  if (eligibility.kind === 'boundary') flags.push('ELIGIBILITY_TRANSITION_NEARBY');

  // ---- historical office validation (never the latest office alone) ----
  const hist = await c.lookup(e.officeVersion);
  let office: History | null = null;
  if (hist.kind === 'unavailable') return { index: c.index, eventId: e.id, outcome: 'retryable', code: 'OFFICE_HISTORY_UNAVAILABLE' };
  if (hist.kind === 'unknown') return reject(c, 'UNKNOWN_OFFICE_VERSION');
  if (hist.kind === 'unverifiable') {
    flags.push('UNVERIFIED_OFFICE_VERSION'); // pre-history version: accepted, flagged for review
  } else {
    office = hist.h;
    if (!office.isActive) return reject(c, 'OFFICE_INACTIVE_AT_DETECTION');
    if (e.detectedAtMs < office.effectiveFromMs - CLOCK_SKEW_TOLERANCE_MS) return reject(c, 'BEFORE_OFFICE_VERSION_EFFECTIVE');
    // Detected after the version was replaced: the device was offline and still knew only this version.
    if (office.validToMs !== null && e.detectedAtMs > office.validToMs) flags.push('STALE_OFFICE_VERSION');
  }

  // ---- location evidence (flags only) ----
  const loc = checkLocation(e, office);
  flags.push(...loc.flags);

  // LATE_DELIVERY is informational (offline delivery is normal); every other flag asks for review.
  const status = flags.some((f) => f !== 'LATE_DELIVERY') ? 'FLAGGED' : 'ACCEPTED';
  try {
    await deps.failpoint?.('before_store');
    const stored = await deps.db.runTransaction(async (tx) => {
      const ref = deps.db.collection(ATTENDANCE_EVENTS).doc(e.id);
      const snap = await tx.get(ref);
      if (snap.exists) {
        const d = snap.data()!;
        if (d.employeeUid !== caller.uid) return { kind: 'conflict_other' as const };
        const sameContent = d.contentHash === hash;
        if (!sameContent) return { kind: 'conflict_content' as const };
        return { kind: 'already' as const, ackedAtMs: (d.receivedAt as Timestamp).toMillis() };
      }
      const receivedAt = Timestamp.fromDate(nowOf(deps)); // server-controlled
      tx.create(ref, {
        employeeUid: caller.uid, officeId: 'main', officeConfigVersion: e.officeVersion,
        eventType: e.type, detectedAt: Timestamp.fromMillis(e.detectedAtMs), receivedAt,
        latitude: e.latitude, longitude: e.longitude, accuracyMeters: e.accuracyMeters,
        source: e.source, classification: e.classification, validationStatus: status,
        validationFlags: flags, locationCheck: loc.check, registrationGeneration: e.registrationGeneration,
        contentHash: hash, ingestionSchema: SCHEMA_VERSION,
      });
      return { kind: 'created' as const, ackedAtMs: receivedAt.toMillis() };
    });
    switch (stored.kind) {
      case 'created': return { index: c.index, eventId: e.id, outcome: 'accepted', code: status === 'ACCEPTED' ? 'ACCEPTED' : 'ACCEPTED_FLAGGED', flags, ackedAtMs: stored.ackedAtMs };
      case 'already': return { index: c.index, eventId: e.id, outcome: 'alreadyAccepted', code: 'ALREADY_ACCEPTED', ackedAtMs: stored.ackedAtMs };
      case 'conflict_content': return reject(c, 'EVENT_CONTENT_CONFLICT');
      case 'conflict_other': return reject(c, 'EVENT_ID_CONFLICT'); // generic: never discloses the other employee's data
    }
  } catch (error) {
    if (error instanceof AppError) throw error;
    return { index: c.index, eventId: e.id, outcome: 'retryable', code: 'BACKEND_UNAVAILABLE' };
  }
}
