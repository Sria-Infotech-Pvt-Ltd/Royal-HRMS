import { createHash } from 'node:crypto';
import { localDateOf, verdictAfterTimeCorrection, type AttendanceEventInput } from '../attendance/calc';
import { ADDED_PREFIX, MAX_ENTRIES_IN_SUMMARY, TIME_AFFECTING, addedEventId, type CorrectionRecord, type ReviewState } from './model';

/**
 * Pure effective-event application (Task 14, section 3 of attendance_correction.md). No Firebase, no clock. The stored events are never
 * touched: every function returns NEW objects.
 */

const byCreation = (a: CorrectionRecord, b: CorrectionRecord) => a.createdAtMs - b.createdAtMs || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

/** Ids of corrections that have been reversed (a REVERSE record targets them). */
export function reversedIds(recs: readonly CorrectionRecord[]): Set<string> {
  const out = new Set<string>();
  for (const r of recs) if (r.action === 'REVERSE' && r.targetCorrectionId) out.add(r.targetCorrectionId);
  return out;
}

/** Unreversed time-affecting corrections in creation order. */
export function activeRecords(recs: readonly CorrectionRecord[]): CorrectionRecord[] {
  const rev = reversedIds(recs);
  return recs.filter((r) => TIME_AFFECTING.includes(r.action) && !rev.has(r.id)).sort(byCreation);
}

/** Original event ids an active EXCLUDE_EVENT / CORRECT_TIME refers to: the walks must not treat them as canonical resync points. */
export function suppressedOriginalIds(recs: readonly CorrectionRecord[]): Set<string> {
  const out = new Set<string>();
  for (const r of activeRecords(recs)) {
    if ((r.action === 'EXCLUDE_EVENT' || r.action === 'CORRECT_TIME') && r.targetEventId && !r.targetEventId.startsWith(ADDED_PREFIX)) out.add(r.targetEventId);
  }
  return out;
}

/** Original events that an active CORRECT_TIME moved (id -> new time). */
export function movedOriginals(recs: readonly CorrectionRecord[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const r of activeRecords(recs)) {
    if (r.action === 'CORRECT_TIME' && r.targetEventId && !r.targetEventId.startsWith(ADDED_PREFIX) && r.effectiveAtMs !== undefined) out.set(r.targetEventId, r.effectiveAtMs);
  }
  return out;
}

/** Times (instants) at which an administrator-added or time-corrected CHECK_IN is effective: candidate canonical resync points. */
export function adminCheckInTimes(recs: readonly CorrectionRecord[]): number[] {
  const added = new Map<string, { type: string; t: number }>();
  for (const r of activeRecords(recs)) if (r.action === 'ADD_EVENT' && r.eventType && r.effectiveAtMs !== undefined) added.set(addedEventId(r.id), { type: r.eventType, t: r.effectiveAtMs });
  const out: number[] = [];
  const excluded = new Set<string>();
  for (const r of activeRecords(recs)) {
    if (r.action === 'EXCLUDE_EVENT' && r.targetEventId) excluded.add(r.targetEventId);
    if (r.action === 'CORRECT_TIME' && r.targetEventId && r.effectiveAtMs !== undefined) {
      const a = added.get(r.targetEventId);
      if (a) a.t = r.effectiveAtMs;
      else if (r.original?.type === 'CHECK_IN') out.push(r.effectiveAtMs);
    }
  }
  for (const [id, a] of added) if (a.type === 'CHECK_IN' && !excluded.has(id)) out.push(a.t);
  return out;
}

export interface ApplyBounds { fromMs: number; toMs: number }

/**
 * The events the engine should see: originals minus excluded, with corrected times; plus administrator-added events. `extra` holds
 * original events the loader fetched only because a correction moved them. Administrator-affected events outside [fromMs, toMs] are
 * dropped (context outside the loaded window must never be half-represented).
 */
