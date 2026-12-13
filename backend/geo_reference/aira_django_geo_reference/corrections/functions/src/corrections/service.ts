import { createHash } from 'node:crypto';
import { logger } from 'firebase-functions/v2';
import { FieldValue, Timestamp, type Firestore, type Transaction } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';
import { AggregationError } from '../attendance/aggregation/logic';
import { nowOf } from '../core/runtime';
import {
  CALCULATION_VERSION, dayBounds, eligibilityAt, localDateOf, normalizeTimeline, type AttendanceEventInput,
} from '../attendance/calc';
import { datesBetween } from '../attendance/aggregation/logic';
import {
  enqueue, enqueueDates, loadContext, loadEligibilityAndZone, parseEvent, processEmployee, type AggDeps, type Loaded,
} from '../attendance/aggregation/service';
import {
  computeWithCorrections, sameView, timelineOf, viewOf, viewOfDoc, type CorrectionInputs, type SummaryView, type TimelineItem,
} from './compute';
import { activeRecords, reversedIds } from './effective';
import { CorrectionLimitError, CorrectionLoader } from './loader';
import {
  ADDED_PREFIX, CORRECTIONS, CORRECTION_MODEL, CORRECTION_REQUESTS, CORRECTION_REVERSALS, MAX_AGE_MS, MAX_RANGE_DATES, REVIEWS,
  SIXTY_SECONDS, TIME_AFFECTING, addedEventId, parseAcknowledge, parseApply, parseCorrection, parsePayload, parseReverse,
  type CorrectionRecord, type Payload, type ReviewPointer,
} from './model';
import { eventGradeLabel } from '../attendance/calc';

/**
 * Attendance review and correction service (Task 14). Every function here is trusted server code: callers authorize the administrator first.
 * The stored attendance events are never written. See docs/architecture/attendance_correction.md.
 */

const TX = { maxAttempts: 30 } as const;
const tooMany = () => new AppError('resource-exhausted', 'TOO_MANY_CORRECTIONS', 'Too many corrections affect this period to evaluate it safely. Please contact support.');
const fail = (code: ConstructorParameters<typeof AppError>[0], reason: string, message: string) => new AppError(code, reason, message);

export interface Warning { code: string; message: string }

export interface Evaluation {
  payload: Payload;
  basisRevision: string;
  rangeDates: string[];
  affectedDates: string[];
  original: Record<string, SummaryView>;
  proposed: Record<string, SummaryView>;
  originalTimeline: TimelineItem[];
  proposedTimeline: TimelineItem[];
  remainingReviewReasons: Record<string, string[]>;
  warnings: Warning[];
  /** The record that would be (or was) written, without its server-assigned fields. */
  draft: CorrectionRecord;
  acknowledgedDigest?: string;
}

export interface PreviewResult {
  basisRevision: string;
  affectedDates: string[];
  original: { byDate: Record<string, SummaryView> };
  proposed: { byDate: Record<string, SummaryView> };
  originalTimeline: TimelineItem[];
  proposedTimeline: TimelineItem[];
  remainingReviewReasons: Record<string, string[]>;
  warnings: Warning[];
}

export interface ApplyResult {
  correctionId: string;
  affectedDates: string[];
  alreadyApplied: boolean;
  summaries: Record<string, SummaryView>;
}

// ------------------------------------------------------------------------------------------------ evaluation

async function officeVersionAt(db: Firestore, t: number): Promise<number> {
  const hist = await db.collection('office_history').get();
  let best: number | null = null;
  for (const h of hist.docs) {
    const d = h.data();
    const from = d.effectiveFrom instanceof Timestamp ? d.effectiveFrom.toMillis() : null;
    const to = d.validTo instanceof Timestamp ? d.validTo.toMillis() : null;
    if (from !== null && from <= t && (to === null || t < to) && Number.isInteger(d.configVersion)) best = Math.max(best ?? 0, d.configVersion);
  }
  if (best !== null) return best;
  const office = await db.collection('office').doc('main').get();
  const v = office.data()?.configVersion;
  return Number.isInteger(v) && v >= 1 ? v : 1;
}

