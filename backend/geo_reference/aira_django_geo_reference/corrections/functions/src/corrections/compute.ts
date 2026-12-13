import {
  calculateDailyAttendance, eventGradeLabel, normalizeTimeline,
  type AttendanceEventInput, type CalculationResult, type DailyAttendanceSummary, type EligibilityTimeline, type OfficeVersionGeometry,
} from '../attendance/calc';
import {
  activeRecords, applyCorrections, correctionRevision, hasCorrectionHistory, movedOriginals, reviewDigest, reviewStateOf, safeCorrections, suppressedOriginalIds,
  type ApplyBounds, type SafeCorrection,
} from './effective';
import { addedEventId, type CorrectionRecord, type ReviewPointer, type ReviewState } from './model';

/** Everything the pure calculation needs; produced by the aggregation context loader (service.ts) or by the correction service. */
export interface CorrectionInputs {
  events: AttendanceEventInput[];
  corrections: readonly CorrectionRecord[];
  extraOriginals: ReadonlyMap<string, AttendanceEventInput>;
  bounds?: ApplyBounds;
  pointers: ReadonlyMap<string, ReviewPointer>;
  timeline: EligibilityTimeline | null;
  officeVersions: Record<number, OfficeVersionGeometry>;
  timezone: string;
}

export interface DateExtras {
  reviewState: ReviewState;
  reviewEvidenceDigest: string;
  correctionRevision: number;
  corrections: SafeCorrection[];
  /** Review reasons the date WOULD have without any correction that are gone now (the remaining ones stay in `reviewReasons`). */
  resolvedReviewReasons: string[];
}

export interface Computed {
  result: CalculationResult;
  effective: AttendanceEventInput[];
  extras: Map<string, DateExtras>;
}

/** The ONE calculation used by the aggregation and by preview/apply: effective events -> engine -> review lifecycle. */
export function computeWithCorrections(
  uid: string, dates: readonly string[], asOfMs: number, c: CorrectionInputs,
  over: { extraRecords?: readonly CorrectionRecord[]; pointers?: ReadonlyMap<string, ReviewPointer> } = {},
): Computed {
  const recs = [...c.corrections, ...(over.extraRecords ?? [])];
  const effective = applyCorrections(c.events, recs, { extra: c.extraOriginals, bounds: c.bounds });
  const result = calculateDailyAttendance({
    employeeUid: uid, officeId: 'main', timezone: c.timezone, dates, calculationAsOfMs: asOfMs, events: effective,
    eligibility: c.timeline, officeVersions: c.officeVersions,
  });
  const pointers = over.pointers ?? c.pointers;
  // Which reasons did corrections resolve? Only for dates that carry an effective correction: run the same engine on the uncorrected events.
  const touchedDates = result.summaries.filter((s) => correctionRevision(recs, s.date) > 0).map((s) => s.date);
  const baseline = new Map<string, readonly string[]>();
  if (touchedDates.length > 0) {
    const raw = calculateDailyAttendance({
      employeeUid: uid, officeId: 'main', timezone: c.timezone, dates, calculationAsOfMs: asOfMs, events: c.events,
      eligibility: c.timeline, officeVersions: c.officeVersions,
    });
    for (const s of raw.summaries) baseline.set(s.date, s.reviewReasons);
  }
  const extras = new Map<string, DateExtras>();
  for (const s of result.summaries) {
    const digest = reviewDigest(s.date, c.timezone, effective, s.reviewReasons);
    const p = pointers.get(s.date);
    extras.set(s.date, {
      reviewState: reviewStateOf({
        reasons: s.reviewReasons, digest, acknowledgedDigest: p?.acknowledgedDigest ?? null, pointerExists: !!p, hasCorrections: hasCorrectionHistory(recs, s.date),
      }),
      reviewEvidenceDigest: digest, correctionRevision: correctionRevision(recs, s.date), corrections: safeCorrections(recs, s.date),
      resolvedReviewReasons: (baseline.get(s.date) ?? []).filter((r) => !s.reviewReasons.includes(r)),
    });
  }
  return { result, effective, extras };
}

// ------------------------------------------------------------------------------------------------ views

export interface SummaryView {
  status: string;
  reviewRequired: boolean;
  reviewReasons: string[];
  reviewState: ReviewState;
  firstCheckInMs: number | null;
  latestCheckOutMs: number | null;
  presenceSeconds: number;
  observedPresenceSeconds: number;
  unverifiedPresenceSeconds: number;
  adminCorrectedPresenceSeconds: number;
  confirmedBreakSeconds: number;
  adminCorrectedBreakSeconds: number;
  unconfirmedOutsideSeconds: number;
}

export const viewOf = (s: DailyAttendanceSummary, state: ReviewState): SummaryView => ({
  status: s.status, reviewRequired: s.reviewRequired, reviewReasons: [...s.reviewReasons], reviewState: state,
  firstCheckInMs: s.firstCheckInMs, latestCheckOutMs: s.latestCheckOutMs, presenceSeconds: s.confirmedPresenceSeconds,
  observedPresenceSeconds: s.observedPresenceSeconds, unverifiedPresenceSeconds: s.unverifiedPresenceSeconds,
  adminCorrectedPresenceSeconds: s.adminCorrectedPresenceSeconds ?? 0, confirmedBreakSeconds: s.confirmedBreakSeconds,
  adminCorrectedBreakSeconds: s.adminCorrectedBreakSeconds ?? 0, unconfirmedOutsideSeconds: s.unconfirmedOutsideSeconds,
});

