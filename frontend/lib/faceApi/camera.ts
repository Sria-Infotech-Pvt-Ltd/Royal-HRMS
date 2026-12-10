// Opening the front camera for a face capture, and the detector input size for the live preview. Kept out of
// useFaceLivenessCapture so the decisions are testable without a browser.
import { pickBoostControl, type BoostCaps, type BoostControl, type RangeCaps } from "./cameraBoost";

/** 640x480 @ 30 fps: the 4:3 frame most webcams already default to (so the face-size ratio the quality gate checks is
 *  unchanged), but it stops phones and high-resolution webcams handing back 1080p frames they cannot process quickly. */
export const PREFERRED_VIDEO: MediaTrackConstraints = {
  facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30 },
};
const PLAIN_VIDEO: MediaTrackConstraints = { facingMode: "user" };
/** NEXT_PUBLIC_FACE_HD_CAMERA (plan Phase 1B): 1280x720 gives twice the pixels on a face at the same distance, so a
 *  face can be roughly twice as far away. Capture frames are still reduced to CAPTURE_MAX_FRAME_WIDTH for the first
 *  detection pass; the full resolution is used by the region-of-interest crop (roiCrop.ts). */
export const HD_VIDEO: MediaTrackConstraints = {
  facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 },
};

/** Live-preview detector input: 224 normally; 160 (cheaper) without WebGL or when detection runs below LOW_FPS. */
export const DETECTOR_INPUT = 224;
export const FAST_DETECTOR_INPUT = 160;
export const LOW_FPS_THRESHOLD = 8;

export interface CameraBoostState {
  track: MediaStreamTrack;
  control: BoostControl;
  range: RangeCaps;
  original: number;
  value: number;
  lastAt: number;
}

/**
 * Asks for the front camera. With the capture flow V2 on, the preferred 640x480@30 request is tried first (preceded by
 * 1280x720 when `hd` is on) and a camera that refuses a request (OverconstrainedError) falls back to the next one and
 * finally to the plain request; any other error (permission denied, camera busy) is thrown unchanged so the caller can
 * tell them apart. HD is only ever asked for with V2 on - the V2-off path stays exactly the original.
 */
export async function openFaceCamera(mediaDevices: MediaDevices, flowV2: boolean, hd = false): Promise<MediaStream> {
  if (!flowV2) return mediaDevices.getUserMedia({ video: PLAIN_VIDEO });
  const requests = hd ? [HD_VIDEO, PREFERRED_VIDEO] : [PREFERRED_VIDEO];
  for (const video of requests) {
    try {
      return await mediaDevices.getUserMedia({ video });
    } catch (err: unknown) {
      // Only an error type check - nothing is asserted about the error's shape beyond an optional name.
      if ((err as { name?: string } | null)?.name !== "OverconstrainedError") throw err;
    }
  }
  return mediaDevices.getUserMedia({ video: PLAIN_VIDEO });
}

/**
 * Best effort: continuous auto-exposure where the camera offers it, and which brightness control (if any) the
 * dim-room boost may nudge (see cameraBoost.ts). Null when the camera exposes neither; never throws.
 */
export async function prepareCameraBoost(stream: MediaStream): Promise<CameraBoostState | null> {
  try {
    const track = stream.getVideoTracks()[0];
    // getCapabilities' DOM type does not list exposureMode / exposureCompensation / brightness yet; read them loosely.
    const caps = track?.getCapabilities?.() as (BoostCaps & { exposureMode?: string[] }) | undefined;
    if (track && caps?.exposureMode?.includes("continuous")) {
      // Same reason: exposureMode is not in the DOM constraint type.
      await track.applyConstraints({ advanced: [{ exposureMode: "continuous" } as unknown as MediaTrackConstraintSet] });
    }
    const picked = pickBoostControl(caps);
    if (!track || !picked) return null;
    // getSettings likewise omits these numeric controls from its DOM type.
    const settings = track.getSettings?.() as unknown as Record<string, number | undefined> | undefined;
    const current = settings?.[picked.control];
    const original = typeof current === "number"
      ? current
      : picked.control === "exposureCompensation" ? 0 : (picked.range.min + picked.range.max) / 2;
    return { track, control: picked.control, range: picked.range, original, value: original, lastAt: 0 };
  } catch {
    return null; // unsupported - harmless
  }
}

/**
 * Detector input size for the LIVE PREVIEW loop only (framing hints + liveness). Capture-time detection - the frames
 * that become the descriptor - always uses DETECTOR_INPUT, so descriptors stay comparable with existing registrations.
 * Drops to the cheaper size when the tf backend is not WebGL (every detection runs on the CPU) or the measured
 * detection rate is too low; never goes back up within one camera session (no flip-flopping).
 */
export function liveDetectorInput(current: number, backend: string, fps: number | null): number {
  if (current === FAST_DETECTOR_INPUT) return current;
  if (backend && backend !== "webgl") return FAST_DETECTOR_INPUT;
  if (fps !== null && Number.isFinite(fps) && fps > 0 && fps < LOW_FPS_THRESHOLD) return FAST_DETECTOR_INPUT;
  return current;
}
