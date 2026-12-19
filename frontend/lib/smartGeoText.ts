// Plain-words labels for the Smart Geo HR screen: what a phone state means, and why one person could not be switched.
import type { SmartGeoDeviceState } from "@/types/smartGeo";

export const DEVICE_STATE_LABEL: Record<SmartGeoDeviceState, string> = {
  none: "No phone yet",
  active: "Phone ready",
  suspended: "Signed out",
  revoked: "Phone removed",
};

const FAILURE_LABEL: Record<string, string> = {
  NOT_IN_BRANCH: "Not in this branch any more",
  BRANCH_GEOFENCE_NOT_CONFIGURED: "The branch has no office location set up",
  BRANCH_INACTIVE: "The branch is not active",
  NOT_AUTHORIZED: "Outside your access",
};

/** Why someone still needs a phone code from HR after "Turn on and email codes". Anyone not listed here needs nothing. */
export const CODE_PROBLEM_LABEL: Record<string, string> = {
  email_failed: "The email could not be sent. Use Phone code on their row.",
  no_email: "No email address. Use Phone code on their row.",
  failed: "A code could not be created. Use Phone code on their row.",
};

/** The reason for one failed person, in plain words; an unknown code is shown as it is so nothing is hidden. */
export function failureLabel(code: string): string {
  return FAILURE_LABEL[code] ?? code;
}