function checkTime(t: number, now: number, loaded: Loaded, warnings: Warning[]): void {
  if (t > now + SIXTY_SECONDS) throw fail('failed-precondition', 'FUTURE_TIME', 'The time cannot be in the future.');
  if (t < now - MAX_AGE_MS) throw fail('failed-precondition', 'TIME_TOO_OLD', 'The time is older than 366 days.');
  if (loaded.inactiveAt(t)) throw fail('failed-precondition', 'INELIGIBLE_PERIOD', 'The employee was not eligible to record attendance at that time.');
  if (loaded.timeline === null || eligibilityAt(normalizeTimeline(loaded.timeline), t) === 'UNKNOWN') {
    if (!warnings.some((w) => w.code === 'ELIGIBILITY_UNKNOWN')) warnings.push({ code: 'ELIGIBILITY_UNKNOWN', message: 'The eligibility of the employee at that time is not known.' });
  }
}

const read = <T>(tx: Transaction | undefined, ref: FirebaseFirestore.DocumentReference) => (tx ? tx.get(ref) : ref.get()) as Promise<FirebaseFirestore.DocumentSnapshot<T extends never ? never : FirebaseFirestore.DocumentData>>;

/**
 * Validates the request and runs the real engine in memory for the original and the proposed state. Writes nothing. With `tx` every Firestore
 * read goes through the transaction, so the basis revision it returns is the one the commit is atomic with.
 */