/** A stored daily_attendance document as the same view (used for `alreadyApplied` answers). */
export function viewOfDoc(d: FirebaseFirestore.DocumentData): SummaryView {
  const ms = (v: unknown) => (v && typeof (v as { toMillis?: unknown }).toMillis === 'function' ? (v as { toMillis(): number }).toMillis() : null);
  return {
    status: String(d.summaryStatus ?? d.status ?? ''), reviewRequired: d.reviewRequired === true, reviewReasons: Array.isArray(d.reviewReasons) ? [...d.reviewReasons] : [],
    reviewState: (d.reviewState ?? 'NONE') as ReviewState, firstCheckInMs: ms(d.firstCheckIn), latestCheckOutMs: ms(d.lastCheckOut),
    presenceSeconds: d.presenceSeconds ?? 0, observedPresenceSeconds: d.observedPresenceSeconds ?? 0, unverifiedPresenceSeconds: d.unverifiedPresenceSeconds ?? 0,
    adminCorrectedPresenceSeconds: d.adminCorrectedPresenceSeconds ?? 0, confirmedBreakSeconds: d.breakSeconds ?? 0,
    adminCorrectedBreakSeconds: d.adminCorrectedBreakSeconds ?? 0, unconfirmedOutsideSeconds: d.unconfirmedOutsideSeconds ?? 0,
  };
}

export const sameView = (a: SummaryView, b: SummaryView): boolean => JSON.stringify(a) === JSON.stringify(b);

// ------------------------------------------------------------------------------------------------ timelines

export interface TimelineItem {
  id: string;
  type: 'CHECK_IN' | 'CHECK_OUT';
  atMs: number;
  effectiveAtMs?: number;
  origin: 'AUTOMATIC' | 'ADMIN_ADDED';
  state: 'EFFECTIVE' | 'EXCLUDED' | 'TIME_CORRECTED';
  grade: 'VERIFIED' | 'OBSERVED' | 'UNVERIFIED' | 'ADMIN';
}

/** Every event (original or administrator-added) whose original OR effective time falls in [fromMs, toMs), with its correction state. */
export function timelineOf(c: CorrectionInputs, recs: readonly CorrectionRecord[], fromMs: number, toMs: number): TimelineItem[] {
  const timeline = normalizeTimeline(c.timeline);
  const suppressed = suppressedOriginalIds(recs);
  const moved = movedOriginals(recs);
  const effective = applyCorrections(c.events, recs, { extra: c.extraOriginals });
  const effById = new Map(effective.map((e) => [e.id, e]));
  const items: TimelineItem[] = [];
  const all = new Map<string, AttendanceEventInput>();
  for (const e of c.events) all.set(e.id, e);
  for (const [id, e] of c.extraOriginals) all.set(id, e);
  for (const [id, e] of all) {
    const eff = effById.get(id);
    const newT = moved.get(id);
    const inWin = (t: number) => t >= fromMs && t < toMs;
    if (!inWin(e.detectedAtMs) && !(newT !== undefined && inWin(newT))) continue;
    const isEx = suppressed.has(id) && newT === undefined;
    const state: TimelineItem['state'] = isEx ? 'EXCLUDED' : newT !== undefined && eff ? 'TIME_CORRECTED' : 'EFFECTIVE';
    items.push({
      id, type: e.type as 'CHECK_IN' | 'CHECK_OUT', atMs: e.detectedAtMs, ...(state === 'TIME_CORRECTED' ? { effectiveAtMs: eff!.detectedAtMs } : {}),
      origin: 'AUTOMATIC', state, grade: state === 'TIME_CORRECTED' ? 'ADMIN' : eventGradeLabel(e, timeline),
    });
  }
  // administrator-added events (including the ones an EXCLUDE removed again)
  const excluded = new Set(activeRecords(recs).filter((r) => r.action === 'EXCLUDE_EVENT' && r.targetEventId).map((r) => r.targetEventId!));
  const reversedAdd = new Set(recs.filter((r) => r.action === 'REVERSE' && r.targetCorrectionId).map((r) => r.targetCorrectionId!));
  for (const r of recs) {
    if (r.action !== 'ADD_EVENT' || !r.eventType || r.effectiveAtMs === undefined || reversedAdd.has(r.id)) continue;
    const id = addedEventId(r.id);
    const newT = recs.filter((x) => x.action === 'CORRECT_TIME' && x.targetEventId === id && !reversedAdd.has(x.id)).map((x) => x.effectiveAtMs!).pop();
    const t = newT ?? r.effectiveAtMs;
    if (!(t >= fromMs && t < toMs)) continue;
    items.push({ id, type: r.eventType, atMs: t, origin: 'ADMIN_ADDED', state: excluded.has(id) ? 'EXCLUDED' : 'EFFECTIVE', grade: 'ADMIN' });
  }
  return items.sort((a, b) => (a.effectiveAtMs ?? a.atMs) - (b.effectiveAtMs ?? b.atMs) || (a.id < b.id ? -1 : 1));
}

