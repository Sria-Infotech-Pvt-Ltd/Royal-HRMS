import { Timestamp } from 'firebase-admin/firestore';
import { randomUUID } from 'node:crypto';
import type { DailyAttendanceSummary } from '../calc';
import { CALCULATION_VERSION } from '../calc';

/**
 * Pure helpers of the automatic attendance aggregation (Task 7.4.3). No Firestore reads/writes here: markers, fencing
 * decisions, backoff, chunking and the summary → document mapping are plain functions so they are exhaustively testable.
 */
export const AGGREGATION_WORK = 'aggregation_work'; // server-only, one document per employee
export const AGGREGATION_RUNS = 'aggregation_runs'; // server-only, reconciliation run lock
export const DAILY_ATTENDANCE = 'daily_attendance';
export const OFFICE_ID = 'main';
export const DEFAULT_TIMEZONE = 'Asia/Kolkata';

export const LIMITS = {
  /** A worker's exclusive lease on one employee. If it dies, reconciliation reclaims after this. */
  leaseMs: 2 * 60_000,
  /** Consecutive local dates recalculated in one commit. */
  maxDatesPerChunk: 7,
  /** Chunks per invocation; the remainder stays durable for the next run (no unbounded loops). */
  maxChunksPerRun: 4,
  /** Claim cycles per invocation. */
  maxRunsPerInvocation: 3,
  /** Events loaded for ONE calculation. Beyond this the summary is marked incomplete, never silently truncated. */
  maxEventsPerCalc: 2000,
  /** Main window page size (the dates themselves are read in full). */
  pageSize: 200,
  /** Resync/context WALKS read small pages so finding the nearest canonical event costs a few reads, not a full page. */
  walkPageSize: 8,
  maxBackEvents: 500,
  maxForwardEvents: 500,
  maxDirtyTimes: 500,
  maxDirtyDates: 500,
  /** Employees touched per reconciliation run and day-closure candidates per run. */
  reconcileBatch: 20,
  closureBatch: 20,
  reconcileLeaseMs: 4 * 60_000,
  backoffBaseMs: 30_000,
  backoffCapMs: 60 * 60_000,
} as const;

/** Dirty markers: key (a detection time in ms, or a local date) -> a UNIQUE TOKEN of the enqueue/expansion that set it. */
export type Markers = Readonly<Record<string, string>>;

/** A fresh, unguessable-enough token; two marks are the same mark only if their tokens are equal. */
export const newToken = (): string => randomUUID();

/** Operational error codes: sanitized, stable, containing no personal data, coordinates or tokens. */
export type AggregationErrorCode =
  | 'CONTEXT_LIMIT'
  | 'CORRECTION_LIMIT'
  | 'DIRTY_OVERFLOW'
  | 'LEASE_LOST'
  | 'CALCULATION_INPUT'
  | 'FIRESTORE_ERROR'
  | 'INJECTED_FAILURE'
  | 'UNEXPECTED';

export class AggregationError extends Error {
  constructor(public readonly code: AggregationErrorCode, message = code) {
    super(message);
    this.name = 'AggregationError';
  }
}

export function errorCodeOf(e: unknown): AggregationErrorCode {
  if (e instanceof AggregationError) return e.code;
  const name = (e as { name?: string } | null)?.name;
  if (name === 'CalculationInputError') return 'CALCULATION_INPUT';
  const code = (e as { code?: unknown } | null)?.code;
  if (typeof code === 'number' || typeof code === 'string') return 'FIRESTORE_ERROR';
  return 'UNEXPECTED';
}

/** Exponential backoff with a cap. `attempts` is the number of failed runs so far (>= 1). */
export function backoffMs(attempts: number): number {
  const exp = Math.max(0, Math.min(20, attempts - 1));
  return Math.min(LIMITS.backoffCapMs, LIMITS.backoffBaseMs * 2 ** exp);
}

/** Sets (or replaces) a marker. A replaced marker has a NEW token, so any worker that claimed the old one will not clear it. */
export function mark(markers: Markers | undefined, key: string, token: string): Record<string, string> {
  return { ...(markers ?? {}), [key]: token };
}

/** The markers a worker CLAIMS: an exact copy (key + token) of what it saw in its claim transaction. */
export function claimedSnapshot(markers: Markers | undefined): Record<string, string> {
  return { ...(markers ?? {}) };
}

/**
 * Removes only markers whose token is UNCHANGED since the worker claimed (or expanded) them. A marker set again after the claim — even for
 * the same key — carries a different token and survives: an older calculation can never clear newer dirty state. This needs no ordering
 * between writers, so the enqueue can be a blind write (no read-modify-write on the hot per-employee document).
 */
export function clearClaimed(markers: Markers | undefined, claimed: Markers): Record<string, string> {
  const next = { ...(markers ?? {}) };
  for (const [k, token] of Object.entries(claimed)) if (next[k] === token) delete next[k];
  return next;
}

