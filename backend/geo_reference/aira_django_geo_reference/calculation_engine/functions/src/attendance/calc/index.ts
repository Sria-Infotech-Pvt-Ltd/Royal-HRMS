export { calculateDailyAttendance, eventGradeLabel } from './engine';
export * from './types';
export { classifyFlag, KNOWN_FLAGS, TIMESTAMP_FLAGS, verdictAfterTimeCorrection, type FlagClass } from './flags';
export { normalizeTimeline, stateAt as eligibilityAt, segments as eligibilitySegments } from './eligibility_timeline';
export { dayBounds, dayStartMs, localDateOf, nextDate, isValidDate } from './local_time';
