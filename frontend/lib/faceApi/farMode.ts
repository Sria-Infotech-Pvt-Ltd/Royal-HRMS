// "Far mode" for the live preview (part of the Full-detail switch, roi_detect): the normal preview detector looks at a
// 224-pixel copy of the frame, where a face far from the camera is too small to be found at all - so the readiness
// hint, the auto-zoom and the full-resolution capture never get a chance. Far mode makes the PREVIEW look at a
// 416-pixel copy instead, only while it is needed:
//   - it starts only after the preview has found no face for FAR_MODE_AFTER_MS in the "detecting" step, so a person
//     at normal distance (found on the first frames) never pays for it;
//   - it ends as soon as the face is big enough for the normal detector (FAR_MODE_EXIT_WIDTH_RATIO), when the switch
//     is off, or when the preview leaves detecting / liveness.
// Capture-time detection (the frames that become the descriptor) is not touched. Pure, so it is unit tested.
export const FAR_DETECTOR_INPUT = 416;
/** No face for this long in the detecting step before the preview switches to the bigger detector input. */
export const FAR_MODE_AFTER_MS = 1_000;
/** Face width / frame width at which the normal input finds the face again - the same bar as "not too far". */
export const FAR_MODE_EXIT_WIDTH_RATIO = 0.2;
/** A state older than this belongs to an earlier camera session and is started afresh. */
const STALE_AFTER_MS = 2_000;

export interface FarModeState {
  isOn: boolean;
  noFaceSince: number | null;
  updatedAt: number;
}

export const FAR_MODE_OFF: FarModeState = { isOn: false, noFaceSince: null, updatedAt: 0 };

export interface FarModeInput {
  isEnabled: boolean;
  phase: string;
  /** Face width / frame width of the face found on this frame, or null when none was found. */
  faceWidthRatio: number | null;
  now: number;
}

export function nextFarMode(state: FarModeState, input: FarModeInput): FarModeState {
  const { isEnabled, phase, faceWidthRatio, now } = input;
  const isPreviewPhase = phase === "detecting" || phase === "liveness_checking";
  if (!isEnabled || !isPreviewPhase) return FAR_MODE_OFF;
  const previous = state.updatedAt && now - state.updatedAt > STALE_AFTER_MS ? FAR_MODE_OFF : state;
  if (faceWidthRatio !== null) {
    // Stay in far mode while the face is still small: going back to the normal input would lose it again.
    return { isOn: previous.isOn && faceWidthRatio < FAR_MODE_EXIT_WIDTH_RATIO, noFaceSince: null, updatedAt: now };
  }
  const noFaceSince = previous.noFaceSince ?? now;
  // Only the detecting step may START far mode; liveness keeps it if it was already on (the face must not be lost).
  const shouldStart = phase === "detecting" && now - noFaceSince >= FAR_MODE_AFTER_MS;
  return { isOn: previous.isOn || shouldStart, noFaceSince, updatedAt: now };
}
