/**
 * Classification of the server's validation flags (exact names from `ingest_service.ts`). NOT all flags are equal:
 * informational flags describe delivery, undermining flags reduce confidence in WHEN or WHERE the event happened or whether
 * the employee was eligible. An unknown flag is undermining (fail safe).
 */
export type FlagClass = 'INFORMATIONAL' | 'UNDERMINING';

const KNOWN: Record<string, FlagClass> = {
  // Offline delivery is normal and says nothing about the detection itself.
  LATE_DELIVERY: 'INFORMATIONAL',
  // The device clock was ahead of the server beyond ordinary skew: the detection TIME is doubtful.
  CLOCK_AHEAD: 'UNDERMINING',
  // The office version is older than recorded history, or had been replaced when the device still used it.
  UNVERIFIED_OFFICE_VERSION: 'UNDERMINING',
  STALE_OFFICE_VERSION: 'UNDERMINING',
  // Location evidence contradicts or cannot support the event.
  LOCATION_INCONSISTENT: 'UNDERMINING',
  LOW_ACCURACY: 'UNDERMINING',
  // Historical employee eligibility (Task 7.4.1).
  UNVERIFIED_EMPLOYEE_ELIGIBILITY: 'UNDERMINING',
  ELIGIBILITY_TRANSITION_NEARBY: 'UNDERMINING',
  // Task 13: uploaded by a device whose authorization was revoked/replaced (accepted only as reviewable evidence).
  LATE_UPLOAD_AFTER_DEVICE_REVOCATION: 'UNDERMINING',
};

export function classifyFlag(flag: string): FlagClass {
  return KNOWN[flag] ?? 'UNDERMINING';
}

export const KNOWN_FLAGS: readonly string[] = Object.keys(KNOWN);

/**
 * Flags whose ONLY cause is the detection timestamp, so an administrator time correction resolves them for the EFFECTIVE event (the original
 * event and the correction record keep them forever):
 *  - CLOCK_AHEAD: detection time ahead of the server clock (a corrected time is validated not to be in the future);
 *  - ELIGIBILITY_TRANSITION_NEARBY / UNVERIFIED_EMPLOYEE_ELIGIBILITY: derived from the eligibility history AT the detection time; the engine
 *    re-derives the eligibility state at the corrected time itself (ELIGIBILITY_UNVERIFIED stays if that time is still unknown).
 * NOT timestamp-related (kept on the effective event): LOCATION_INCONSISTENT, LOW_ACCURACY (location evidence), UNVERIFIED_OFFICE_VERSION and
 * STALE_OFFICE_VERSION (device/office-version evidence; the office history is not re-evaluated for a corrected time, so conservatively kept),
 * LATE_UPLOAD_AFTER_DEVICE_REVOCATION (device), LATE_DELIVERY (informational delivery fact), any unknown flag, and the validation status
 * of anything else. Ambiguous timestamps, future events and ordering conditions are derived by the engine from the effective times, not flags.
 */
export const TIMESTAMP_FLAGS: readonly string[] = ['CLOCK_AHEAD', 'ELIGIBILITY_TRANSITION_NEARBY', 'UNVERIFIED_EMPLOYEE_ELIGIBILITY'];

/** The validation verdict of an event after its timestamp was corrected: timestamp-caused flags dropped, everything else unchanged. */
export function verdictAfterTimeCorrection(status: string, flags: readonly string[]): { validationStatus: string; validationFlags: string[] } {
  const remaining = flags.filter((f) => !TIMESTAMP_FLAGS.includes(f));
  const stillFlagged = remaining.some((f) => f !== 'LATE_DELIVERY');
  // ACCEPTED/FLAGGED is derived from the flags at ingestion; a FLAGGED event whose every remaining flag is informational becomes ACCEPTED again.
  // Any other status (never produced for stored events) is left untouched.
  const validationStatus = status === 'FLAGGED' && !stillFlagged && remaining.length < flags.length ? 'ACCEPTED' : status;
  return { validationStatus, validationFlags: remaining };
}
