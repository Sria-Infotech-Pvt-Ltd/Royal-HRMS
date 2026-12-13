import { classifyFlag } from './flags';
import { normalizeTimeline, segments, stateAt, type NormalizedTimeline, type Seg } from './eligibility_timeline';
import { assertTimezone, dayBounds, isValidDate, localDateOf } from './local_time';
import {
  CALCULATION_VERSION, CalculationInputError,
  type AttendanceEventInput, type CalculationInput, type CalculationResult, type DailyAttendanceSummary, type DayStatus,
  type EligibilityState, type Grade, type IntervalRecord, type IntervalTier, type OpenOutside, type OpenPresence, type PresenceState,
} from './types';

/** A normalized, trusted-structure event. Never a mutation of the input. */
interface NEvent {
  id: string;
  type: 'CHECK_IN' | 'CHECK_OUT';
  t: number;
  version: number;
  grade: Grade;
  boundary: boolean;
  nonBoundary: boolean; // initial presence / reconciliation
  flagged: boolean; // validation status / undermining flags
  admin: boolean; // administrator-added / administrator-time-corrected (tier ADMIN)
  eligibility: EligibilityState;
}

interface Interval extends IntervalRecord {
  segs: Seg[];
}

const MAX_SAFE = Number.MAX_SAFE_INTEGER;
const BOUNDARY_SOURCE = 'GEOFENCE_TRANSITION';
const BOUNDARY_CLASS = 'BOUNDARY_TRANSITION';
const NON_BOUNDARY = new Set(['INITIAL_PRESENCE', 'RECONCILIATION']);
const NON_BOUNDARY_SOURCES = new Set(['INITIAL_LOCATION_CHECK', 'BOOT_RECONCILIATION']);

const tierOf = (g: Grade): IntervalTier => (g === 'VERIFIED' ? 'CONFIRMED' : g === 'OBSERVED' ? 'OBSERVED' : 'UNVERIFIED');
const minGrade = (a: Grade, b: Grade): Grade => (a === 'UNVERIFIED' || b === 'UNVERIFIED' ? 'UNVERIFIED' : a === 'OBSERVED' || b === 'OBSERVED' ? 'OBSERVED' : 'VERIFIED');
const secs = (ms: number) => Math.floor(ms / 1000);
const uniqSorted = (xs: Iterable<string>) => [...new Set(xs)].sort();
const isInt = (n: unknown): n is number => typeof n === 'number' && Number.isInteger(n);

function signature(e: AttendanceEventInput): string {
  return JSON.stringify([
    e.type, e.detectedAtMs, e.officeConfigVersion, e.source, e.classification,
    e.latitude ?? null, e.longitude ?? null, e.accuracyMeters ?? null,
  ]);
}
/** A total order over a copy's FULL content, so which duplicate is kept never depends on input order. */
const fullKey = (e: AttendanceEventInput) => JSON.stringify([signature(e), e.validationStatus, [...(e.validationFlags ?? [])].sort(), e.locationCheck ?? null, e.receivedAtMs ?? null]);

