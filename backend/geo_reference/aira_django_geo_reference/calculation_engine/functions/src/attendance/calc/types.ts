/**
 * Contracts of the pure daily attendance calculation engine (Task 7.4.2).
 *
 * The engine has NO Firebase dependency, reads NO clock and writes NOTHING. Every input is explicit, including the
 * `calculationAsOfMs` instant. Timestamps are integer milliseconds since the epoch (UTC); durations are integer seconds.
 */
/** 2: outside time is only the part of an outside interval lying between presence of the same date (attendance window); 1 counted it on every date the gap touched. */
export const CALCULATION_VERSION = 2;

/** A stored attendance event as the aggregation layer will hand it over (Timestamps already converted to ms). */
export interface AttendanceEventInput {
  id: string;
  employeeUid: string;
  officeId: string;
  officeConfigVersion: number;
  /** `CHECK_IN` | `CHECK_OUT` (kept as string: input is untrusted and validated, never assumed). */
  type: string;
  /** The ORIGINAL device detection time. Reconstruction uses this, never `receivedAt`. */
  detectedAtMs: number;
  /** Server-controlled. Used only to answer "what did the server know as of ...". Null/absent = unknown, treated as known. */
  receivedAtMs?: number | null;
  /** `GEOFENCE_TRANSITION` | `INITIAL_LOCATION_CHECK` | `BOOT_RECONCILIATION` */
  source: string;
  /** `BOUNDARY_TRANSITION` | `INITIAL_PRESENCE` | `RECONCILIATION` */
  classification: string;
  /** `ACCEPTED` | `FLAGGED` */
  validationStatus: string;
  validationFlags?: readonly string[];
  /** `NOT_AVAILABLE` | `NOT_CHECKED` | `CONSISTENT` | `INCONSISTENT` | `UNRELIABLE` */
  locationCheck?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  accuracyMeters?: number | null;
  registrationGeneration?: number | null;
  /**
   * Set ONLY by the correction layer (Task 14) on an administrator-added (`ADDED`) or administrator-time-corrected (`TIME_CORRECTED`)
   * event. Such an event is never a verified boundary: it belongs to the separate evidence tier `ADMIN` and never upgrades anything.
   */
  adminOrigin?: 'ADDED' | 'TIME_CORRECTED';
}

/**
 * TRUSTED eligibility input. Nothing on an attendance event proves that verified eligibility history existed when it was
 * accepted (an ACCEPTED event may predate the history), so the aggregation layer MUST supply the employee's history, built from
 * `employee_eligibility/{uid}`: its provenance and its transitions in time order (the first one is the initial state).
 * Without it every event's eligibility is UNKNOWN and nothing becomes confirmed. It is never fabricated.
 */
export interface EligibilityTimeline {
  /** PROVISIONED: complete since account creation (before the first transition the account did not exist: INACTIVE).
   *  BASELINE: verified only from the first transition; before it the state is UNKNOWN. */
  provenance: 'PROVISIONED' | 'BASELINE';
  transitions: readonly { effectiveAtMs: number; isActive: boolean }[];
}

/** The office geofence of one configuration version, for the compatibility check between a check-in and a check-out. */
export interface OfficeVersionGeometry {
  latitude: number;
  longitude: number;
  radiusMeters: number;
}

export interface CalculationInput {
  employeeUid: string;
  officeId: string;
  /** IANA zone in force for the office (current MVP: `Asia/Kolkata`). Validated; an invalid zone is an input error. */
  timezone: string;
  /** Local attendance dates to produce, `YYYY-MM-DD`. */
  dates: readonly string[];
  /** The instant of the calculation. Events detected after it are excluded; open intervals end here. */
  calculationAsOfMs: number;
  /**
   * The events of the employee, INCLUDING the surrounding context Task 7.4.3 must load: at least every event from the most
   * recent one before the earliest requested date's start (to know whether presence is carried over) up to the first one after
   * the latest requested date's end (to close an overnight interval), plus everything in between. Unordered input is fine.
   */
  events: readonly AttendanceEventInput[];
  eligibility?: EligibilityTimeline | null;
  /**
   * Office geometry per `officeConfigVersion`. Two events of different versions are paired ONLY when both versions are present
   * here with identical geometry; otherwise they are never bridged.
   */
  officeVersions?: Readonly<Record<number, OfficeVersionGeometry>> | null;
}

export type Grade = 'VERIFIED' | 'OBSERVED' | 'UNVERIFIED';
export type IntervalTier = 'CONFIRMED' | 'OBSERVED' | 'UNVERIFIED' | 'ADMIN';
export type PresenceState = 'INSIDE' | 'OUTSIDE' | 'UNKNOWN';
export type EligibilityState = 'ACTIVE' | 'INACTIVE' | 'UNKNOWN';

export type DayStatus =
  | 'NO_RECORDED_EVENTS' // nothing touches the date. NEVER "absent".
  | 'REVIEW_REQUIRED' // something undermines confidence or is contradictory
  | 'INCOMPLETE' // the day is closed but an entry or exit is missing
  | 'PROVISIONAL' // the day is ongoing, or presence is still open
  | 'COMPLETED_OBSERVED'; // closed, fully paired, nothing to review (still not "finalized": late events may arrive)

