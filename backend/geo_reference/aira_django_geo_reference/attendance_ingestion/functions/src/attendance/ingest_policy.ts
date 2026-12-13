/**
 * Attendance ingestion policy: every number here is a documented, conservative decision
 * (see docs/architecture/attendance_ingestion.md). Device clocks and locations are UNTRUSTED.
 */
export const SCHEMA_VERSION = 1;

// ---- abuse bounds ----
export const MAX_BATCH_EVENTS = 50; // equals the native queue batch size
export const MAX_REQUEST_BYTES = 128 * 1024;
export const RATE_WINDOW_MS = 5 * 60 * 1000;
export const MAX_REQUESTS_PER_WINDOW = 30;
export const MAX_EVENTS_PER_WINDOW = 1000;
export const MAX_EVENTS_PER_DAY = 5000;

// ---- timestamps ----
/** Phones drift by seconds to a few minutes; 10 minutes tolerates that without trusting arbitrary skew. */
export const CLOCK_SKEW_TOLERANCE_MS = 10 * 60 * 1000;
/** A detection up to a minute in the future is ordinary skew: not even flagged. */
export const FUTURE_NO_FLAG_MS = 60 * 1000;
/** The app did not exist before this; anything earlier is invalid. */
export const MIN_DETECTED_AT_MS = Date.UTC(2025, 0, 1);
/** A device may legitimately be offline for weeks; beyond ~13 months is not a delayed event but garbage. */
export const MAX_EVENT_AGE_MS = 400 * 24 * 60 * 60 * 1000;
/** Informational flag only: late delivery is normal for offline devices. */
export const LATE_DELIVERY_FLAG_MS = 24 * 60 * 60 * 1000;

// ---- location ----
export const MAX_ACCURACY_M = 10_000; // beyond this the number is not a plausible accuracy
export const LOW_ACCURACY_M = 500; // too imprecise to say anything about inside/outside
/** Android geofence events lag the real crossing and use low-power fixes: allow a generous margin. */
export const slackMeters = (radiusMeters: number) => Math.max(100, 0.25 * radiusMeters);
/** The native one-shot checks only report "inside" when the whole accuracy circle is inside. */
export const INITIAL_INSIDE_TOLERANCE_M = 25;

// ---- enums (exactly the native contract; no value is added or renamed) ----
export const EVENT_TYPES = ['CHECK_IN', 'CHECK_OUT'] as const;
export const SOURCES = ['GEOFENCE_TRANSITION', 'INITIAL_LOCATION_CHECK', 'BOOT_RECONCILIATION'] as const;
export const CLASSIFICATIONS = ['BOUNDARY_TRANSITION', 'INITIAL_PRESENCE', 'RECONCILIATION'] as const;
export const REJECTED_DEBUG_VALUES = ['INJECTED_TEST'];

export const OFFICE_ID = 'main';

export type EventType = (typeof EVENT_TYPES)[number];
export type Source = (typeof SOURCES)[number];
export type Classification = (typeof CLASSIFICATIONS)[number];

/** Which (source, classification, type) combinations the native layer can actually produce. */
export function validCombination(source: Source, classification: Classification, type: EventType): boolean {
  switch (source) {
    case 'GEOFENCE_TRANSITION': return classification === 'BOUNDARY_TRANSITION';
    case 'INITIAL_LOCATION_CHECK': return classification === 'INITIAL_PRESENCE' && type === 'CHECK_IN'; // outside = no event
    case 'BOOT_RECONCILIATION': return classification === 'RECONCILIATION';
  }
}