export function applyCorrections(
  events: readonly AttendanceEventInput[], recs: readonly CorrectionRecord[],
  opts: { extra?: ReadonlyMap<string, AttendanceEventInput>; bounds?: ApplyBounds } = {},
): AttendanceEventInput[] {
  const active = activeRecords(recs);
  if (active.length === 0) return [...events];
  const excluded = new Set<string>();
  const moved = new Map<string, number>(); // target id -> time (originals AND corr: ids)
  for (const r of active) {
    if (r.action === 'EXCLUDE_EVENT' && r.targetEventId) excluded.add(r.targetEventId);
    if (r.action === 'CORRECT_TIME' && r.targetEventId && r.effectiveAtMs !== undefined) moved.set(r.targetEventId, r.effectiveAtMs);
  }
  const inBounds = (t: number) => !opts.bounds || (t >= opts.bounds.fromMs && t <= opts.bounds.toMs);
  const out: AttendanceEventInput[] = [];
  const seen = new Set<string>();
  const place = (e: AttendanceEventInput): void => {
    seen.add(e.id);
    if (excluded.has(e.id)) return;
    const t = moved.get(e.id);
    if (t === undefined) { out.push(e); return; }
    if (!inBounds(t)) return;
    // The EFFECTIVE event stops carrying the flags whose only cause was the wrong timestamp (the stored event and the correction record keep
    // them); location/device/office/eligibility-history verdicts stay. The evidence tier stays ADMIN (never upgraded).
    const verdict = e.adminOrigin === 'ADDED' ? {} : verdictAfterTimeCorrection(e.validationStatus, e.validationFlags ?? []);
    out.push({ ...e, ...verdict, detectedAtMs: t, adminOrigin: e.adminOrigin === 'ADDED' ? 'ADDED' : 'TIME_CORRECTED' });
  };
  for (const e of events) place(e);
  for (const [id, e] of opts.extra ?? []) if (!seen.has(id)) place(e);
  for (const r of active) {
    if (r.action !== 'ADD_EVENT' || !r.eventType || r.effectiveAtMs === undefined) continue;
    const id = addedEventId(r.id);
    if (excluded.has(id)) continue;
    const t = moved.get(id) ?? r.effectiveAtMs;
    if (!inBounds(t)) continue;
    out.push({
      id, employeeUid: r.employeeUid, officeId: r.officeId, officeConfigVersion: r.officeConfigVersion ?? 1, type: r.eventType, detectedAtMs: t,
      receivedAtMs: null, source: 'ADMIN_CORRECTION', classification: 'ADMIN_CORRECTION', validationStatus: 'ACCEPTED', validationFlags: [],
      locationCheck: 'NOT_AVAILABLE', latitude: null, longitude: null, accuracyMeters: null, registrationGeneration: null, adminOrigin: 'ADDED',
    });
  }
  return out;
}

/** Number of effective, unreversed time-affecting corrections touching [date]. 0 = the date carries no correction model. */
export const correctionRevision = (recs: readonly CorrectionRecord[], date: string): number => activeRecords(recs).filter((r) => r.dateKeys.includes(date)).length;

/** Employee-safe correction entries for the summary (no admin uid or name, no internal metadata). */
export interface SafeCorrection {
  id: string;
  action: string;
  effectiveAtMs: number | null;
  originalAtMs: number | null;
  reason: string;
  createdAtMs: number;
  reversed: boolean;
}

export function safeCorrections(recs: readonly CorrectionRecord[], date: string): SafeCorrection[] {
  const rev = reversedIds(recs);
  return recs
    .filter((r) => TIME_AFFECTING.includes(r.action) && r.dateKeys.includes(date))
    .sort(byCreation)
    .slice(-MAX_ENTRIES_IN_SUMMARY)
    .map((r) => ({
      id: r.id, action: r.action, effectiveAtMs: r.action === 'EXCLUDE_EVENT' ? null : r.effectiveAtMs ?? null,
      originalAtMs: r.original?.detectedAtMs ?? null, reason: r.reason, createdAtMs: r.createdAtMs, reversed: rev.has(r.id),
    }));
}

/** True when any correction (reversed or not) touches the date: the date has a correction history. */
export const hasCorrectionHistory = (recs: readonly CorrectionRecord[], date: string): boolean =>
  recs.some((r) => TIME_AFFECTING.includes(r.action) && r.dateKeys.includes(date));

// ------------------------------------------------------------------------------------------------ review lifecycle

/**
 * Digest of what a review was computed against: the effective events of the date (ids; administrator-affected ones also carry their effective
 * time) and the review reasons. A late-arriving event, a correction, or a changed reason set changes it.
 */
export function reviewDigest(date: string, timezone: string, effective: readonly AttendanceEventInput[], reasons: readonly string[]): string {
  // A Set: the engine treats copies of one event id as a single (duplicate) event, so a re-delivered duplicate never changes the digest.
  const ids = [...new Set(effective
    .filter((e) => localDateOf(e.detectedAtMs, timezone) === date)
    .map((e) => (e.adminOrigin ? `${e.id}@${e.detectedAtMs}` : e.id)))].sort();
  return createHash('sha256').update(JSON.stringify([ids, [...reasons].sort()])).digest('hex').slice(0, 32);
}

export function reviewStateOf(o: { reasons: readonly string[]; digest: string; acknowledgedDigest: string | null | undefined; pointerExists: boolean; hasCorrections: boolean }): ReviewState {
  if (o.reasons.length === 0) return o.pointerExists || o.hasCorrections ? 'RESOLVED' : 'NONE';
  if (o.acknowledgedDigest && o.acknowledgedDigest === o.digest) return 'ACKNOWLEDGED';
  if (o.acknowledgedDigest) return 'REOPENED';
  return 'OPEN';
}
