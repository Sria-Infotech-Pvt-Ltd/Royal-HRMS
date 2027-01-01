// Types, tuning numbers and the shared state bundle of the face capture engine (hooks/useFaceLivenessCapture.ts and
// the hooks it is built from: useFaceCamera, useLivenessPreview, useBestFrameCapture). Kept in one place so every
// part reads the same numbers.
import type { RefObject } from "react";
import { faceapi } from "@/lib/faceApi/loadModels";
import { DETECTOR_INPUT, FAST_DETECTOR_INPUT } from "@/lib/faceApi/camera";
import { FACE_FLOW_V2 } from "@/lib/faceApi/flowConfig";
import { FAR_DETECTOR_INPUT } from "@/lib/faceApi/farMode";
import { flowParams } from "@/lib/faceApi/flowParams";
import type { LivenessMode, LivenessTracker, TurnDirection } from "@/lib/faceApi/liveness";
import type { CapturePurpose, CaptureTelemetry } from "@/lib/faceApi/telemetry";
import type { CaptureExtras } from "@/lib/faceApi/onnx/captureExtras";

export type LivenessCapturePhase =
  | "idle"
  | "loading_models"
  | "requesting_camera"
  | "camera_denied"
  | "detecting"
  | "liveness_checking"
  | "liveness_failed"
  // Post-liveness quality-gated capture - every caller goes through this,
  // averaging framesToCapture quality-gated frames (registration and
  // punch-time verification both use framesToCapture > 1, just different
  // counts - see each caller for its own value).
  | "capturing_multi"
  // The liveness-passed frame(s) didn't clear the per-frame quality gate
  // (lighting/angle/distance/detector confidence), or - in multi-frame mode -
  // didn't agree with each other closely enough to trust an average of them.
  // Distinct from "liveness_failed": liveness itself passed here, it's the
  // CAPTURE quality that didn't.
  | "quality_failed"
  | "captured"
  | "error";

export const FLOW = flowParams(FACE_FLOW_V2);
// ~0.3-0.5s of a consistently detected face before the liveness challenge starts - avoids kicking it off on a single
// lucky frame while the user is still settling in. 5 (not 10) with the framing gate on: the readiness check already
// insists the face is well framed, so half as many steady frames is enough to rule out a lucky single detection.
export const STABLE_FRAMES_TO_START_LIVENESS = FLOW.stableFramesToStartLiveness;
// One liveness window. With V2's on-screen prompts ("now blink" / "now turn") telling the person exactly what is
// still missing, 9s is enough; the original flow keeps its longer window. It stretches once when the face stayed in
// view but no turn registered (livenessWindow.ts).
export const LIVENESS_TIMEOUT_MS = FLOW.livenessTimeoutMs;
export const LIVENESS_EXTENDED_TIMEOUT_MS = FLOW.livenessExtendedTimeoutMs;
// Capture-time detection (the frames that become the descriptor) always uses DETECTOR_OPTIONS. Only the live preview
// loop may use FAST_DETECTOR_OPTIONS, on a device without WebGL (see camera.ts).
export const DETECTOR_OPTIONS = new faceapi.TinyFaceDetectorOptions({ inputSize: DETECTOR_INPUT, scoreThreshold: 0.5 });
export const FAST_DETECTOR_OPTIONS = new faceapi.TinyFaceDetectorOptions({ inputSize: FAST_DETECTOR_INPUT, scoreThreshold: 0.5 });
// Preview-only "far mode" (Full-detail switch): a bigger input that still finds a small, distant face (farMode.ts).
export const FAR_DETECTOR_OPTIONS = new faceapi.TinyFaceDetectorOptions({ inputSize: FAR_DETECTOR_INPUT, scoreThreshold: 0.5 });
// Captured frames wider than this are downscaled before CLAHE + detection (a 640x480 camera is never touched).
export const CAPTURE_MAX_FRAME_WIDTH = 800;
// Detections per second are sampled over this many frames - for telemetry only (no behaviour changes).
export const FPS_WINDOW_FRAMES = 20;
// Consecutive dim preview frames before the screen fill light turns on (latched for the rest of the camera session so
// it cannot flicker as the light it adds lifts the reading back above the threshold).
export const LOW_LIGHT_FRAMES_TO_LATCH = 12;
// Luminance sampling of the preview is a hint source only - every Nth frame is plenty.
export const LUMINANCE_SAMPLE_EVERY_N_FRAMES = 4;
// Spacing between captured frames - long enough that consecutive frames aren't near-duplicates, short enough that the
// whole capture still feels instant to the person holding a pose.
export const MULTI_FRAME_INTERVAL_MS = FLOW.multiFrameIntervalMs;
// Camera brightness (cameraBoost.ts) is nudged at most this often so the image brightens smoothly.
export const CAMERA_BOOST_INTERVAL_MS = 400;
// Frames can fail the quality gate (blink, micro-movement, momentary shadow) without the whole capture failing - this
// bounds how many EXTRA attempts are allowed before giving up and asking for a full retry.
export const MULTI_FRAME_ATTEMPTS_PER_TARGET_FRAME = 4;
// How far apart (Euclidean distance, same units as FACE_MATCH_MAX_DISTANCE on the backend) this capture's own frames
// may be before they're treated as an inconsistent session rather than averaged - see qualityGate.ts's
// assessCaptureConsistency. Tighter than FACE_MATCH_MAX_DISTANCE (0.6) on purpose.
export const MAX_INTRA_CAPTURE_DISTANCE = 0.35;
// Passing frames collected beyond framesToCapture: the weakest is dropped before descriptors are computed, and the
// spare covers a frame whose descriptor step finds no single face (see bestFrames.ts).
export const BEST_FRAME_SPARE = 1;
// Punch in/out only (2026-12-30): speed matters there, and the stored reference it is compared with stays the careful one.
// No spare, and pictures are taken while the person is still turning back (the gate skips the frames that are not
// frontal), so more scans are allowed; after the time limit two good pictures are enough.
// Steady, well-framed frames before the head turn is asked for; they are also its whole "looking straight" baseline.
export const VERIFY_STABLE_FRAMES = 3;
export const VERIFY_FRAME_SPARE = 0;
export const VERIFY_MAX_SCANS = 20;
export const VERIFY_TIME_LIMIT_MS = 3000;
export const VERIFY_MIN_FRAMES = 2;