export async function evaluate(deps: AggDeps, p: Payload, o: { tx?: Transaction; adminUid?: string; adminName?: string; draftId?: string } = {}): Promise<Evaluation> {
  const db = deps.db;
  const tx = o.tx;
  const now = nowOf(deps).getTime();
  const warnings: Warning[] = [];
  const uid = p.employeeUid;

  const profile = await read(tx, db.collection('users').doc(uid));
  if (!profile.exists || profile.data()!.role !== 'employee') throw fail('failed-precondition', 'EMPLOYEE_MISMATCH', 'The selected person is not an employee.');
  const loaded = await loadEligibilityAndZone(deps, uid);
  const tz = loaded.timezone;
  const today = localDateOf(now, tz);
  if (p.date > today) throw fail('invalid-argument', 'INVALID_DATE', 'The date cannot be in the future.');

  // Only the corrections this request is about are loaded here (the target event / correction and its dependency closure); the calculation
  // context below loads the ones relevant to the dates. Never the employee's whole history.
  const L = new CorrectionLoader(db, uid, tx);
  try {
    if (p.action === 'CORRECT_TIME' || p.action === 'EXCLUDE_EVENT') {
      if (p.targetEventId!.startsWith(ADDED_PREFIX)) await L.getByIds([p.targetEventId!.slice(ADDED_PREFIX.length)]);
      await L.targeting([p.targetEventId!]);
      await L.closure();
    } else if (p.action === 'REVERSE') {
      await L.getByIds([p.targetCorrectionId!]);
      await L.closure();
    }
  } catch (e) {
    if (e instanceof CorrectionLimitError) throw tooMany();
    throw e;
  }
  const recs: CorrectionRecord[] = L.records();
  const reversed = reversedIds(recs);
  const active = activeRecords(recs);

  const draft: CorrectionRecord = {
    id: o.draftId ?? 'preview', employeeUid: uid, officeId: 'main', action: p.action, primaryDate: p.date, dateKeys: [], reason: p.reason,
    adminUid: o.adminUid ?? '', adminName: o.adminName ?? '', createdAtMs: now, requestId: '', basisRevision: '',
  };
  const touched = new Set<string>([p.date]);
  const normalized = normalizeTimeline(loaded.timeline);
  let reversalTarget: CorrectionRecord | undefined;

  if (p.action === 'ADD_EVENT') {
    checkTime(p.effectiveAtMs!, now, loaded, warnings);
    draft.eventType = p.eventType;
    draft.effectiveAtMs = p.effectiveAtMs;
    draft.officeConfigVersion = await officeVersionAt(db, p.effectiveAtMs!);
    touched.add(localDateOf(p.effectiveAtMs!, tz));
  } else if (p.action === 'CORRECT_TIME' || p.action === 'EXCLUDE_EVENT') {
    const targetId = p.targetEventId!;
    let type: 'CHECK_IN' | 'CHECK_OUT';
    let currentAt: number;
    let grade: string;
    if (targetId.startsWith(ADDED_PREFIX)) {
      const rec = recs.find((r) => addedEventId(r.id) === targetId && r.action === 'ADD_EVENT');
      if (!rec) {
        const other = await read(tx, db.collection(CORRECTIONS).doc(targetId.slice(ADDED_PREFIX.length)));
        throw other.exists
          ? fail('failed-precondition', 'EMPLOYEE_MISMATCH', 'The event belongs to another employee.')
          : fail('failed-precondition', 'TARGET_NOT_FOUND', 'The event was not found.');
      }
      if (rec.effectiveAtMs === undefined || !rec.eventType) throw fail('failed-precondition', 'TARGET_NOT_FOUND', 'The event was not found.');
      if (reversed.has(rec.id)) throw fail('failed-precondition', 'TARGET_NOT_FOUND', 'That administrator-added event was reversed.');
      type = rec.eventType; currentAt = rec.effectiveAtMs; grade = 'ADMIN';
    } else {
      const snap = await read(tx, db.collection('attendance_events').doc(targetId));
      if (!snap.exists) throw fail('failed-precondition', 'TARGET_NOT_FOUND', 'The event was not found.');
      const e = parseEvent(snap.id, snap.data()!);
      if (e.employeeUid !== uid || e.officeId !== 'main') throw fail('failed-precondition', 'EMPLOYEE_MISMATCH', 'The event belongs to another employee or office.');
      type = e.type as 'CHECK_IN' | 'CHECK_OUT'; currentAt = e.detectedAtMs; grade = eventGradeLabel(e, normalized);
    }
    if (active.some((r) => (r.action === 'CORRECT_TIME' || r.action === 'EXCLUDE_EVENT') && r.targetEventId === targetId)) {
      throw fail('failed-precondition', 'CONFLICTING_CORRECTION', 'The event already has an active correction. Reverse it first.');
    }
    draft.targetEventId = targetId;
    draft.original = { type, detectedAtMs: currentAt, grade };
    touched.add(localDateOf(currentAt, tz));
    if (p.action === 'CORRECT_TIME') {
      checkTime(p.effectiveAtMs!, now, loaded, warnings);
      if (p.effectiveAtMs === currentAt) throw fail('invalid-argument', 'INVALID_TIME', 'The time is unchanged.');
      draft.effectiveAtMs = p.effectiveAtMs;
      touched.add(localDateOf(p.effectiveAtMs!, tz));
    } else if (currentAt < now - MAX_AGE_MS) throw fail('failed-precondition', 'TIME_TOO_OLD', 'The event is older than 366 days.');
  } else if (p.action === 'REVERSE') {
    reversalTarget = recs.find((r) => r.id === p.targetCorrectionId);
    if (!reversalTarget) {
      const other = await read(tx, db.collection(CORRECTIONS).doc(p.targetCorrectionId!));
      throw other.exists
        ? fail('failed-precondition', 'EMPLOYEE_MISMATCH', 'The correction belongs to another employee.')
        : fail('failed-precondition', 'TARGET_NOT_FOUND', 'The correction was not found.');
    }
    if (reversalTarget.employeeUid !== uid) throw fail('failed-precondition', 'EMPLOYEE_MISMATCH', 'The correction belongs to another employee.');
    if (!TIME_AFFECTING.includes(reversalTarget.action)) throw fail('failed-precondition', 'NOT_REVERSIBLE', 'This record cannot be reversed.');
    const marker = await read(tx, db.collection(CORRECTION_REVERSALS).doc(reversalTarget.id));
    if (reversed.has(reversalTarget.id) || marker.exists) throw fail('failed-precondition', 'ALREADY_REVERSED', 'The correction was already reversed.');
    if (reversalTarget.action === 'ADD_EVENT' && active.some((r) => r.id !== reversalTarget!.id && r.targetEventId === addedEventId(reversalTarget!.id))) {
      throw fail('failed-precondition', 'DEPENDENT_CORRECTION', 'Other corrections depend on this one. Reverse them first.');
    }
    if (!reversalTarget.dateKeys.includes(p.date)) throw fail('invalid-argument', 'INVALID_DATE', 'The date does not belong to the correction.');
    draft.targetCorrectionId = reversalTarget.id;
    for (const d of reversalTarget.dateKeys) touched.add(d);
  }

  const timeAffecting = TIME_AFFECTING.includes(p.action) || p.action === 'REVERSE';
  let rangeDates = datesBetween([...touched].sort()[0], [...touched].sort().slice(-1)[0]);
  if (rangeDates.length > MAX_RANGE_DATES) throw fail('invalid-argument', 'RANGE_TOO_LARGE', 'The correction spans too many days.');
  draft.dateKeys = [...touched].sort();

  const inputsOf = async (dates: string[]): Promise<CorrectionInputs> => {
    const ctx = await loadContext(deps, uid, dates, loaded, tx).catch((e) => { throw e instanceof AggregationError && e.code === 'CORRECTION_LIMIT' ? tooMany() : e; });
    return {
      events: ctx.events, corrections: ctx.corrections, extraOriginals: ctx.extraOriginals, bounds: ctx.bounds, pointers: ctx.pointers,
      timeline: ctx.timeline, officeVersions: ctx.officeVersions, timezone: ctx.timezone,
    };
  };
  const draftRecs = (): CorrectionRecord[] => (p.action === 'ACKNOWLEDGE' ? [] : [draft]);
  const compute = (c: CorrectionInputs, dates: string[]) => {
    const orig = computeWithCorrections(uid, dates, now, c);
    const ptrs = new Map<string, ReviewPointer>(c.pointers);
    if (p.action === 'ACKNOWLEDGE') ptrs.set(p.date, { acknowledgedDigest: orig.extras.get(p.date)!.reviewEvidenceDigest });
    const prop = computeWithCorrections(uid, dates, now, c, { extraRecords: draftRecs(), pointers: ptrs });
    return { orig, prop };
  };

  let c = await inputsOf(rangeDates);
  let calc = compute(c, rangeDates);
  if (timeAffecting) {
    const last = rangeDates[rangeDates.length - 1];
    const carries = (r: typeof calc.orig) => !!r.result.summaries.find((s) => s.date === last)?.openPresence;
    if (last < today && (carries(calc.orig) || carries(calc.prop))) {
      const ext = new Date(`${last}T00:00:00Z`).getTime() + MAX_RANGE_DATES * 86_400_000;
      const endDate = new Date(ext).toISOString().slice(0, 10);
      rangeDates = datesBetween(rangeDates[0], endDate < today ? endDate : today);
      c = await inputsOf(rangeDates);
      calc = compute(c, rangeDates);
    }
  }

  if (p.action === 'ACKNOWLEDGE') {
    const v = calc.orig.result.summaries.find((s) => s.date === p.date)!;
    const st = calc.orig.extras.get(p.date)!;
    if (!v.reviewRequired) throw fail('failed-precondition', 'NOT_REVIEWABLE', 'This date has nothing to review.');
    if (st.reviewState === 'ACKNOWLEDGED') throw fail('failed-precondition', 'NOT_REVIEWABLE', 'This review was already acknowledged.');
  }

  const viewsOf = (r: typeof calc.orig) => Object.fromEntries(r.result.summaries.map((s) => [s.date, viewOf(s, r.extras.get(s.date)!.reviewState)]));
  let original = viewsOf(calc.orig);
  let proposed = viewsOf(calc.prop);
  const dateKeys = new Set<string>(draft.dateKeys);
  if (p.action !== 'ACKNOWLEDGE') {
    for (const d of rangeDates) {
      const a = { ...original[d], reviewState: 'NONE' as const };
      const b = { ...proposed[d], reviewState: 'NONE' as const };
      if (!sameView(a, b)) dateKeys.add(d);
    }
    draft.dateKeys = [...dateKeys].sort();
    calc = compute(c, rangeDates); // the draft now carries its final dates (review state of the affected dates)
    original = viewsOf(calc.orig);
    proposed = viewsOf(calc.prop);
  }
  const affectedDates = draft.dateKeys.filter((d) => rangeDates.includes(d));
  if (p.action === 'ACKNOWLEDGE') draft.dateKeys = [p.date];
  if (TIME_AFFECTING.includes(p.action) && affectedDates.every((d) => sameView(original[d], proposed[d]))) {
    warnings.push({ code: 'NO_MATERIAL_CHANGE', message: 'The correction does not change any summary value.' });
  }
  if (affectedDates.length > 1) warnings.push({ code: 'MULTIPLE_DATES', message: 'The correction changes more than one date.' });

  const from = dayBounds(rangeDates[0], tz).startMs;
  const to = dayBounds(rangeDates[rangeDates.length - 1], tz).endMs;
  const originalTimeline = timelineOf(c, c.corrections, from, to);
  const proposedTimeline = timelineOf(c, [...c.corrections, ...draftRecs()], from, to);

  const byDate = (views: Record<string, SummaryView>) => Object.fromEntries(affectedDates.map((d) => [d, views[d]]));
  const rangeSet = new Set(rangeDates);
  const reversedInCtx = reversedIds(c.corrections);
  const basis = createHash('sha256').update(JSON.stringify({
    v: 1,
    e: [...c.events, ...c.extraOriginals.values()].map((e: AttendanceEventInput) => [e.id, e.detectedAtMs, e.validationStatus, e.type]).sort((x, y) => (x[0] < y[0] ? -1 : 1)),
    c: c.corrections.filter((r) => r.dateKeys.some((d) => rangeSet.has(d))).map((r) => [r.id, r.action, reversedInCtx.has(r.id) ? 'REVERSED' : 'ACTIVE']).sort((x, y) => (x[0] < y[0] ? -1 : 1)),
  })).digest('hex').slice(0, 32);

  return {
    payload: p, basisRevision: basis, rangeDates, affectedDates, original: byDate(original), proposed: byDate(proposed), originalTimeline, proposedTimeline,
    remainingReviewReasons: Object.fromEntries(affectedDates.map((d) => [d, proposed[d].reviewReasons])), warnings, draft,
    ...(p.action === 'ACKNOWLEDGE' ? { acknowledgedDigest: calc.orig.extras.get(p.date)!.reviewEvidenceDigest } : {}),
  };
}