function gradeOf(e: AttendanceEventInput, eligibility: EligibilityState): { grade: Grade; boundary: boolean; nonBoundary: boolean; flagged: boolean; admin: boolean } {
  if (e.adminOrigin === 'ADDED' || e.adminOrigin === 'TIME_CORRECTED') {
    // Never a geofence transition and never upgraded evidence. An administrator-added event carries no device evidence at all; a
    // time-corrected one keeps the validation verdict of the device event it was derived from.
    const flags = e.adminOrigin === 'ADDED' ? [] : e.validationFlags ?? [];
    const flagged = e.adminOrigin === 'ADDED'
      ? false
      : e.validationStatus !== 'ACCEPTED' || flags.some((f) => classifyFlag(f) === 'UNDERMINING') || e.locationCheck === 'INCONSISTENT' || e.locationCheck === 'UNRELIABLE';
    return { grade: 'UNVERIFIED', boundary: false, nonBoundary: false, flagged, admin: true };
  }
  const boundary = e.source === BOUNDARY_SOURCE && e.classification === BOUNDARY_CLASS;
  const nonBoundary = NON_BOUNDARY.has(e.classification) && NON_BOUNDARY_SOURCES.has(e.source);
  const flags = e.validationFlags ?? [];
  const flagged =
    e.validationStatus !== 'ACCEPTED' || flags.some((f) => classifyFlag(f) === 'UNDERMINING') ||
    e.locationCheck === 'INCONSISTENT' || e.locationCheck === 'UNRELIABLE';
  let grade: Grade = boundary ? 'VERIFIED' : nonBoundary ? 'OBSERVED' : 'UNVERIFIED'; // an unknown combination is never verified
  if (flagged || eligibility === 'UNKNOWN') grade = 'UNVERIFIED';
  return { grade, boundary, nonBoundary, flagged, admin: false };
}

/** The evidence label of an event for review timelines (`ADMIN` for administrator-added / time-corrected events). */
export function eventGradeLabel(e: AttendanceEventInput, timeline: NormalizedTimeline | null): Grade | 'ADMIN' {
  const g = gradeOf(e, stateAt(timeline, e.detectedAtMs));
  return g.admin ? 'ADMIN' : g.grade;
}

function validateInput(input: CalculationInput): void {
  if (!input.employeeUid || !input.officeId) throw new CalculationInputError('INVALID_SCOPE', 'employeeUid and officeId are required.');
  if (!isInt(input.calculationAsOfMs) || input.calculationAsOfMs <= 0 || input.calculationAsOfMs > MAX_SAFE) {
    throw new CalculationInputError('INVALID_AS_OF', 'calculationAsOfMs must be a positive integer.');
  }
  assertTimezone(input.timezone);
  if (!Array.isArray(input.dates) || input.dates.length === 0) throw new CalculationInputError('INVALID_DATES', 'At least one date is required.');
  for (const d of input.dates) if (!isValidDate(d)) throw new CalculationInputError('INVALID_DATES', `"${String(d)}" is not a valid YYYY-MM-DD date.`);
  if (new Set(input.dates).size !== input.dates.length) throw new CalculationInputError('INVALID_DATES', 'Dates must be unique.');
}