export type DetectionWithLandmarks = faceapi.WithFaceLandmarks<faceapi.WithFaceDetection<object>>;

/** Present only when framesToCapture > 1 and the composite descriptor is an
 *  average of multiple quality-gated frames - see FaceRegistrationRequest's
 *  capture_frame_count/capture_variance fields, which this maps directly onto. */
export interface CaptureQualityMeta {
  frameCount: number;
  variance: number;
  /** 0-1 quality of the frames the descriptor was built from (lib/faceApi/captureQuality.ts); null if unknown. */
  qualityScore: number | null;
}

export type CapturedCallback = (
  descriptor: number[], livenessScore: number, captureSessionId: string, captureQuality?: CaptureQualityMeta,
  extras?: CaptureExtras,
) => void;

export interface UseFaceLivenessCaptureOptions {
  /** Fired once with a live, liveness-passed face descriptor. The camera stays
   *  open afterwards (phase moves to "captured") - call stop() once you're
   *  done with the descriptor (e.g. after submitting/verifying it).
   *  captureSessionId is a fresh crypto.randomUUID() minted once per start()
   *  call (one per camera session) - the backend's anti-replay check
   *  (services_face_antispoofing.py) uses it to tell a genuinely fresh
   *  capture apart from a resubmitted one; multiple retries within the SAME
   *  open camera (retry()) reuse it since it's the same session.
   *  captureQuality is set only in multi-frame mode - see CaptureQualityMeta. */
  onCaptured: CapturedCallback;
  /** How many quality-gated frames to average into the final descriptor. Defaults to 1. Registration passes 4 (a
   *  registered face is a long-lived reference); punch in/out passes 3. */
  framesToCapture?: number;
  /** Apply CLAHE lighting normalization (lib/faceApi/clahe.ts) to the frame before detection. Registration and
   *  punch-time verification both pass true, so a live capture is extracted the same way as the reference. */
  normalizeLighting?: boolean;
  /** "turn_only" lets a head turn alone pass the liveness step (Punch In / Punch Out);
   *  the default, "blink_and_turn", needs BOTH (registration). */
  livenessMode?: LivenessMode;
  /** Diagnostics label only ("verify" for punch-time, "register" for enrollment). */
  purpose?: CapturePurpose;
}

export interface UseFaceLivenessCapture {
  phase:        LivenessCapturePhase;
  errorMessage: string | null;
  /** Live framing/lighting guidance for the preview; null when there is nothing to say. */
  liveHint:     string | null;
  /** True once the preview has been consistently dim - callers show a white screen fill light. */
  lowLight:     boolean;
  /** Which liveness signals have been seen so far in the current challenge. */
  livenessProgress: { blink: boolean; turn: boolean };
  /** 0-1 download/parse progress of the face models; meaningful in "loading_models". */
  modelProgress: number;
  /** The head-turn direction this punch must show, when the directed-turn challenge is on; otherwise null. */
  turnDirection: TurnDirection | null;
  videoRef:     RefObject<HTMLVideoElement | null>;
  canvasRef:    RefObject<HTMLCanvasElement | null>;
  start:        () => void;
  retry:        () => void;
  stop:         () => void;
}

/** The refs and setters every part of the capture engine shares. Refs are stable for the hook's lifetime. */
export interface CaptureContext {
  videoRef: RefObject<HTMLVideoElement | null>;
  canvasRef: RefObject<HTMLCanvasElement | null>;
  rafRef: RefObject<number | null>;
  telemetryRef: RefObject<CaptureTelemetry>;
  /** Bumped by start()/stop(): a late camera/model/capture result for a closed session is discarded. */
  sessionRef: RefObject<number>;
  captureSessionIdRef: RefObject<string>;
  phaseRef: RefObject<LivenessCapturePhase>;
  livenessTrackerRef: RefObject<LivenessTracker>;
  onCapturedRef: RefObject<CapturedCallback>;
  setPhase: (phase: LivenessCapturePhase) => void;
  setErrorMessage: (message: string | null) => void;
}

export function sleep(ms: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, ms));
}

export function generateCaptureSessionId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  // Fallback for a non-secure-context browser where crypto.randomUUID isn't exposed - good enough for a client-side
  // dedup key, not for anything cryptographic.
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}
