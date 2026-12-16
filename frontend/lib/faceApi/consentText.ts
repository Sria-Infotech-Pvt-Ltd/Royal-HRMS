// Biometric consent notice shown before any face capture begins (both the
// self-service flow in FaceRegistrationModal and the HR-witnessed flow in
// HRFaceCaptureModal) — never after capture, so consent is obtained before
// data collection starts, not just before submission.
//
// This file holds the WORDING only. The version that goes with each wording lives next to the choice of wording, in
// consentNotice.ts: the browser sends the version of the notice it actually displayed, and the server stores it
// (after checking it is a known one). Existing registrations keep the version they were stamped with (v1 rows stay v1).
//
// If you change the wording below you MUST add a new version: backend/apps/attendance/tests_face_consent_version.py
// pins a hash of each wording to its version and fails until the version is bumped and the new hash recorded.
// v2 (2026-11-03): wording changed from "clock-in / clock-out" to "Punch In / Punch Out" to match the button labels.

export const FACE_CONSENT_NOTICE_EMPLOYEE =
  "I understand my facial data will be captured and converted into a numeric " +
  "face signature (not a photo or video) to verify my identity for Punch In " +
  "and Punch Out. This signature is stored securely, used only for attendance " +
  "verification, and is never shared outside this purpose. I can ask HR to " +
  "update it at any time, and it will be deleted when my employment ends.";

export const FACE_CONSENT_NOTICE_HR =
  "I confirm the employee has been informed that their facial data will be " +
  "captured and converted into a numeric face signature (not a photo or " +
  "video) to verify their identity for Punch In and Punch Out, that it is " +
  "stored securely and used only for that purpose, and that they have " +
  "verbally consented to this capture before I proceed.";

// v3 (PREPARED 2026-12-04, plan Phase 3 - needs legal review before use): the v2 notice plus the server-side face check.
// Shown while the server face check is on (lib/faceApi/consentNotice.ts). Wording fixed 2026-12-09 (before release):
// the picture is held encrypted for up to 3 minutes for the check (services_face_signals.SIGNALS_TTL_SECONDS), so it
// must not say "never stored".
export const FACE_CONSENT_NOTICE_EMPLOYEE_V3 =
  "I understand my facial data will be captured and converted into a numeric " +
  "face signature (not a photo or video) to verify my identity for Punch In " +
  "and Punch Out. When I punch, one small picture of my face is also checked " +
  "on the company's server to confirm the check is genuine. That picture is " +
  "kept encrypted for at most 3 minutes for the check, then deleted. It is " +
  "never saved to the database or to logs. The signature is " +
  "stored securely, used only for attendance verification, and is never shared " +
  "outside this purpose. I can ask HR to update it at any time, and it will be " +
  "deleted when my employment ends.";

export const FACE_CONSENT_NOTICE_HR_V3 =
  "I confirm the employee has been informed that their facial data will be " +
  "captured and converted into a numeric face signature (not a photo or " +
  "video) to verify their identity for Punch In and Punch Out, that one small " +
  "picture of their face is checked on the company's server at each punch, kept " +
  "encrypted for at most 3 minutes for the check, then deleted, and never saved " +
  "to the database or to logs, that the signature is stored securely and " +
  "used only for that purpose, and that they have verbally consented to this " +
  "capture before I proceed.";