export function calculateDailyAttendance(input: CalculationInput): CalculationResult {
  validateInput(input);
  const { timezone, calculationAsOfMs: asOf } = input;
  const timeline: NormalizedTimeline | null = normalizeTimeline(input.eligibility);
  const dateOf = (ms: number) => localDateOf(ms, timezone);

  // ---------------------------------------------------------------- 1. scope, structure, duplicates
  const invalidIds: string[] = [];
  let foreign = 0;
  const byId = new Map<string, AttendanceEventInput[]>();
  input.events.forEach((e, i) => {
    if (e === null || typeof e !== 'object') { invalidIds.push(`#${i}`); return; }
    if (e.employeeUid !== input.employeeUid || e.officeId !== input.officeId) { foreign++; return; }
    const ok =
      typeof e.id === 'string' && e.id.length > 0 && (e.type === 'CHECK_IN' || e.type === 'CHECK_OUT') && isInt(e.detectedAtMs) &&
      e.detectedAtMs > 0 && e.detectedAtMs <= MAX_SAFE && isInt(e.officeConfigVersion) && e.officeConfigVersion >= 1;
    if (!ok) { invalidIds.push(typeof e.id === 'string' && e.id ? e.id : `#${i}`); return; }
    const list = byId.get(e.id);
    if (list) list.push(e);
    else byId.set(e.id, [e]);
  });

  const duplicateIds = new Set<string>();
  const conflictingIds = new Set<string>();
  const conflictingCopies: AttendanceEventInput[] = [];
  const kept: AttendanceEventInput[] = [];
  const extraCopies: AttendanceEventInput[] = [];
  for (const [id, copies] of byId) {
    if (new Set(copies.map(signature)).size > 1) { // same id, different content: nothing about it can be trusted
      conflictingIds.add(id);
      conflictingCopies.push(...copies);
      continue;
    }
    const sorted = [...copies].sort((a, b) => (fullKey(a) < fullKey(b) ? -1 : fullKey(a) > fullKey(b) ? 1 : 0));
    kept.push(sorted[0]);
    if (sorted.length > 1) { duplicateIds.add(id); extraCopies.push(...sorted.slice(1)); }
  }

  // ---------------------------------------------------------------- 2. as-of filter, eligibility, grading
  const futureIds: string[] = [];
  const futureEvents: AttendanceEventInput[] = [];
  const notYetReceivedIds: string[] = [];
  const ineligible: NEvent[] = [];
  const considered: NEvent[] = [];
  for (const e of kept) {
    if (e.detectedAtMs > asOf) { futureIds.push(e.id); futureEvents.push(e); continue; }
    if (typeof e.receivedAtMs === 'number' && Number.isFinite(e.receivedAtMs) && e.receivedAtMs > asOf) { notYetReceivedIds.push(e.id); continue; }
    let eligibility = stateAt(timeline, e.detectedAtMs);
    // Ingestion accepts an event within the device-clock tolerance of an eligibility transition WITH an explicit flag (it cannot tell which
    // side of the transition the real moment was). Honour that verdict: such an event is unverified, not "known ineligible" (which would drop it).
    if (eligibility === 'INACTIVE' && (e.validationFlags ?? []).includes('ELIGIBILITY_TRANSITION_NEARBY')) eligibility = 'UNKNOWN';
    const g = gradeOf(e, eligibility);
    const n: NEvent = {
      id: e.id, type: e.type as 'CHECK_IN' | 'CHECK_OUT', t: e.detectedAtMs, version: e.officeConfigVersion, grade: g.grade,
      boundary: g.boundary, nonBoundary: g.nonBoundary, flagged: g.flagged, admin: g.admin, eligibility,
    };
    if (eligibility === 'INACTIVE') ineligible.push(n); // known-ineligible: never contributes to anything
    else considered.push(n);
  }

  // ---------------------------------------------------------------- 3. deterministic order and equal-timestamp groups
  considered.sort((a, b) => a.t - b.t || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  const groups: NEvent[][] = [];
  for (const e of considered) {
    const g = groups[groups.length - 1];
    if (g && g[0].t === e.t) g.push(e);
    else groups.push([e]);
  }

  const compatible = (a: NEvent, b: NEvent): boolean => {
    if (a.version === b.version) return true;
    const ga = input.officeVersions?.[a.version];
    const gb = input.officeVersions?.[b.version];
    return !!ga && !!gb && ga.latitude === gb.latitude && ga.longitude === gb.longitude && ga.radiusMeters === gb.radiusMeters;
  };

  // ---------------------------------------------------------------- 4. pairing state machine
  const intervals: Interval[] = [];
  const unmatchedIn: NEvent[] = [];
  const unmatchedOut: NEvent[] = [];
  const repeatedIn: NEvent[] = [];
  const repeatedOut: NEvent[] = [];
  const ambiguous: NEvent[] = [];
  const ambiguousSet = new Set<NEvent>();
  let open: NEvent | null = null;
  let lastOut: NEvent | null = null; // set ONLY by a check-out that closed an interval

  const abandonOpen = () => { if (open) { unmatchedIn.push(open); open = null; } };
  const addInterval = (kind: 'PRESENCE' | 'OUTSIDE', a: NEvent, b: NEvent) => {
    const segs = segments(timeline, a.t, b.t);
    const gap = segs.some((s) => s.state !== 'ACTIVE');
    let tier: IntervalTier = a.admin || b.admin ? 'ADMIN' : tierOf(minGrade(a.grade, b.grade)); // `min` never promotes an ADMIN endpoint
    if (kind === 'OUTSIDE' && gap) tier = 'UNVERIFIED'; // a break straddling an eligibility change is never confirmed
    intervals.push({ kind, startMs: a.t, endMs: b.t, startEventId: a.id, endEventId: b.id, tier, spansEligibilityGap: gap, segs });
  };

  for (const group of groups) {
    const types = new Set(group.map((e) => e.type));
    if (types.size > 1) {
      // Same instant, opposite transitions: the real order cannot be inferred. Nothing is paired through it.
      ambiguous.push(...group);
      group.forEach((g) => ambiguousSet.add(g));
      abandonOpen();
      lastOut = null;
      continue;
    }
    const first = group[0];
    for (const extra of group.slice(1)) (extra.type === 'CHECK_IN' ? repeatedIn : repeatedOut).push(extra); // same type, same instant
    if (first.type === 'CHECK_IN') {
      if (open) {
        // Repeated check-in (conservative policy): the earlier entry is NOT bridged to a later exit; it is reported as unmatched and
        // the interval starts at the LATER entry, so no overlapping interval and no unproven time can be counted.
        repeatedIn.push(first);
        unmatchedIn.push(open);
        open = first;
      } else {
        if (lastOut && compatible(lastOut, first)) addInterval('OUTSIDE', lastOut, first);
        lastOut = null;
        open = first;
      }
    } else if (open && compatible(open, first)) {
      addInterval('PRESENCE', open, first);
      open = null;
      lastOut = first;
    } else {
      abandonOpen(); // an incompatible exit cannot close it
      unmatchedOut.push(first);
      if (lastOut) repeatedOut.push(first);
      lastOut = null;
    }
  }

  // ---------------------------------------------------------------- 5. open intervals as of calculationAsOf
  const eligibilityEnd = (fromMs: number): number | null => {
    const s = segments(timeline, fromMs, asOf + 1).find((x) => x.state !== 'ACTIVE');
    return s ? s.startMs : null;
  };
  let openPresence: { ev: NEvent; endsAt: number | null; capMs: number } | null = null;
  if (open) {
    const ev: NEvent = open;
    const endsAt = eligibilityEnd(ev.t);
    openPresence = { ev, endsAt, capMs: endsAt === null ? asOf : Math.min(asOf, endsAt) };
  }
  const openOutsideRaw = lastOut ? { ev: lastOut as NEvent, capMs: asOf } : null;

  // ---------------------------------------------------------------- 6. per-date summaries
  const dateKey = (ms: number) => dateOf(ms);
  const countByDate = <T extends { t: number }>(xs: readonly T[], date: string, pred: (x: T) => boolean = () => true) =>
    xs.filter((x) => dateKey(x.t) === date && pred(x)).length;
  const inputByDate = (xs: readonly AttendanceEventInput[], date: string) => xs.filter((x) => dateKey(x.detectedAtMs) === date).length;

  const hasAdmin = considered.some((e) => e.admin) || ineligible.some((e) => e.admin);
  const summaries: DailyAttendanceSummary[] = [...input.dates].sort().map((date) => {
    const { startMs: ds, endMs: de } = dayBounds(date, timezone);
    const overlap = (a: number, b: number) => Math.max(0, Math.min(b, de) - Math.max(a, ds));

    let confirmed = 0, observed = 0, unverified = 0, ineligiblePresence = 0, carriedConfirmed = 0, breaks = 0, unconfirmedOutside = 0, gaps = 0;
    let adminPresence = 0, adminBreak = 0;
    let touches = false;

    // The date's ATTENDANCE WINDOW: from the earliest to the latest moment of presence (any tier, completed or open) inside this date. Outside
    // time is only ever the part of a completed outside interval that lies BETWEEN presence of the same date: never before the first check-in,
    // never after the last check-out, never the rest of a day. No presence on the date -> empty window -> no outside time.
    let winStart = Infinity, winEnd = -Infinity;
    const extendWindow = (a: number, b: number) => { winStart = Math.min(winStart, Math.max(a, ds)); winEnd = Math.max(winEnd, Math.min(b, de)); };
    for (const iv of intervals) if (iv.kind === 'PRESENCE' && overlap(iv.startMs, iv.endMs) > 0) extendWindow(iv.startMs, iv.endMs);
    if (openPresence && openPresence.ev.t < de && openPresence.capMs > ds) extendWindow(openPresence.ev.t, openPresence.capMs);
    const overlapWindow = (a: number, b: number) => (winStart < winEnd ? Math.max(0, Math.min(b, winEnd) - Math.max(a, winStart)) : 0);

    for (const iv of intervals) {
      if (iv.kind === 'OUTSIDE') {
        const piece = secs(overlapWindow(iv.startMs, iv.endMs));
        if (iv.tier === 'CONFIRMED' && !iv.spansEligibilityGap) breaks += piece;
        else if (iv.tier === 'ADMIN' && !iv.spansEligibilityGap) { breaks += piece; adminBreak += piece; }
        else unconfirmedOutside += piece;
        continue;
      }
      if (overlap(iv.startMs, iv.endMs) === 0) continue;
      touches = true;
      if (iv.kind === 'PRESENCE') {
        if (iv.spansEligibilityGap) gaps++;
        let afterGap = false;
        for (const s of iv.segs) {
          const piece = secs(overlap(s.startMs, s.endMs));
          if (s.state !== 'ACTIVE') { afterGap = true; }
          if (piece === 0) continue;
          if (s.state === 'INACTIVE') ineligiblePresence += piece;
          else if (s.state === 'UNKNOWN') unverified += piece;
          else if (afterGap) unverified += piece; // presence after a gap is not established by any event inside that period
          else if (iv.tier === 'ADMIN') adminPresence += piece; // never added to verified presence
          else if (iv.tier === 'CONFIRMED') { confirmed += piece; if (iv.startMs < ds) carriedConfirmed += piece; }
          else if (iv.tier === 'OBSERVED') observed += piece;
          else unverified += piece;
        }
      }
    }

    let openPres: OpenPresence | null = null;
    if (openPresence && openPresence.ev.t < de && openPresence.capMs > ds) {
      const elapsed = secs(Math.max(0, Math.min(openPresence.capMs, de) - Math.max(openPresence.ev.t, ds)));
      touches = true;
      openPres = {
        sinceMs: openPresence.ev.t, startEventId: openPresence.ev.id, basis: openPresence.ev.grade, elapsedSecondsInDate: elapsed,
        carriedOver: openPresence.ev.t < ds, endsAtEligibilityMs: openPresence.endsAt,
      };
    }
    let openOut: OpenOutside | null = null;
    if (openOutsideRaw && openOutsideRaw.ev.t < de && openOutsideRaw.capMs > ds) {
      // Being known-outside since an earlier departure is state, not a recorded day: it does NOT make a date "touched" (otherwise every
      // employee would get a summary for every day they are simply not at the office). It is still reported as `openOutside`.
      openOut = {
        sinceMs: openOutsideRaw.ev.t, startEventId: openOutsideRaw.ev.id,
        elapsedSecondsInDate: secs(Math.max(0, Math.min(openOutsideRaw.capMs, de) - Math.max(openOutsideRaw.ev.t, ds))),
      };
    }

    const inDate = (e: NEvent) => dateKey(e.t) === date;
    const usable = considered.filter(inDate).filter((e) => !ambiguousSet.has(e));
    const arrivals = usable.filter((e) => e.type === 'CHECK_IN' && e.grade === 'VERIFIED' && e.boundary);
    const departures = usable.filter((e) => e.type === 'CHECK_OUT' && e.grade === 'VERIFIED' && e.boundary);
    const observedStarts = usable.filter((e) => e.type === 'CHECK_IN' && e.grade !== 'UNVERIFIED');
    const dated = considered.filter(inDate).length + countByDate(ineligible, date) + inputByDate(futureEvents, date) + inputByDate(conflictingCopies, date);

    // The presence state at the end of the date, or at calculationAsOf for a date that is not over yet.
    const atMs = Math.min(asOf, de);
    let state: PresenceState = 'UNKNOWN';
    let basis: Grade | 'NONE' = 'NONE';
    const here = (a: number, b: number) => a <= atMs && atMs < b;
    const eligibleHere = stateAt(timeline, atMs) === 'ACTIVE';
    if (openPresence && openPresence.ev.t <= atMs && atMs <= openPresence.capMs && !(openPresence.endsAt !== null && atMs >= openPresence.endsAt)) {
      state = 'INSIDE'; basis = openPresence.ev.grade;
    } else if (openOutsideRaw && openOutsideRaw.ev.t <= atMs) {
      state = 'OUTSIDE'; basis = openOutsideRaw.ev.grade;
    } else {
      const iv = intervals.find((x) => here(x.startMs, x.endMs));
      if (iv) { state = iv.kind === 'PRESENCE' ? 'INSIDE' : 'OUTSIDE'; basis = iv.tier === 'CONFIRMED' ? 'VERIFIED' : iv.tier === 'OBSERVED' ? 'OBSERVED' : 'UNVERIFIED'; }
    }
    if (state !== 'UNKNOWN' && !eligibleHere) { state = 'UNKNOWN'; basis = 'NONE'; } // presence is never asserted inside an inactive/unknown period

    const counts = {
      checkInCount: usable.filter((e) => e.type === 'CHECK_IN').length,
      checkOutCount: usable.filter((e) => e.type === 'CHECK_OUT').length,
      verifiedCheckInCount: arrivals.length,
      verifiedCheckOutCount: departures.length,
      initialPresenceCount: usable.filter((e) => e.nonBoundary).length,
      flaggedEventCount: considered.filter(inDate).filter((e) => e.flagged).length,
      eligibilityUnverifiedEventCount: considered.filter(inDate).filter((e) => e.eligibility === 'UNKNOWN').length,
      ineligibleEventCount: countByDate(ineligible, date),
      ambiguousEventCount: countByDate(ambiguous, date),
      repeatedCheckInCount: countByDate(repeatedIn, date),
      repeatedCheckOutCount: countByDate(repeatedOut, date),
      unmatchedCheckInCount: countByDate(unmatchedIn, date),
      unmatchedCheckOutCount: countByDate(unmatchedOut, date),
      duplicateEventCount: inputByDate(extraCopies, date),
      conflictingEventCount: inputByDate(conflictingCopies, date),
      futureEventCount: inputByDate(futureEvents, date),
    };

    const reasons = new Set<string>();
    if (counts.flaggedEventCount > 0) reasons.add('FLAGGED_EVENTS');
    if (counts.eligibilityUnverifiedEventCount > 0) reasons.add('ELIGIBILITY_UNVERIFIED');
    if (counts.ineligibleEventCount > 0) reasons.add('KNOWN_INELIGIBLE_EVENTS');
    if (counts.ambiguousEventCount > 0) reasons.add('AMBIGUOUS_TIMESTAMPS');
    if (counts.repeatedCheckInCount + counts.repeatedCheckOutCount > 0) reasons.add('REPEATED_TRANSITIONS');
    if (counts.conflictingEventCount > 0) reasons.add('CONFLICTING_EVENT_CONTENT');
    if (counts.futureEventCount > 0) reasons.add('FUTURE_EVENTS');
    if (gaps > 0) reasons.add('ELIGIBILITY_GAP');
    if (unverified > 0) reasons.add('UNVERIFIED_PRESENCE');
    if (ineligiblePresence > 0) reasons.add('INELIGIBLE_PRESENCE_TIME');
    if (unconfirmedOutside > 0) reasons.add('UNCONFIRMED_OUTSIDE_TIME');
    const reviewReasons = [...reasons].sort();

    const dayClosed = asOf >= de;
    let status: DayStatus;
    if (dated === 0 && !touches) status = 'NO_RECORDED_EVENTS';
    else if (reviewReasons.length > 0) status = 'REVIEW_REQUIRED';
    else if (dayClosed && counts.unmatchedCheckInCount + counts.unmatchedCheckOutCount > 0) status = 'INCOMPLETE';
    else if (!dayClosed || openPres !== null) status = 'PROVISIONAL';
    else status = 'COMPLETED_OBSERVED';

    const firstCheckInMs = arrivals.length ? arrivals[0].t : null;
    const latestCheckOutMs = departures.length ? departures[departures.length - 1].t : null;
    return {
      employeeUid: input.employeeUid, officeId: input.officeId, date, timezone,
      calculationVersion: CALCULATION_VERSION, calculationAsOfMs: asOf, dayStartMs: ds, dayEndMs: de, dayLengthSeconds: secs(de - ds),
      firstCheckInMs, latestCheckOutMs, firstObservedPresenceMs: observedStarts.length ? observedStarts[0].t : null,
      confirmedPresenceSeconds: confirmed, observedPresenceSeconds: observed, unverifiedPresenceSeconds: unverified,
      ineligiblePresenceSeconds: ineligiblePresence, carriedOverConfirmedSeconds: carriedConfirmed,
      carriedOverPresence: intervals.some((iv) => iv.kind === 'PRESENCE' && iv.startMs < ds && overlap(iv.startMs, iv.endMs) > 0) || (openPres?.carriedOver ?? false),
      confirmedBreakSeconds: breaks, unconfirmedOutsideSeconds: unconfirmedOutside,
      ...(hasAdmin ? { adminCorrectedPresenceSeconds: adminPresence, adminCorrectedBreakSeconds: adminBreak } : {}),
      ...counts, eligibilityGapCount: gaps,
      presence: { state, basis, atMs }, openPresence: openPres, openOutside: openOut,
      dayClosed, status, reviewRequired: reviewReasons.length > 0, reviewReasons,
      compat: {
        firstCheckIn: firstCheckInMs, lastCheckOut: latestCheckOutMs, presenceSeconds: confirmed, breakSeconds: breaks,
        checkInCount: counts.checkInCount, checkOutCount: counts.checkOutCount, currentStatus: state,
        status: status === 'INCOMPLETE' ? 'INCOMPLETE' : 'OPEN',
      },
    };
  });

  const publicIntervals: IntervalRecord[] = intervals
    .map(({ segs: _segs, ...rest }) => rest)
    .sort((a, b) => a.startMs - b.startMs || a.endMs - b.endMs || (a.kind < b.kind ? -1 : 1));
  return {
    calculationVersion: CALCULATION_VERSION, calculationAsOfMs: asOf, summaries, intervals: publicIntervals,
    diagnostics: {
      receivedEvents: input.events.length, invalidEventIds: uniqSorted(invalidIds), foreignEventCount: foreign,
      futureEventIds: uniqSorted(futureIds), notYetReceivedEventIds: uniqSorted(notYetReceivedIds),
      duplicateEventIds: uniqSorted(duplicateIds), conflictingEventIds: uniqSorted(conflictingIds),
      ineligibleEventIds: uniqSorted(ineligible.map((e) => e.id)), ambiguousEventIds: uniqSorted(ambiguous.map((e) => e.id)),
      eligibilityTimelineProvided: input.eligibility !== undefined && input.eligibility !== null,
      eligibilityTimelineValid: timeline !== null,
    },
  };
}
