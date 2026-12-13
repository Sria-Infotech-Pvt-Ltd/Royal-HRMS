import { Timestamp } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';
import { REQUEST_ID_PATTERN } from '../core/validation';
import { isValidDate } from '../attendance/calc';

/** Collections of the attendance review and correction feature (Task 14). See docs/architecture/attendance_correction.md. */
export const CORRECTIONS = 'attendance_corrections'; // append-only, admin-read
export const CORRECTION_REQUESTS = 'attendance_correction_requests'; // server-only idempotency markers
export const CORRECTION_REVERSALS = 'attendance_correction_reversals'; // server-only: one marker per reversed correction
export const REVIEWS = 'attendance_reviews'; // admin-read review pointer per employee and date

export const CORRECTION_MODEL = 1;
export const SIXTY_SECONDS = 60_000;
export const MAX_AGE_MS = 366 * 86_400_000;
export const MAX_RANGE_DATES = 31;
/**
 * Safety limit of correction documents ONE calculation (an aggregation chunk or a preview/apply evaluation) may read. It bounds a single
 * calculation, never an employee's lifetime history: only the corrections relevant to the calculated dates/time window are loaded
 * (see corrections/loader.ts). Exceeding it fails closed (CORRECTION_LIMIT / TOO_MANY_CORRECTIONS); nothing is truncated silently.
 */
export const MAX_CORRECTION_DOCS_PER_CALC = 200;
export const MAX_ENTRIES_IN_SUMMARY = 20;

export type CorrectionAction = 'ADD_EVENT' | 'CORRECT_TIME' | 'EXCLUDE_EVENT' | 'ACKNOWLEDGE' | 'REVERSE';
export const ACTIONS: readonly CorrectionAction[] = ['ADD_EVENT', 'CORRECT_TIME', 'EXCLUDE_EVENT', 'ACKNOWLEDGE', 'REVERSE'];
/** The actions that change which events exist or when they happened (and therefore durations). */
export const TIME_AFFECTING: readonly CorrectionAction[] = ['ADD_EVENT', 'CORRECT_TIME', 'EXCLUDE_EVENT'];
export const ADDED_PREFIX = 'corr:';
export const addedEventId = (correctionId: string) => `${ADDED_PREFIX}${correctionId}`;

export type ReviewState = 'NONE' | 'OPEN' | 'ACKNOWLEDGED' | 'RESOLVED' | 'REOPENED';

/** A stored correction, timestamps as epoch milliseconds. */
export interface CorrectionRecord {
  id: string;
  employeeUid: string;
  officeId: string;
  action: CorrectionAction;
  primaryDate: string;
  dateKeys: string[];
  targetEventId?: string;
  targetCorrectionId?: string;
  eventType?: 'CHECK_IN' | 'CHECK_OUT';
  effectiveAtMs?: number;
  original?: { type: 'CHECK_IN' | 'CHECK_OUT'; detectedAtMs: number; grade: string };
  /** ADD_EVENT only: the office configuration version in force at the effective time (pairing compatibility). */
  officeConfigVersion?: number;
  reason: string;
  adminUid: string;
  adminName: string;
  createdAtMs: number;
  requestId: string;
  basisRevision: string;
}

export interface ReviewPointer {
  acknowledgedDigest: string | null;
}

export function parseCorrection(id: string, d: FirebaseFirestore.DocumentData | undefined): CorrectionRecord | null {
  if (!d || typeof d.employeeUid !== 'string' || !ACTIONS.includes(d.action) || typeof d.primaryDate !== 'string') return null;
  const t = (v: unknown) => (v instanceof Timestamp ? v.toMillis() : undefined);
  const created = t(d.createdAt) ?? Date.now();
  const orig = d.original && typeof d.original === 'object' && t(d.original.detectedAt) !== undefined
    ? { type: d.original.type, detectedAtMs: t(d.original.detectedAt)!, grade: String(d.original.grade ?? '') }
    : undefined;
  return {
    id, employeeUid: d.employeeUid, officeId: String(d.officeId ?? 'main'), action: d.action, primaryDate: d.primaryDate,
    dateKeys: Array.isArray(d.dateKeys) ? d.dateKeys.filter((x: unknown): x is string => typeof x === 'string') : [],
    ...(typeof d.targetEventId === 'string' ? { targetEventId: d.targetEventId } : {}),
    ...(typeof d.targetCorrectionId === 'string' ? { targetCorrectionId: d.targetCorrectionId } : {}),
    ...(d.eventType === 'CHECK_IN' || d.eventType === 'CHECK_OUT' ? { eventType: d.eventType } : {}),
    ...(t(d.effectiveAt) !== undefined ? { effectiveAtMs: t(d.effectiveAt)! } : {}),
    ...(orig ? { original: orig } : {}),
    ...(Number.isInteger(d.officeConfigVersion) ? { officeConfigVersion: d.officeConfigVersion } : {}),
    reason: String(d.reason ?? ''), adminUid: String(d.adminUid ?? ''), adminName: String(d.adminName ?? ''),
    createdAtMs: created, requestId: String(d.requestId ?? ''), basisRevision: String(d.basisRevision ?? ''),
  };
}

// ------------------------------------------------------------------------------------------------ input validation

const invalid = (reason: string, message = 'Please check the request.') => new AppError('invalid-argument', reason, message);

function strict(data: unknown, allowed: readonly string[]): Record<string, unknown> {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) throw invalid('INVALID_REQUEST');
  const o = data as Record<string, unknown>;
  if (Object.keys(o).some((k) => !allowed.includes(k))) throw invalid('INVALID_REQUEST', 'The request contains fields that are not allowed.');
  return o;
}

