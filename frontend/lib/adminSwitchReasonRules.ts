// Which in-app switch changes lower a protection and so need a written reason (user decision, Dec 2026: the reason is
// kept in the audit log). Mirrors the backend rules - the server refuses such a change without a reason (400 "Please
// give a reason for turning this check off."), so these only let the screen ask before sending:
//   Face ID switches (apps/attendance/services_face_switches.lowers_protection): any switch on -> off, or the server
//   face check moved to a weaker mode (enforce -> record/off, record -> off).
//   Voice assistant switches (apps/voice_commands/assistant_switches.SAFEGUARD_FIELDS): none - turning one off removes a
//   feature and weakens no check, so a reason is optional there and never asked for.
import { API } from "@/lib/api/endpoints";

export const SWITCH_REASON_MAX_LENGTH = 500;

/** True when saving `changes` over `saved` lowers a protection. Typed on plain objects so one hook serves every screen. */
export type LowersProtection = (saved: object, changes: object) => boolean;

const FACE_BROWSER_FIELDS = ["hd_camera", "roi_detect", "pixel_gate", "auto_zoom"] as const;
const SERVER_CHECK_STRENGTH: Readonly<Record<string, number>> = { off: 0, record: 1, enforce: 2 };

function fieldOf(values: object, key: string): unknown {
  return Object.prototype.hasOwnProperty.call(values, key) ? Reflect.get(values, key) : undefined;
}

function serverCheckStrength(mode: unknown): number {
  return typeof mode === "string" ? (SERVER_CHECK_STRENGTH[mode.trim().toLowerCase()] ?? 0) : 0;
}

export function faceSwitchesLowerProtection(saved: object, changes: object): boolean {
  if (FACE_BROWSER_FIELDS.some(field => fieldOf(saved, field) === true && fieldOf(changes, field) === false)) return true;
  const next = fieldOf(changes, "server_check");
  return next !== undefined && serverCheckStrength(next) < serverCheckStrength(fieldOf(saved, "server_check"));
}

export function voiceSwitchesLowerProtection(): boolean {
  return false;
}

const RULES_BY_URL: Readonly<Record<string, LowersProtection>> = {
  [API.attendance.faceCaptureSwitchesAdmin]: faceSwitchesLowerProtection,
  [API.voice.switchesAdmin]: voiceSwitchesLowerProtection,
};

/** The rule for an admin switch screen's URL; an unknown screen never asks for a reason. */
export function lowersProtectionRuleFor(url: string): LowersProtection {
  return RULES_BY_URL[url] ?? (() => false);
}
