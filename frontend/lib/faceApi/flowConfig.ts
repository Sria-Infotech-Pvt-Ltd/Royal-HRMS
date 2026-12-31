// Kill switch for the face-flow reliability changes: the dotted-guide framing
// hints, the readiness gate before liveness, the white screen fill light, the
// camera brightness boost and the faster frame spacing.
//
// Defaults to ON. Set NEXT_PUBLIC_FACE_FLOW_V2=0 at build time to fall back to
// the previous behaviour without a code change. Deliberately does NOT cover
// anything security-relevant: the liveness requirement (a head turn at
// registration and at punch), the per-frame quality gate, the
// multi-frame consistency check and the backend match threshold behave
// identically with the switch on or off. Model loading, the wake lock and
// telemetry are performance/diagnostic plumbing and are not switched either.
import { resolveSwitch } from "@/lib/runtimeSwitchStore";
import { faceSwitchStore } from "./runtimeSwitches";

export const FACE_FLOW_V2: boolean = process.env.NEXT_PUBLIC_FACE_FLOW_V2 !== "0";

// Model-loading reliability layer (lib/faceApi/loadModels.ts): observable load state, recognition download
// overlapping the detector warm-up, a 30 s no-progress timeout with one automatic retry per file, a recognition
// self-test, and loading text that says "Downloading" only while bytes are really moving.
//
// Defaults to ON in Aira (Royal shipped it OFF). Set NEXT_PUBLIC_FACE_LOADER_V2=0 at build time to fall back to the
// previous loader without a code change. It never touches thresholds, liveness, the quality gate or anything the
// backend matches on. The final 128-value descriptor check is NOT behind this switch: it can only stop a malformed
// vector, never a valid one.
//
// A function (not a module constant) so tests can flip it at runtime; Next still inlines the literal
// `process.env.NEXT_PUBLIC_...` reference at build time.
export function isFaceLoaderV2(): boolean {
  return process.env.NEXT_PUBLIC_FACE_LOADER_V2 !== "0";
}

// Per-frame detector-confidence bar for PUNCH-TIME capture only (registration always keeps 0.8: a stored reference
// must be the cleanest possible picture). Production data (face_clockin_report, Dec 2026) showed `detection_low` as
// 62% of rejected punch frames while the server still matched 96.8% of the faces it received - the bar was stricter
// than identity needs. It only asks "is this clearly a face"; who the face belongs to is still decided on the server
// (0.60 limit, 0.55-0.60 rejection band, liveness, anti-replay, lockout - none of which this touches).
//
// 0.7 since 2026-12-30: real webcams often score 0.70-0.80, so at 0.8 more than half of the pictures were thrown away
// (up to 16 s to collect them). NEXT_PUBLIC_FACE_VERIFY_MIN_DETECTION overrides it at build time, within [0.6, 0.8].
export const VERIFY_MIN_DETECTION_FLOOR = 0.6;
export const VERIFY_MIN_DETECTION_CEILING = 0.8;
export const VERIFY_MIN_DETECTION_DEFAULT = 0.7;

export function verifyMinDetectionScore(raw: string | undefined = process.env.NEXT_PUBLIC_FACE_VERIFY_MIN_DETECTION): number {
  const value = Number.parseFloat(raw ?? "");
  if (!Number.isFinite(value)) return VERIFY_MIN_DETECTION_DEFAULT;
  if (value < VERIFY_MIN_DETECTION_FLOOR || value > VERIFY_MIN_DETECTION_CEILING) return VERIFY_MIN_DETECTION_DEFAULT;
  return value;
}

// Directed head turn for Punch In / Punch Out (plan Phase 2): the server names "left" or "right" per capture session
// and only a turn that way passes (lib/faceApi/turnChallenge.ts, liveness.ts). OFF unless NEXT_PUBLIC_FACE_DIRECTED_TURN
// is exactly "1". Switch this on first, then the server's FACE_DIRECTED_TURN_CHALLENGE (which refuses punches without).
// Server-side face check (plan Phase 3): a punch capture also sends one small face picture with its capture signals.
// Follows the ONE in-app "Server face check" control (the server answers `server_crop` = record or enforce), so the
// picture, the server's check and the consent wording always switch together. A NEXT_PUBLIC_FACE_SERVER_CROP value baked
// into the build still overrides it ("1" = on).
export function isServerCropEnabled(
  raw: string | undefined = process.env.NEXT_PUBLIC_FACE_SERVER_CROP, runtime: boolean = faceSwitchStore.get().serverCrop,
): boolean {
  return resolveSwitch(raw, runtime);
}

export function isDirectedTurnEnabled(raw: string | undefined = process.env.NEXT_PUBLIC_FACE_DIRECTED_TURN): boolean {
  return raw === "1";
}