/**
 * The next chunk of dates: the earliest date and following CONSECUTIVE dates (gap of at most one day), at most `max`.
 * Dates are `YYYY-MM-DD`, so lexical order is chronological.
 */
export function nextChunk(dates: readonly string[], max: number = LIMITS.maxDatesPerChunk): string[] {
  const sorted = [...new Set(dates)].sort();
  if (sorted.length === 0) return [];
  const out = [sorted[0]];
  for (let i = 1; i < sorted.length && out.length < max; i++) {
    const prev = new Date(`${out[out.length - 1]}T00:00:00Z`).getTime();
    const cur = new Date(`${sorted[i]}T00:00:00Z`).getTime();
    if (cur - prev > 86_400_000) break;
    out.push(sorted[i]);
  }
  return out;
}

export function datesBetween(from: string, to: string): string[] {
  const out: string[] = [];
  let t = new Date(`${from}T00:00:00Z`).getTime();
  const end = new Date(`${to}T00:00:00Z`).getTime();
  while (t <= end) {
    out.push(new Date(t).toISOString().slice(0, 10));
    t += 86_400_000;
  }
  return out;
}

export const summaryDocId = (uid: string, date: string) => `${uid}_${date}`;

export interface FencingContext { epoch: number; generation: number }

/** `daily_attendance` document fields. Existing fields keep their meaning; the rest are additive (see attendance_aggregation.md). */
export type SummaryDoc = Record<string, unknown>;

const ts = (ms: number | null) => (ms === null ? null : Timestamp.fromMillis(ms));

/** Task 14 additions, all optional: a date without corrections or review history produces a byte-identical document to before. */
export interface CorrectionExtras {
  reviewState: string;
  reviewEvidenceDigest: string;
  correctionRevision: number;
  corrections: ReadonlyArray<{ id: string; action: string; effectiveAtMs: number | null; originalAtMs: number | null; reason: string; createdAtMs: number; reversed: boolean }>;
  resolvedReviewReasons?: readonly string[];
}

export function summaryToDoc(
  s: DailyAttendanceSummary, fence: FencingContext, extra: { calculationStatus: 'COMPLETE' | 'INCOMPLETE_CONTEXT'; correction?: CorrectionExtras },
): SummaryDoc {
  const c = extra.correction;
  return {
    // ---- the existing daily_attendance contract (compat) ----
    employeeUid: s.employeeUid, officeId: s.officeId, date: s.date,
    firstCheckIn: ts(s.compat.firstCheckIn), lastCheckOut: ts(s.compat.lastCheckOut),
    presenceSeconds: s.compat.presenceSeconds, breakSeconds: s.compat.breakSeconds,
    checkInCount: s.compat.checkInCount, checkOutCount: s.compat.checkOutCount,
    currentStatus: s.compat.currentStatus, status: s.compat.status,
    // ---- additive fields ----
    timezone: s.timezone, calculationVersion: CALCULATION_VERSION, calculationAsOf: Timestamp.fromMillis(s.calculationAsOfMs),
    calculationStatus: extra.calculationStatus,
    summaryStatus: s.status, reviewRequired: s.reviewRequired, reviewReasons: [...s.reviewReasons],
    dayStart: Timestamp.fromMillis(s.dayStartMs), dayEnd: Timestamp.fromMillis(s.dayEndMs), dayClosed: s.dayClosed,
    firstObservedPresence: ts(s.firstObservedPresenceMs),
    observedPresenceSeconds: s.observedPresenceSeconds, unverifiedPresenceSeconds: s.unverifiedPresenceSeconds,
    ineligiblePresenceSeconds: s.ineligiblePresenceSeconds, carriedOverConfirmedSeconds: s.carriedOverConfirmedSeconds,
    carriedOverPresence: s.carriedOverPresence, unconfirmedOutsideSeconds: s.unconfirmedOutsideSeconds,
    presenceBasis: s.presence.basis,
    // Open intervals: the START and the as-of snapshot. Dashboards compute a clearly labelled provisional elapsed time locally.
    openPresence: s.openPresence && {
      since: Timestamp.fromMillis(s.openPresence.sinceMs), elapsedSecondsAsOf: s.openPresence.elapsedSecondsInDate,
      basis: s.openPresence.basis, carriedOver: s.openPresence.carriedOver, startEventId: s.openPresence.startEventId,
      endsAtEligibility: ts(s.openPresence.endsAtEligibilityMs),
    },
    openOutside: s.openOutside && {
      since: Timestamp.fromMillis(s.openOutside.sinceMs), elapsedSecondsAsOf: s.openOutside.elapsedSecondsInDate, startEventId: s.openOutside.startEventId,
    },
    quality: {
      verifiedCheckInCount: s.verifiedCheckInCount, verifiedCheckOutCount: s.verifiedCheckOutCount, initialPresenceCount: s.initialPresenceCount,
      flaggedEventCount: s.flaggedEventCount, eligibilityUnverifiedEventCount: s.eligibilityUnverifiedEventCount,
      ineligibleEventCount: s.ineligibleEventCount, ambiguousEventCount: s.ambiguousEventCount,
      repeatedCheckInCount: s.repeatedCheckInCount, repeatedCheckOutCount: s.repeatedCheckOutCount,
      unmatchedCheckInCount: s.unmatchedCheckInCount, unmatchedCheckOutCount: s.unmatchedCheckOutCount,
      duplicateEventCount: s.duplicateEventCount, conflictingEventCount: s.conflictingEventCount,
      futureEventCount: s.futureEventCount, eligibilityGapCount: s.eligibilityGapCount,
    },
    // ---- correction model (Task 14): only on dates that carry corrections / a review state ----
    ...(c && c.correctionRevision > 0
      ? {
        correctionModel: 1, correctionRevision: c.correctionRevision,
        adminCorrectedPresenceSeconds: s.adminCorrectedPresenceSeconds ?? 0, adminCorrectedBreakSeconds: s.adminCorrectedBreakSeconds ?? 0,
      }
      : {}),
    ...(c && c.reviewState !== 'NONE' ? { reviewState: c.reviewState, reviewEvidenceDigest: c.reviewEvidenceDigest } : {}),
    ...(c && c.resolvedReviewReasons && c.resolvedReviewReasons.length > 0 ? { resolvedReviewReasons: [...c.resolvedReviewReasons] } : {}),
    ...(c && c.corrections.length > 0 ? { corrections: c.corrections.map((x) => ({ ...x })) } : {}),
    // ---- fencing metadata (who wrote it; never trusted by clients) ----
    calcEpoch: fence.epoch, sourceGeneration: fence.generation,
  };
}

