// Which consent wording the registration screens show (plan Phase 3), and the version that goes with it. The v3 wording
// (it mentions the face picture checked on the server) is shown while the server face check is on (the switches'
// `server_crop`, or NEXT_PUBLIC_FACE_SERVER_CROP=1); otherwise the v2 wording, exactly as before.
//
// The browser SENDS the version of the notice it displayed with every registration (consent_text_version); the server
// stores it after checking it is a known one, and refuses v2 while its server check is on (409, code
// CONSENT_OUTDATED_CODE) - the screen then shows the v3 notice again. The two values below must equal the backend's
// FACE_CONSENT_TEXT_VERSION / FACE_CONSENT_TEXT_VERSION_SERVER_CHECK (apps/attendance/models.py):
// backend/apps/attendance/tests_face_consent_version.py checks that, and pins a hash of each wording to its version.
import {
  FACE_CONSENT_NOTICE_EMPLOYEE, FACE_CONSENT_NOTICE_EMPLOYEE_V3, FACE_CONSENT_NOTICE_HR, FACE_CONSENT_NOTICE_HR_V3,
} from "./consentText";
import { isServerCropEnabled } from "./flowConfig";

export const CONSENT_VERSION_BASE = "v2";
export const CONSENT_VERSION_SERVER_CHECK = "v3";
/** The error code the registration endpoints answer with when the notice shown was older than the server requires. */
export const CONSENT_OUTDATED_CODE = "consent_notice_outdated";

export interface ConsentNotice {
  text: string;
  version: string;
}

export function employeeConsent(serverCrop: boolean = isServerCropEnabled()): ConsentNotice {
  return serverCrop
    ? { text: FACE_CONSENT_NOTICE_EMPLOYEE_V3, version: CONSENT_VERSION_SERVER_CHECK }
    : { text: FACE_CONSENT_NOTICE_EMPLOYEE, version: CONSENT_VERSION_BASE };
}

export function hrConsent(serverCrop: boolean = isServerCropEnabled()): ConsentNotice {
  return serverCrop
    ? { text: FACE_CONSENT_NOTICE_HR_V3, version: CONSENT_VERSION_SERVER_CHECK }
    : { text: FACE_CONSENT_NOTICE_HR, version: CONSENT_VERSION_BASE };
}

export function employeeConsentNotice(serverCrop: boolean = isServerCropEnabled()): string {
  return employeeConsent(serverCrop).text;
}

export function hrConsentNotice(serverCrop: boolean = isServerCropEnabled()): string {
  return hrConsent(serverCrop).text;
}

/** True when a failed registration request was refused because the notice shown is out of date (see above). */
export function isConsentOutdatedError(err: unknown): boolean {
  if (!err || typeof err !== "object" || !("response" in err)) return false;
  const response: unknown = err.response;
  if (!response || typeof response !== "object" || !("data" in response)) return false;
  const body: unknown = response.data;
  if (!body || typeof body !== "object" || !("data" in body)) return false;
  const data: unknown = body.data;
  return !!data && typeof data === "object" && "code" in data && data.code === CONSENT_OUTDATED_CODE;
}