const CONTROL = /[\u0000-\u001f\u007f]/;
export function reasonText(v: unknown): string {
  const text = typeof v === 'string' ? v.trim() : '';
  if (text.length < 3 || text.length > 300 || CONTROL.test(text)) {
    throw new AppError('invalid-argument', 'REASON_REQUIRED', 'Enter a reason of 3 to 300 characters.');
  }
  return text;
}

const ID = /^[A-Za-z0-9_:-]{1,140}$/;
function idField(v: unknown, reason: string): string {
  if (typeof v !== 'string' || !ID.test(v)) throw invalid(reason);
  return v;
}
function uidField(v: unknown): string {
  if (typeof v !== 'string' || v.length === 0 || v.length > 128 || v.includes('/')) throw invalid('INVALID_EMPLOYEE');
  return v;
}
function dateField(v: unknown): string {
  if (typeof v !== 'string' || !isValidDate(v)) throw invalid('INVALID_DATE');
  return v;
}
export function requestIdOf(v: unknown): string {
  if (typeof v !== 'string' || !REQUEST_ID_PATTERN.test(v)) throw invalid('INVALID_REQUEST_ID');
  return v;
}
export function basisOf(v: unknown): string {
  if (typeof v !== 'string' || !/^[0-9a-f]{32}$/.test(v)) throw invalid('INVALID_BASIS_REVISION');
  return v;
}

/** The validated shape of `{employeeUid, date, action, ...}` shared by preview and apply. */
export interface Payload {
  employeeUid: string;
  date: string;
  action: CorrectionAction;
  eventType?: 'CHECK_IN' | 'CHECK_OUT';
  effectiveAtMs?: number;
  targetEventId?: string;
  targetCorrectionId?: string;
  reason: string;
}

const PAYLOAD_KEYS = ['employeeUid', 'date', 'action', 'eventType', 'effectiveAtMs', 'targetEventId', 'targetCorrectionId', 'reason'] as const;

export function parsePayload(data: unknown): Payload {
  const o = strict(data, PAYLOAD_KEYS);
  const action = o.action as CorrectionAction;
  if (typeof action !== 'string' || !ACTIONS.includes(action)) throw invalid('INVALID_ACTION');
  const allowedByAction: Record<CorrectionAction, readonly string[]> = {
    ADD_EVENT: ['eventType', 'effectiveAtMs'],
    CORRECT_TIME: ['targetEventId', 'effectiveAtMs'],
    EXCLUDE_EVENT: ['targetEventId'],
    ACKNOWLEDGE: [],
    REVERSE: ['targetCorrectionId'],
  };
  const common = ['employeeUid', 'date', 'action', 'reason'];
  const allowed = [...common, ...allowedByAction[action]];
  for (const k of Object.keys(o)) if (o[k] !== undefined && !allowed.includes(k)) throw invalid('INVALID_REQUEST', 'The request contains fields that are not allowed for this action.');
  const p: Payload = { employeeUid: uidField(o.employeeUid), date: dateField(o.date), action, reason: '' };
  if (action === 'ADD_EVENT') {
    if (o.eventType !== 'CHECK_IN' && o.eventType !== 'CHECK_OUT') throw invalid('INVALID_EVENT_TYPE');
    p.eventType = o.eventType;
  }
  if (action === 'ADD_EVENT' || action === 'CORRECT_TIME') {
    if (typeof o.effectiveAtMs !== 'number' || !Number.isInteger(o.effectiveAtMs) || o.effectiveAtMs <= 0 || o.effectiveAtMs > Number.MAX_SAFE_INTEGER) throw invalid('INVALID_TIME');
    p.effectiveAtMs = o.effectiveAtMs;
  }
  if (action === 'CORRECT_TIME' || action === 'EXCLUDE_EVENT') p.targetEventId = idField(o.targetEventId, 'INVALID_TARGET');
  if (action === 'REVERSE') p.targetCorrectionId = idField(o.targetCorrectionId, 'INVALID_TARGET');
  p.reason = reasonText(o.reason);
  return p;
}

export interface ApplyInput { payload: Payload; basisRevision: string; requestId: string }

export function parseApply(data: unknown): ApplyInput {
  const o = strict(data, ['payload', 'basisRevision', 'requestId']);
  const payload = parsePayload(o.payload);
  if (payload.action === 'ACKNOWLEDGE' || payload.action === 'REVERSE') throw invalid('INVALID_ACTION', 'Use the dedicated function for this action.');
  return { payload, basisRevision: basisOf(o.basisRevision), requestId: requestIdOf(o.requestId) };
}

export function parseAcknowledge(data: unknown): ApplyInput {
  const o = strict(data, ['employeeUid', 'date', 'reason', 'basisRevision', 'requestId']);
  const payload = parsePayload({ employeeUid: o.employeeUid, date: o.date, action: 'ACKNOWLEDGE', reason: o.reason });
  return { payload, basisRevision: basisOf(o.basisRevision), requestId: requestIdOf(o.requestId) };
}

export interface ReverseInput { correctionId: string; reason: string; basisRevision: string; requestId: string }
export function parseReverse(data: unknown): ReverseInput {
  const o = strict(data, ['correctionId', 'reason', 'basisRevision', 'requestId']);
  return { correctionId: idField(o.correctionId, 'INVALID_TARGET'), reason: reasonText(o.reason), basisRevision: basisOf(o.basisRevision), requestId: requestIdOf(o.requestId) };
}