/** A summary that is explicitly NOT a calculation: all totals zero, flagged incomplete (used when context exceeds the safe limit). */
export function incompleteDoc(base: { employeeUid: string; date: string; timezone: string; dayStartMs: number; dayEndMs: number; asOfMs: number }, fence: FencingContext): SummaryDoc {
  return {
    employeeUid: base.employeeUid, officeId: OFFICE_ID, date: base.date,
    firstCheckIn: null, lastCheckOut: null, presenceSeconds: 0, breakSeconds: 0, checkInCount: 0, checkOutCount: 0,
    currentStatus: 'UNKNOWN', status: 'INCOMPLETE',
    timezone: base.timezone, calculationVersion: CALCULATION_VERSION, calculationAsOf: Timestamp.fromMillis(base.asOfMs),
    calculationStatus: 'INCOMPLETE_CONTEXT', summaryStatus: 'REVIEW_REQUIRED', reviewRequired: true, reviewReasons: ['AGGREGATION_CONTEXT_LIMIT'],
    dayStart: Timestamp.fromMillis(base.dayStartMs), dayEnd: Timestamp.fromMillis(base.dayEndMs), dayClosed: base.asOfMs >= base.dayEndMs,
    firstObservedPresence: null, observedPresenceSeconds: 0, unverifiedPresenceSeconds: 0, ineligiblePresenceSeconds: 0,
    carriedOverConfirmedSeconds: 0, carriedOverPresence: false, unconfirmedOutsideSeconds: 0, presenceBasis: 'NONE',
    openPresence: null, openOutside: null, quality: {},
    calcEpoch: fence.epoch, sourceGeneration: fence.generation,
  };
}

/**
 * The material content of a summary: everything EXCEPT the as-of snapshot values and fencing metadata. Two calculations with equal
 * material content are the same result, so no write is needed (idempotent retries, and open intervals are not rewritten as time passes).
 */
export function materialOf(doc: Record<string, unknown> | undefined): string {
  if (!doc) return '';
  const norm = (v: unknown): unknown => {
    if (v instanceof Timestamp) return v.toMillis();
    if (Array.isArray(v)) return v.map(norm);
    if (v && typeof v === 'object') {
      return Object.fromEntries(Object.entries(v as Record<string, unknown>).sort(([a], [b]) => (a < b ? -1 : 1)).map(([k, x]) => [k, norm(x)]));
    }
    return v;
  };
  const copy: Record<string, unknown> = { ...doc };
  for (const k of ['calculationAsOf', 'calcEpoch', 'sourceGeneration', 'updatedAt']) delete copy[k];
  for (const k of ['openPresence', 'openOutside']) {
    const o = copy[k];
    if (o && typeof o === 'object') { const c = { ...(o as Record<string, unknown>) }; delete c.elapsedSecondsAsOf; copy[k] = c; }
  }
  return JSON.stringify(norm(copy));
}