// ------------------------------------------------------------------------------------------------ preview

export async function previewCorrection(deps: AggDeps, data: unknown): Promise<PreviewResult> {
  const ev = await evaluate(deps, parsePayload(data));
  return {
    basisRevision: ev.basisRevision, affectedDates: ev.affectedDates, original: { byDate: ev.original }, proposed: { byDate: ev.proposed },
    originalTimeline: ev.originalTimeline, proposedTimeline: ev.proposedTimeline, remainingReviewReasons: ev.remainingReviewReasons, warnings: ev.warnings,
  };
}

// ------------------------------------------------------------------------------------------------ commit

const canonical = (p: Payload) => JSON.stringify(Object.keys(p).sort().map((k) => [k, (p as unknown as Record<string, unknown>)[k]]));

/** Which work the aggregation needs after a correction: the affected dates (whole dates) and the instants it touched (walk from them). */
export async function enqueueForCorrection(deps: AggDeps, rec: CorrectionRecord): Promise<void> {
  const times = [rec.effectiveAtMs, rec.original?.detectedAtMs].filter((t): t is number => typeof t === 'number');
  const dates = rec.dateKeys.length > 0 ? rec.dateKeys : [rec.primaryDate];
  await enqueueDates(deps, rec.employeeUid, dates);
  if (times.length > 0) await enqueue(deps, rec.employeeUid, times);
}