export interface OpenPresence {
  sinceMs: number;
  startEventId: string;
  basis: Grade;
  /** Elapsed time on THIS date, as of `calculationAsOfMs` (or until the eligibility boundary). NEVER part of confirmed totals. */
  elapsedSecondsInDate: number;
  carriedOver: boolean;
  /** Set when presence cannot be assumed beyond a known eligibility change. */
  endsAtEligibilityMs: number | null;
}

export interface OpenOutside {
  sinceMs: number;
  startEventId: string;
  elapsedSecondsInDate: number;
}

export interface DailyAttendanceSummary {
  employeeUid: string;
  officeId: string;
  /** Office-local date. */
  date: string;
  timezone: string;
  calculationVersion: number;
  calculationAsOfMs: number;
  dayStartMs: number;
  dayEndMs: number;
  dayLengthSeconds: number;

  /** Earliest VERIFIED boundary arrival detected within this date (carried-over presence is NOT an arrival). */
  firstCheckInMs: number | null;
  /** Latest VERIFIED boundary departure detected within this date. Provisional while the day is ongoing. */
  latestCheckOutMs: number | null;
  /** Earliest moment on this date at which any usable event shows presence (includes initial presence/reconciliation). */
  firstObservedPresenceMs: number | null;

  /** Completed presence between two verified, eligible, compatible boundary events. */
  confirmedPresenceSeconds: number;
  /** Completed presence that starts or ends with an initial-presence/reconciliation event (observed, not a verified crossing). */
  observedPresenceSeconds: number;
  /** Completed presence involving flagged/unverified events, unknown eligibility, or presence across an eligibility gap. */
  unverifiedPresenceSeconds: number;
  /** Presence time that fell inside a KNOWN inactive period (excluded from everything). */
  ineligiblePresenceSeconds: number;
  /** The part of confirmed presence that started before this date (an overnight interval), shown separately from new arrivals. */
  carriedOverConfirmedSeconds: number;
  carriedOverPresence: boolean;

  confirmedBreakSeconds: number;
  /** Outside time that cannot be confirmed (unverified ends, eligibility gaps, incompatible configurations). */
  unconfirmedOutsideSeconds: number;

  checkInCount: number;
  checkOutCount: number;
  verifiedCheckInCount: number;
  verifiedCheckOutCount: number;
  initialPresenceCount: number;
  flaggedEventCount: number;
  eligibilityUnverifiedEventCount: number;
  ineligibleEventCount: number;
  ambiguousEventCount: number;
  repeatedCheckInCount: number;
  repeatedCheckOutCount: number;
  unmatchedCheckInCount: number;
  unmatchedCheckOutCount: number;
  duplicateEventCount: number;
  conflictingEventCount: number;
  futureEventCount: number;
  eligibilityGapCount: number;

  presence: { state: PresenceState; basis: Grade | 'NONE'; atMs: number };
  openPresence: OpenPresence | null;
  openOutside: OpenOutside | null;

  /** True once `calculationAsOfMs` is at/after the end of the local day. A closed day can still change (late events). */
  dayClosed: boolean;
  status: DayStatus;
  reviewRequired: boolean;
  reviewReasons: readonly string[];

  /**
   * Present ONLY when the calculation contained an administrator-added or administrator-time-corrected event (Task 14).
   * Presence in tier ADMIN; never part of the verified `confirmedPresenceSeconds`.
   */
  adminCorrectedPresenceSeconds?: number;
  /** Outside time with an ADMIN endpoint: it is eligible break time (included in `confirmedBreakSeconds`) and reported here separately. */
  adminCorrectedBreakSeconds?: number;

  /** Shape-compatible with the existing `daily_attendance` model; `status` is only OPEN or INCOMPLETE (never FINALIZED). */
  compat: {
    firstCheckIn: number | null;
    lastCheckOut: number | null;
    presenceSeconds: number;
    breakSeconds: number;
    checkInCount: number;
    checkOutCount: number;
    currentStatus: PresenceState;
    status: 'OPEN' | 'INCOMPLETE';
  };
}

export interface IntervalRecord {
  kind: 'PRESENCE' | 'OUTSIDE';
  startMs: number;
  endMs: number;
  startEventId: string;
  endEventId: string;
  tier: IntervalTier;
  /** True when a known/unknown eligibility gap lies inside the interval. */
  spansEligibilityGap: boolean;
}

export interface CalculationDiagnostics {
  receivedEvents: number;
  invalidEventIds: readonly string[];
  foreignEventCount: number;
  futureEventIds: readonly string[];
  notYetReceivedEventIds: readonly string[];
  duplicateEventIds: readonly string[];
  conflictingEventIds: readonly string[];
  ineligibleEventIds: readonly string[];
  ambiguousEventIds: readonly string[];
  eligibilityTimelineProvided: boolean;
  eligibilityTimelineValid: boolean;
}

export interface CalculationResult {
  calculationVersion: number;
  calculationAsOfMs: number;
  summaries: readonly DailyAttendanceSummary[];
  /** Every constructed interval (traceability for tests and review). Deterministically ordered. */
  intervals: readonly IntervalRecord[];
  diagnostics: CalculationDiagnostics;
}

export class CalculationInputError extends Error {
  constructor(public readonly code: string, message: string) {
    super(message);
    this.name = 'CalculationInputError';
  }
}
