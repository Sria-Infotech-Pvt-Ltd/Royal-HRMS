// Switches and numbers for "face capture works at any normal distance" (TEAM_CONTEXT plan Phase 1, Dec 2026).
//
// Every switch is set in the app (Settings -> Attendance Rules -> Face ID upgrades; lib/faceApi/runtimeSwitches.ts) and
// is OFF until an admin turns it on, so an installation that never touches them behaves exactly as before. A build-time
// variable, when set, overrides the app ("1" = on, anything else = off; runtimeSwitchStore.resolveSwitch):
//   NEXT_PUBLIC_FACE_HD_CAMERA=1  ask for a 1280x720 camera (falls back to 640x480, then to the plain request)
//   NEXT_PUBLIC_FACE_ROI_DETECT=1 find the face on the reduced frame, then re-detect it on a full-resolution crop
//   NEXT_PUBLIC_FACE_PIXEL_GATE=1 "too far" = too few pixels between the eyes, instead of a share of the frame width
//   NEXT_PUBLIC_FACE_AUTO_ZOOM=1  the preview zooms in on the face so it fills the dotted oval at any distance
// None of them touches who the face belongs to: the server's match limit, rejection band, liveness, anti-replay and
// lockout are unchanged. Functions (not constants): the in-app values arrive after the page has loaded (the capture
// waits for them before opening the camera), and tests can flip them. Next still inlines the literal references.
import type { CapturePurpose } from "./telemetry";
import { resolveSwitch } from "@/lib/runtimeSwitchStore";
import { faceSwitchStore } from "./runtimeSwitches";

export function isHdCameraEnabled(
  raw: string | undefined = process.env.NEXT_PUBLIC_FACE_HD_CAMERA, runtime: boolean = faceSwitchStore.get().hdCamera,
): boolean {
  return resolveSwitch(raw, runtime);
}

export function isRoiDetectEnabled(
  raw: string | undefined = process.env.NEXT_PUBLIC_FACE_ROI_DETECT, runtime: boolean = faceSwitchStore.get().roiDetect,
): boolean {
  return resolveSwitch(raw, runtime);
}

export function isPixelGateEnabled(
  raw: string | undefined = process.env.NEXT_PUBLIC_FACE_PIXEL_GATE, runtime: boolean = faceSwitchStore.get().pixelGate,
): boolean {
  return resolveSwitch(raw, runtime);
}

export function isAutoZoomEnabled(
  raw: string | undefined = process.env.NEXT_PUBLIC_FACE_AUTO_ZOOM, runtime: boolean = faceSwitchStore.get().autoZoom,
): boolean {
  return resolveSwitch(raw, runtime);
}

/**
 * Minimum distance between the eye centres, in the pixels the recognition network actually reads. Starting values,
 * not standards - face_clockin_report's "Distance" lines show the real spread before anyone changes them.
 *   registration: 50 px ~ what today's "face at least 20% of a 640 px frame" rule already demands (a stored reference
 *                 must stay the cleanest possible picture), adjustable 44-64.
 *   punch:        40 px by default, adjustable 32-50 - a punch is compared with the employee's own references.
 * Out-of-range or non-numeric values fall back to the default.
 */
export const REGISTER_MIN_IED = { fallback: 50, min: 44, max: 64 } as const;
export const PUNCH_MIN_IED = { fallback: 40, min: 32, max: 50 } as const;

function clampedFloor(raw: string | undefined, bounds: { fallback: number; min: number; max: number }): number {
  const value = Number.parseFloat(raw ?? "");
  if (!Number.isFinite(value) || value < bounds.min || value > bounds.max) return bounds.fallback;
  return value;
}

export function minInterEyePixels(
  purpose: CapturePurpose,
  punchRaw: string | undefined = process.env.NEXT_PUBLIC_FACE_PUNCH_MIN_IED,
  registerRaw: string | undefined = process.env.NEXT_PUBLIC_FACE_REGISTER_MIN_IED,
): number {
  return purpose === "register" ? clampedFloor(registerRaw, REGISTER_MIN_IED) : clampedFloor(punchRaw, PUNCH_MIN_IED);
}

/** The switch states, recorded with every capture session so the report can compare sessions with and without them. */
export function distanceSwitches(): Record<string, boolean> {
  return {
    hd_camera: isHdCameraEnabled(),
    roi_detect: isRoiDetectEnabled(),
    pixel_gate: isPixelGateEnabled(),
    auto_zoom: isAutoZoomEnabled(),
  };
}