async function commit(deps: AggDeps, adminUid: string, payload: Payload, basisRevision: string, requestId: string): Promise<ApplyResult> {
  const db = deps.db;
  const hash = createHash('sha256').update(JSON.stringify([adminUid, canonical(payload)])).digest('hex');
  const correctionId = db.collection(CORRECTIONS).doc().id;
  const adminName = String((await db.collection('users').doc(adminUid).get()).data()?.fullName ?? '');

  type Out = { kind: 'replay'; correctionId: string } | { kind: 'new'; ev: Evaluation };
  const out: Out = await db.runTransaction(async (tx) => {
    const markerRef = db.collection(CORRECTION_REQUESTS).doc(requestId);
    const marker = await tx.get(markerRef);
    if (marker.exists) {
      if (marker.data()!.payloadHash !== hash) throw fail('failed-precondition', 'REQUEST_ID_REUSED', 'This request id was already used for a different request.');
      return { kind: 'replay' as const, correctionId: String(marker.data()!.correctionId) };
    }
    const ev = await evaluate(deps, payload, { tx, adminUid, adminName, draftId: correctionId });
    if (ev.basisRevision !== basisRevision) throw fail('failed-precondition', 'STALE_PREVIEW', 'The attendance changed since the preview. Review it again.');
    const d = ev.draft;
    const doc: Record<string, unknown> = {
      employeeUid: d.employeeUid, officeId: 'main', action: d.action, primaryDate: d.primaryDate, dateKeys: d.dateKeys,
      ...(d.targetEventId ? { targetEventId: d.targetEventId } : {}),
      ...(d.targetCorrectionId ? { targetCorrectionId: d.targetCorrectionId } : {}),
      ...(d.eventType ? { eventType: d.eventType } : {}),
      ...(d.effectiveAtMs !== undefined ? { effectiveAt: Timestamp.fromMillis(d.effectiveAtMs) } : {}),
      ...(d.original ? { original: { type: d.original.type, detectedAt: Timestamp.fromMillis(d.original.detectedAtMs), grade: d.original.grade } } : {}),
      ...(d.officeConfigVersion !== undefined ? { officeConfigVersion: d.officeConfigVersion } : {}),
      ...(ev.acknowledgedDigest ? { reviewEvidenceDigest: ev.acknowledgedDigest } : {}),
      reason: d.reason, adminUid, adminName, createdAt: FieldValue.serverTimestamp(),
      calculationVersion: CALCULATION_VERSION, correctionModel: CORRECTION_MODEL, basisRevision, requestId,
    };
    tx.create(db.collection(CORRECTIONS).doc(correctionId), doc);
    tx.create(markerRef, { payloadHash: hash, correctionId, adminUid, createdAt: FieldValue.serverTimestamp() });
    if (d.action === 'REVERSE') {
      tx.create(db.collection(CORRECTION_REVERSALS).doc(d.targetCorrectionId!), { targetCorrectionId: d.targetCorrectionId, reversalId: correctionId, adminUid, createdAt: FieldValue.serverTimestamp() });
    }
    if (d.action === 'ACKNOWLEDGE') {
      tx.set(db.collection(REVIEWS).doc(`${d.employeeUid}_${d.primaryDate}`), {
        employeeUid: d.employeeUid, date: d.primaryDate, acknowledgedDigest: ev.acknowledgedDigest, acknowledgedBy: adminUid,
        acknowledgedAt: FieldValue.serverTimestamp(), acknowledgementId: correctionId, lastReason: d.reason,
      });
    }
    return { kind: 'new' as const, ev };
  }, TX);

  if (out.kind === 'replay') {
    const snap = await db.collection(CORRECTIONS).doc(out.correctionId).get();
    const rec = parseCorrection(snap.id, snap.data());
    if (!rec) throw fail('internal', 'internal', 'Something went wrong. Please try again.');
    const summaries: Record<string, SummaryView> = {};
    for (const date of rec.dateKeys) {
      const s = await db.collection('daily_attendance').doc(`${rec.employeeUid}_${date}`).get();
      if (s.exists) summaries[date] = viewOfDoc(s.data()!);
    }
    return { correctionId: out.correctionId, affectedDates: rec.dateKeys, alreadyApplied: true, summaries };
  }

  // The correction is durable. Recalculate now through the normal fenced worker; the creation trigger is the safety net if any of this fails.
  const rec: CorrectionRecord = { ...out.ev.draft, id: correctionId };
  try {
    await enqueueForCorrection(deps, rec);
    await processEmployee(deps, rec.employeeUid);
  } catch (e) {
    logger.error('correction recalculation deferred to the trigger', { code: (e as { code?: unknown } | null)?.code ?? 'unknown' });
  }
  return { correctionId, affectedDates: out.ev.affectedDates, alreadyApplied: false, summaries: out.ev.proposed };
}

export async function applyCorrection(deps: AggDeps, adminUid: string, data: unknown): Promise<ApplyResult> {
  const i = parseApply(data);
  return commit(deps, adminUid, i.payload, i.basisRevision, i.requestId);
}

export async function acknowledgeReview(deps: AggDeps, adminUid: string, data: unknown): Promise<ApplyResult> {
  const i = parseAcknowledge(data);
  return commit(deps, adminUid, i.payload, i.basisRevision, i.requestId);
}

export async function reverseCorrection(deps: AggDeps, adminUid: string, data: unknown): Promise<ApplyResult> {
  const i = parseReverse(data);
  const snap = await deps.db.collection(CORRECTIONS).doc(i.correctionId).get();
  const target = parseCorrection(snap.id, snap.data());
  if (!target) throw fail('failed-precondition', 'TARGET_NOT_FOUND', 'The correction was not found.');
  const payload: Payload = { employeeUid: target.employeeUid, date: target.primaryDate, action: 'REVERSE', targetCorrectionId: target.id, reason: i.reason };
  return commit(deps, adminUid, payload, i.basisRevision, i.requestId);
}

/** Preview of a reversal addressed by correction id (the payload form needs the employee and date, which the record holds). */
export async function previewReversal(deps: AggDeps, correctionId: string, reason: string): Promise<PreviewResult> {
  const snap = await deps.db.collection(CORRECTIONS).doc(correctionId).get();
  const target = parseCorrection(snap.id, snap.data());
  if (!target) throw fail('failed-precondition', 'TARGET_NOT_FOUND', 'The correction was not found.');
  return previewCorrection(deps, { employeeUid: target.employeeUid, date: target.primaryDate, action: 'REVERSE', targetCorrectionId: target.id, reason });
}
