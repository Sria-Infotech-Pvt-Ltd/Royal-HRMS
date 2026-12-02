"use client";

// The shared camera + face-detection + liveness engine behind every face
// capture flow in the app: loads models -> gets the camera -> frames the face ->
// runs the liveness challenge -> extracts the descriptor, then hands it to the
// caller via onCaptured. What happens with that descriptor (submit it for
// registration approval, or verify it against an approved one at punch time) is
// entirely up to the caller - this hook knows nothing about either.
//
// Flow V2 (NEXT_PUBLIC_FACE_FLOW_V2, default on - see lib/faceApi/flowConfig.ts)
// adds, on top of the original flow: live framing hints against the dotted guide
// oval, a readiness gate before liveness, a screen "fill light" signal for dim
// rooms, a gradual camera-brightness boost, faster frame spacing, and per-session
// diagnostics. With the switch off none of those run; liveness requirements,
// the quality gate and the consistency check are identical either way.
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import {
  faceapi, loadDetectionModels, loadRecognitionModel, isDetectionReady, isRecognitionReady,
  getModelLoadProgress, subscribeModelLoadProgress, getModelLoadInfo, describeModelLoadFailure,
} from "@/lib/faceApi/loadModels";
import { isValidDescriptor } from "@/lib/faceApi/descriptor";
import {
  DETECTOR_INPUT, FAST_DETECTOR_INPUT, liveDetectorInput, openFaceCamera, prepareCameraBoost, type CameraBoostState,
} from "@/lib/faceApi/camera";
import { faceInsideGuide } from "@/lib/faceApi/guide";
import { LivenessTracker, type LivenessMode } from "@/lib/faceApi/liveness";
import { syncCanvasSize, drawDetectionBox, clearOverlay, OVERLAY_COLOR } from "@/lib/faceApi/overlay";
import { sampleFaceAndFrameLuminance } from "@/lib/faceApi/frameCapture";
import { assessLiveReadiness } from "@/lib/faceApi/readiness";
import { CaptureTelemetry, type CapturePurpose } from "@/lib/faceApi/telemetry";
import { FACE_FLOW_V2, isDirectedTurnEnabled, isFaceLoaderV2, verifyMinDetectionScore } from "@/lib/faceApi/flowConfig";
import { flowParams } from "@/lib/faceApi/flowParams";
import { nextBoostValue } from "@/lib/faceApi/cameraBoost";
import {
  computeFrontality, assessCaptureConsistency, averageDescriptors, selectFailureMessage, QUALITY_THRESHOLDS,
} from "@/lib/faceApi/qualityGate";
import { captureBestDescriptors, type ScannedFrame } from "@/lib/faceApi/bestFrames";
import { scanQualityGatedFrame, describeFrame, type FrameScanResult } from "@/lib/faceApi/frameScan";
import { captureQualityScore } from "@/lib/faceApi/captureQuality";
import { PoseSettleTracker, LOOK_STRAIGHT_HINT, type PoseSettleStatus } from "@/lib/faceApi/poseSettle";
import { isLivenessWindowOver } from "@/lib/faceApi/livenessWindow";
import { wrongWayHint } from "@/lib/faceApi/turnChallenge";
import { useTurnChallenge } from "@/hooks/useTurnChallenge";
import { computeCaptureExtras, hasExtraModels, type BestFrameFace, type CaptureExtras } from "@/lib/faceApi/onnx/captureExtras";
import { hasSignals, sendCaptureSignals } from "@/lib/faceApi/onnx/sendSignals";
import type { TurnDirection } from "@/lib/faceApi/liveness";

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

// ~0.3-0.5s of a consistently detected face before the liveness challenge starts -
// avoids kicking it off on a single lucky frame while the user is still settling in.
// 5 (not 10) with the framing gate on: the readiness check below already insists the face is
// well framed, so half as many steady frames is enough to rule out a lucky single detection.
const FLOW = flowParams(FACE_FLOW_V2);
const STABLE_FRAMES_TO_START_LIVENESS = FLOW.stableFramesToStartLiveness;
// One liveness window. With V2's on-screen prompts ("now blink" / "now turn") telling the
// person exactly what is still missing, 9s is enough; the original flow keeps its longer window.
const LIVENESS_TIMEOUT_MS = FLOW.livenessTimeoutMs;
const LIVENESS_EXTENDED_TIMEOUT_MS = FLOW.livenessExtendedTimeoutMs;
// Capture-time detection (the frames that become the descriptor) always uses DETECTOR_OPTIONS. Only the live preview
// loop may drop to FAST_DETECTOR_OPTIONS on a device without WebGL or with a low detection rate (see camera.ts).
const DETECTOR_OPTIONS = new faceapi.TinyFaceDetectorOptions({ inputSize: DETECTOR_INPUT, scoreThreshold: 0.5 });
const FAST_DETECTOR_OPTIONS = new faceapi.TinyFaceDetectorOptions({ inputSize: FAST_DETECTOR_INPUT, scoreThreshold: 0.5 });
// Captured frames wider than this are downscaled before CLAHE + detection (a 640x480 camera is never touched).
const CAPTURE_MAX_FRAME_WIDTH = 800;
// Detections per second are sampled over this many frames - for telemetry only (no behaviour changes).
const FPS_WINDOW_FRAMES = 20;
// Consecutive dim preview frames before the screen fill light turns on (latched
// for the rest of the camera session so it cannot flicker as the light it adds
// lifts the reading back above the threshold).
const LOW_LIGHT_FRAMES_TO_LATCH = 12;
// Luminance sampling of the preview is a hint source only - every Nth frame is plenty.
const LUMINANCE_SAMPLE_EVERY_N_FRAMES = 4;

// --- Quality-gated capture (used by every caller, framesToCapture >= 1) ----
// Spacing between captured frames - long enough that consecutive frames
// aren't near-duplicates of each other (defeating the point of sampling
// multiple moments), short enough that the whole capture still feels
// instant to the person holding a pose. Irrelevant when framesToCapture is 1
// (no sleep happens before the first, only, attempt).
const MULTI_FRAME_INTERVAL_MS = FLOW.multiFrameIntervalMs;
// Camera brightness (cameraBoost.ts) is nudged at most this often so the image brightens smoothly.
const CAMERA_BOOST_INTERVAL_MS = 400;
// Frames can fail the quality gate (blink, micro-movement, momentary
// shadow) without the whole capture failing - this bounds how many EXTRA
// attempts are allowed before giving up and asking for a full retry, rather
// than looping forever against consistently bad conditions.
const MULTI_FRAME_ATTEMPTS_PER_TARGET_FRAME = 4;
// How far apart (Euclidean distance, same units as FACE_MATCH_MAX_DISTANCE
// on the backend) this capture's own frames are allowed to be from each
// other before they're treated as an inconsistent session rather than
// averaged - see qualityGate.ts's assessCaptureConsistency. Tighter than
// FACE_MATCH_MAX_DISTANCE (0.6) on purpose.
const MAX_INTRA_CAPTURE_DISTANCE = 0.35;
// Passing frames collected beyond framesToCapture: the weakest is dropped before descriptors are computed, and the
// spare covers a frame whose descriptor step finds no single face (see bestFrames.ts).
const BEST_FRAME_SPARE = 1;

type DetectionWithLandmarks = faceapi.WithFaceLandmarks<faceapi.WithFaceDetection<object>>;

/** Present only when framesToCapture > 1 and the composite descriptor is an
 *  average of multiple quality-gated frames - see FaceRegistrationRequest's
 *  capture_frame_count/capture_variance fields, which this maps directly onto. */
export interface CaptureQualityMeta {
  frameCount: number;
  variance: number;
  /** 0-1 quality of the frames the descriptor was built from (lib/faceApi/captureQuality.ts); null if unknown. */
  qualityScore: number | null;
}

interface WakeLockSentinelLike { release: () => Promise<void> }

interface UseFaceLivenessCaptureOptions {
  /** Fired once with a live, liveness-passed face descriptor. The camera stays
   *  open afterwards (phase moves to "captured") - call stop() once you're
   *  done with the descriptor (e.g. after submitting/verifying it).
   *  captureSessionId is a fresh crypto.randomUUID() minted once per start()
   *  call (one per camera session) - the backend's anti-replay check
   *  (services_face_antispoofing.py) uses it to tell a genuinely fresh
   *  capture apart from a resubmitted one; multiple retries within the SAME
   *  open camera (retry() below) reuse it since it's the same session.
   *  captureQuality is set only in multi-frame mode - see CaptureQualityMeta. */
  onCaptured: (
    descriptor: number[], livenessScore: number, captureSessionId: string, captureQuality?: CaptureQualityMeta,
    extras?: CaptureExtras,
  ) => void;
  /** How many quality-gated frames to average into the final descriptor.
   *  Defaults to 1. Registration passes 4 (a registered face is a long-lived
   *  reference); punch in/out passes 3 (quick, but no longer a single
   *  unaveraged frame - averaging cuts per-capture noise near the match
   *  threshold). */
  framesToCapture?: number;
  /** Apply CLAHE lighting normalization (lib/faceApi/clahe.ts) to the frame
   *  before detection. Registration and punch-time verification both pass
   *  true, so the live capture compared against a registered reference gets
   *  the same lighting normalization the reference itself was built from. */
  normalizeLighting?: boolean;
  /** "turn_only" lets a head turn alone pass the liveness step (Punch In / Punch Out);
   *  the default, "blink_and_turn", needs BOTH (registration). */
  livenessMode?: LivenessMode;
  /** Diagnostics label only ("verify" for punch-time, "register" for enrollment). */
  purpose?: CapturePurpose;
}

function sleep(ms: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function generateCaptureSessionId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  // Fallback for a non-secure-context browser where crypto.randomUUID isn't
  // exposed - good enough for a client-side dedup key, not for anything
  // cryptographic.
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

interface UseFaceLivenessCapture {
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

export function useFaceLivenessCapture(
  { onCaptured, framesToCapture = 1, normalizeLighting = false, purpose = "verify", livenessMode = "blink_and_turn" }: UseFaceLivenessCaptureOptions,
): UseFaceLivenessCapture {
  const [phase, setPhase] = useState<LivenessCapturePhase>("idle");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [modelProgress, setModelProgress] = useState(getModelLoadProgress);
  const [liveHint, setLiveHint] = useState<string | null>(null);
  const [lowLight, setLowLight] = useState(false);
  const [livenessProgress, setLivenessProgress] = useState({ blink: false, turn: false });

  useEffect(() => subscribeModelLoadProgress(setModelProgress), []);

  const videoRef  = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const rafRef    = useRef<number | null>(null);
  const livenessTrackerRef  = useRef(new LivenessTracker(livenessMode));
  const stableFrameCountRef = useRef(0);
  const livenessStartRef    = useRef(0);
  const captureSessionIdRef = useRef(generateCaptureSessionId()); // re-minted in start() below, once per camera session
  const phaseRef            = useRef<LivenessCapturePhase>("idle"); // read fresh inside the raf loop, avoids stale closures
  const onCapturedRef       = useRef(onCaptured);                  // avoids restarting the loop when the caller's callback identity changes
  // Offscreen canvas used by the quality-gated capture path (grabVideoFrame/
  // applyClahe operate on this, never on the visible overlay canvasRef
  // above) - created lazily on first use, one per hook instance.
  const workingCanvasRef    = useRef<HTMLCanvasElement | null>(null);

  const telemetryRef        = useRef(new CaptureTelemetry(purpose, FACE_FLOW_V2));
  const hintCodeRef         = useRef<string | null>(null);
  const progressRef         = useRef({ blink: false, turn: false });
  const lowLightFramesRef   = useRef(0);
  const lowLightLatchedRef  = useRef(false);
  const lumaRef             = useRef<{ face: number; frame: number } | null>(null);
  const frameTickRef        = useRef(0);
  const sampleCanvasRef     = useRef<HTMLCanvasElement | null>(null);
  const fpsTimesRef         = useRef<number[]>([]);
  const wakeLockRef         = useRef<WakeLockSentinelLike | null>(null);
  const sessionRef          = useRef(0);          // bumped by start()/stop(): a late camera/model result for a closed session is discarded
  const boostRef            = useRef<CameraBoostState | null>(null);
  const liveOptionsRef      = useRef(DETECTOR_OPTIONS);   // preview loop only; back to the normal size each session
  const modelsWaitMsRef     = useRef(0);                  // time this session spent waiting for models (telemetry)
  const poseSettleRef       = useRef(new PoseSettleTracker()); // "look straight" pause after the head turn
  const livenessScoreRef    = useRef(0);                  // liveness score at the moment the challenge passed
  const livenessFramesRef   = useRef({ total: 0, withFace: 0 }); // face presence during the current liveness window

  // Punch-time capture may use a lower detector-confidence bar (flowConfig.ts); registration always keeps 0.8.
  const minDetectionScore = purpose === "verify" ? verifyMinDetectionScore() : QUALITY_THRESHOLDS.MIN_DETECTION_SCORE;
  // Directed head turn (punch only): the server names the direction for each capture session (useTurnChallenge).
  const isDirectedTurn = purpose === "verify" && livenessMode === "turn_only" && isDirectedTurnEnabled();
  const turnChallenge = useTurnChallenge(isDirectedTurn, livenessTrackerRef, telemetryRef);
  const { request: requestTurnChallenge, ensure: ensureTurnChallenge, cancel: cancelTurnChallenge } = turnChallenge;

  useEffect(() => { phaseRef.current = phase; }, [phase]);
  useEffect(() => { onCapturedRef.current = onCaptured; }, [onCaptured]);
  useEffect(() => { livenessTrackerRef.current.setMode(livenessMode); }, [livenessMode]);

  const stopCamera = useCallback(() => {
    if (rafRef.current !== null) { cancelAnimationFrame(rafRef.current); rafRef.current = null; }
    const tracks = streamRef.current?.getTracks() ?? [];
    streamRef.current = null;
    const boost = boostRef.current;
    boostRef.current = null;
    if (boost && boost.value !== boost.original) {
      // Put the camera's own brightness back first - some drivers keep the setting after the page
      // closes. The timeout guarantees the camera is released even if the restore never settles.
      const release = () => tracks.forEach(track => track.stop());
      void boost.track
        .applyConstraints({ advanced: [{ [boost.control]: boost.original } as unknown as MediaTrackConstraintSet] })
        .catch(() => undefined)
        .finally(release);
      window.setTimeout(release, 500);
    } else {
      tracks.forEach(track => track.stop());
    }
    void wakeLockRef.current?.release().catch(() => undefined);
    wakeLockRef.current = null;
  }, []);

  // Always release the camera on unmount - and close out diagnostics for a
  // session that was abandoned (no-op if it already finished or never began).
  useEffect(() => () => { telemetryRef.current.finish("cancelled"); stopCamera(); }, [stopCamera]);

  const showHint = useCallback((code: string | null, text: string | null) => {
    if (hintCodeRef.current === code) return;
    hintCodeRef.current = code;
    setLiveHint(text);
    if (code) telemetryRef.current.recordHint(code);
  }, []);

  const resetProgress = useCallback(() => {
    progressRef.current = { blink: false, turn: false };
    setLivenessProgress(progressRef.current);
  }, []);

  // Dim face -> raise the CAMERA's own exposure/brightness one small step (see cameraBoost.ts); a
  // no-op on cameras that expose neither control. Restored in stopCamera().
  const maybeBoostCamera = useCallback((faceLuminance: number) => {
    const boost = boostRef.current;
    if (!boost) return;
    const now = Date.now();
    if (now - boost.lastAt < CAMERA_BOOST_INTERVAL_MS) return;
    const next = nextBoostValue(boost.value, boost.range, faceLuminance);
    if (next === null) return;
    boost.lastAt = now;
    boost.value = next;
    void boost.track
      .applyConstraints({ advanced: [{ [boost.control]: next } as unknown as MediaTrackConstraintSet] })
      .catch(() => undefined);
    telemetryRef.current.recordFlag("camera_boost", boost.control);
  }, []);

  // Adds to the time this session spent waiting for face models, and notes whether the big files came from the
  // browser cache: the two numbers that show whether the preload is doing its job (see face_clockin_report).
  const recordModelsWait = useCallback((addedMs: number) => {
    modelsWaitMsRef.current += Math.max(0, Math.round(addedMs));
    telemetryRef.current.recordFlag("models_wait_ms", modelsWaitMsRef.current);
    telemetryRef.current.recordFlag("models_cache", getModelLoadInfo().cache);
  }, []);

  // A model-load failure ends the session with the matching code and message (timeout / self-test / generic).
  const failOnModels = useCallback((err: unknown) => {
    // Logged, not just shown: a proxy rule answering /models/* with an HTML page otherwise looks like a network drop.
    console.error("[useFaceLivenessCapture] failed to load face-api models:", err);
    const failure = describeModelLoadFailure(err);
    setErrorMessage(failure.message);
    telemetryRef.current.recordFailure(failure.code);
    telemetryRef.current.finish("error");
    stopCamera();
    setPhase("error");
  }, [stopCamera]);

  // Switches the live preview to the cheaper detector input once per session when the device needs it (camera.ts).
  const applyLiveDetectorInput = useCallback((backend: string, fps: number | null) => {
    if (!FACE_FLOW_V2 || liveOptionsRef.current === FAST_DETECTOR_OPTIONS) return;
    if (liveDetectorInput(DETECTOR_INPUT, backend, fps) !== FAST_DETECTOR_INPUT) return;
    liveOptionsRef.current = FAST_DETECTOR_OPTIONS;
    telemetryRef.current.recordFlag("detector_input_160", true);
  }, []);

  // One cheap quality-gated scan of the current frame (detector + landmarks + gate, no recognition network) - the
  // SCAN half of best-frame capture (lib/faceApi/bestFrames.ts, frameScan.ts). Every judged face feeds the gate-score
  // telemetry that face_clockin_report uses to pick the punch-time detection bar.
  const scanFrame = useCallback(async (): Promise<FrameScanResult> => {
    const video = videoRef.current;
    if (!video) return { frame: null, score: 0, reasons: [], codes: [], gateSample: null, quality: 0 };
    if (!workingCanvasRef.current) workingCanvasRef.current = document.createElement("canvas");
    const scanned = await scanQualityGatedFrame(video, workingCanvasRef.current, {
      normalizeLighting, minDetectionScore, maxFrameWidth: CAPTURE_MAX_FRAME_WIDTH, detectorOptions: DETECTOR_OPTIONS,
    });
    if (scanned.gateSample) telemetryRef.current.recordGateScore(scanned.gateSample.detectionScore, scanned.gateSample.frontality);
    return scanned;
  }, [normalizeLighting, minDetectionScore]);

  // After liveness already passed once, collect `framesToCapture`
  // quality-gated frame(s) and average them. At framesToCapture === 1 there is
  // no averaging or cross-frame consistency check to fail (a lone frame
  // trivially "agrees with itself" - see assessCaptureConsistency); at
  // framesToCapture > 1 both the per-frame gate AND the cross-frame
  // consistency check must pass. Never calls onCaptured with a capture that
  // didn't clear the gate(s) that apply; phase moves to "quality_failed"
  // instead, same retry shape as "liveness_failed".
  const captureMultipleFrames = useCallback(async (livenessScore: number) => {
    // If the modal is closed (stop()) while frames are still being captured, this capture belongs to a
    // dead session: it must never reach onCaptured (which would submit a punch/registration unasked).
    const session = sessionRef.current;
    const isStale = () => sessionRef.current !== session;
    setPhase("capturing_multi");
    // The big recognition model normally finishes downloading while the person is turning their
    // head; only if it has not yet do we wait for it here, with a plain notice.
    if (!isRecognitionReady()) {
      showHint("recognition_wait", "Almost ready — finishing setup…");
      const waitStartedAt = Date.now();
      try {
        await loadRecognitionModel();
      } catch (err: unknown) {
        if (isStale()) return;
        failOnModels(err);
        return;
      }
      if (isStale()) return;
      telemetryRef.current.recordFlag("recognition_wait_ms", Date.now() - waitStartedAt);
      recordModelsWait(Date.now() - waitStartedAt);
    }
    showHint(null, null); // framing hints are done - the stage shows "Hold still" now

    // The first frame described is the best-ranked one: the optional extra models (new recognition model, passive
    // liveness - onnx/captureExtras.ts) run on that same frame.
    const best: { face: BestFrameFace | null } = { face: null };
    const qualityOf = new Map<HTMLCanvasElement, number>();
    const usedQualities: number[] = [];
    const scan = async (): Promise<ScannedFrame<HTMLCanvasElement>> => {
      const scanned = await scanFrame();
      if (scanned.frame) qualityOf.set(scanned.frame, scanned.quality);
      return scanned;
    };
    const describe = async (frame: HTMLCanvasElement): Promise<number[] | null> => {
      const described = await describeFrame(frame, DETECTOR_OPTIONS);
      if (described && !best.face) best.face = { frame, landmarks: described.landmarks, box: described.box };
      if (described) usedQualities.push(qualityOf.get(frame) ?? Number.NaN);
      return described?.descriptor ?? null;
    };
    const outcome = await captureBestDescriptors<HTMLCanvasElement>(
      { scan, describe, sleep, isStale },
      {
        framesToCapture, maxScans: framesToCapture * MULTI_FRAME_ATTEMPTS_PER_TARGET_FRAME,
        intervalMs: MULTI_FRAME_INTERVAL_MS, spare: BEST_FRAME_SPARE,
      },
    );
    if (outcome.kind === "stale") return;
    outcome.rejectedCodes.forEach(codes => codes.forEach(code => telemetryRef.current.recordFailure(code)));
    telemetryRef.current.recordFlag("frame_scans", outcome.scans);

    if (outcome.kind === "not_enough") {
      // The most recent attempt with an identifiable cause wins (see
      // selectFailureMessage) - falls back to the generic copy only when no
      // attempt ever pinned down a specific reason (e.g. a face was never
      // detected at all).
      const specificReason = selectFailureMessage(outcome.reasonsPerAttempt);
      setErrorMessage(
        specificReason
        ?? (framesToCapture > 1
          ? "Couldn't get enough clear captures — make sure you're well-lit, centered, and holding still, then try again."
          : "Couldn't get a clear capture — make sure you're well-lit, centered, and holding still, then try again."),
      );
      setPhase("quality_failed");
      return;
    }

    const collected = outcome.descriptors;
    const consistency = assessCaptureConsistency(collected, MAX_INTRA_CAPTURE_DISTANCE);
    if (!consistency.passed) {
      telemetryRef.current.recordFailure("inconsistent_frames");
      setErrorMessage("Your captures didn't quite agree with each other — hold still and try again.");
      setPhase("quality_failed");
      return;
    }

    const finalDescriptor = averageDescriptors(collected);
    // Last line of defence before anything is submitted: exactly 128 finite values. A malformed vector would only be
    // refused by the server as a mismatch - and counted towards the employee's lockout - so it is stopped here with a
    // retryable error instead. Always on: it can never stop a valid descriptor. (Never logs the values.)
    if (!isValidDescriptor(finalDescriptor)) {
      telemetryRef.current.recordFailure("descriptor_invalid");
      telemetryRef.current.finish("error");
      stopCamera();
      setErrorMessage("Face capture didn't produce a valid result. Please try again.");
      setPhase("error");
      return;
    }

    let extras: CaptureExtras = {};
    if (best.face && hasExtraModels()) {
      const extrasStartedAt = Date.now();
      extras = await computeCaptureExtras(best.face, code => telemetryRef.current.recordFailure(code));
      if (isStale()) return;
      // Punch captures: attach the signals to this capture session on the server (web and voice punches alike).
      if (purpose === "verify" && hasSignals(extras)) {
        const isSent = await sendCaptureSignals(captureSessionIdRef.current, extras);
        if (isStale()) return;
        if (!isSent) telemetryRef.current.recordFailure("signals_not_sent");
      }
      telemetryRef.current.recordFlag("extras_ms", Date.now() - extrasStartedAt);
    }

    telemetryRef.current.finish("captured");
    setPhase("captured");
    onCapturedRef.current(finalDescriptor, livenessScore, captureSessionIdRef.current, {
      frameCount: collected.length,
      variance: consistency.meanPairwiseDistance,
      qualityScore: captureQualityScore(usedQualities),
    }, extras);
  }, [framesToCapture, scanFrame, showHint, stopCamera, failOnModels, recordModelsWait, purpose]);

  const captureAndFinish = useCallback(async (livenessScore: number) => {
    await captureMultipleFrames(livenessScore);
  }, [captureMultipleFrames]);

  // Ends the "look straight" pause once it has settled or timed out: records how it went, then starts the capture
  // with the liveness score taken when the challenge passed. Returns whether the preview loop should keep running.
  const continueAfterSettle = useCallback((status: PoseSettleStatus): boolean => {
    if (status === "waiting") return true;
    const settle = poseSettleRef.current;
    telemetryRef.current.recordFlag("pose_settle", status);
    telemetryRef.current.recordFlag("pose_settle_ms", settle.elapsedMs(Date.now()));
    settle.reset();
    showHint(null, null);
    void captureAndFinish(livenessScoreRef.current);
    return false; // capture takes over - stop the detection loop
  }, [captureAndFinish, showHint]);

  const handleFrame = useCallback((
    result: DetectionWithLandmarks | undefined,
    canvas: HTMLCanvasElement,
    video: HTMLVideoElement,
  ): boolean => {
    syncCanvasSize(canvas, video);
    const currentPhase = phaseRef.current;

    if (currentPhase === "liveness_checking") {
      livenessFramesRef.current.total += 1;
      if (result) livenessFramesRef.current.withFace += 1;
    }

    if (!result) {
      stableFrameCountRef.current = 0;
      clearOverlay(canvas);
      if (currentPhase === "liveness_checking" && poseSettleRef.current.isActive) {
        return continueAfterSettle(poseSettleRef.current.noFace(Date.now()));
      }
      return true;
    }

    const nativeSize = { width: video.videoWidth, height: video.videoHeight };
    const box = result.detection.box;

    if (FLOW.luminanceSampling && (currentPhase === "detecting" || currentPhase === "liveness_checking")) {
      frameTickRef.current += 1;
      if (frameTickRef.current % LUMINANCE_SAMPLE_EVERY_N_FRAMES === 1) {
        try {
          if (!sampleCanvasRef.current) sampleCanvasRef.current = document.createElement("canvas");
          lumaRef.current = sampleFaceAndFrameLuminance(video, sampleCanvasRef.current, box);
          maybeBoostCamera(lumaRef.current.face);
        } catch { /* video not ready this instant - keep the last reading */ }
      }
    }

    if (currentPhase === "detecting") {
      let ready = true;
      if (FLOW.readinessGate) {
        // Tell the employee what to fix NOW - before liveness + capture have
        // run and failed - and only start liveness once the face is inside the
        // dotted guide at a workable distance. Lighting only ever produces hints.
        const readiness = assessLiveReadiness({
          faceWidthRatio: box.width / nativeSize.width,
          frontality: computeFrontality(
            result.landmarks.getLeftEye(), result.landmarks.getRightEye(), result.landmarks.getNose()[3],
          ),
          detectionScore: result.detection.score,
          insideGuide: faceInsideGuide(box, nativeSize),
          faceLuminance: lumaRef.current?.face ?? null,
          frameLuminance: lumaRef.current?.frame ?? null,
        });

        lowLightFramesRef.current = readiness.lowLight ? lowLightFramesRef.current + 1 : 0;
        if (!lowLightLatchedRef.current && lowLightFramesRef.current >= LOW_LIGHT_FRAMES_TO_LATCH) {
          lowLightLatchedRef.current = true;
          setLowLight(true);
          telemetryRef.current.recordFlag("fill_light", true);
        }

        if (readiness.code && readiness.hint) showHint(readiness.code, readiness.hint);
        else showHint(null, null);

        ready = readiness.ready;
      }

      drawDetectionBox(canvas, box, nativeSize, ready ? OVERLAY_COLOR.detecting : OVERLAY_COLOR.checking);
      stableFrameCountRef.current = ready ? stableFrameCountRef.current + 1 : 0;
      if (stableFrameCountRef.current >= STABLE_FRAMES_TO_START_LIVENESS) {
        livenessTrackerRef.current.reset();
        ensureTurnChallenge();
        resetProgress();
        livenessStartRef.current = Date.now();
        livenessFramesRef.current = { total: 0, withFace: 0 };
        telemetryRef.current.recordLivenessAttempt();
        showHint(null, null);
        setPhase("liveness_checking");
      }
      return true;
    }

    if (currentPhase === "liveness_checking") {
      livenessTrackerRef.current.addSample(result.landmarks);
      const liveness = livenessTrackerRef.current.getResult();
      drawDetectionBox(canvas, box, nativeSize, liveness.passed ? OVERLAY_COLOR.passed : OVERLAY_COLOR.checking);

      const seen = livenessTrackerRef.current.getProgress();
      const requiredDirection = turnChallenge.directionRef.current;
      if (requiredDirection && livenessTrackerRef.current.turnedTheWrongWay) {
        showHint("turn_other_way", wrongWayHint(requiredDirection));
      }
      if (seen.blink !== progressRef.current.blink || seen.turn !== progressRef.current.turn) {
        progressRef.current = seen;
        setLivenessProgress(seen);
      }

      if (liveness.passed) {
        if (!FLOW.poseSettle) {
          void captureAndFinish(liveness.score);
          return false; // capture takes over - stop the detection loop
        }
        // The turn that passed liveness usually leaves the face still turned: wait (briefly) for a frontal pose so the
        // capture's frames are not rejected as not_frontal. See lib/faceApi/poseSettle.ts.
        const now = Date.now();
        const settle = poseSettleRef.current;
        if (!settle.isActive) {
          settle.begin(now);
          livenessScoreRef.current = liveness.score;
          showHint("look_straight", LOOK_STRAIGHT_HINT);
        }
        const frontality = computeFrontality(
          result.landmarks.getLeftEye(), result.landmarks.getRightEye(), result.landmarks.getNose()[3],
        );
        return continueAfterSettle(settle.update(frontality, now));
      }
      const windowOver = isLivenessWindowOver({
        elapsedMs: Date.now() - livenessStartRef.current, baseMs: LIVENESS_TIMEOUT_MS,
        extendedMs: LIVENESS_EXTENDED_TIMEOUT_MS, totalFrames: livenessFramesRef.current.total,
        faceFrames: livenessFramesRef.current.withFace, turnSeen: seen.turn,
      });
      if (windowOver) {
        telemetryRef.current.recordLivenessTimeout(seen.blink, seen.turn);
        setPhase("liveness_failed");
        return false;
      }
    }
    return true;
  }, [captureAndFinish, continueAfterSettle, resetProgress, showHint, maybeBoostCamera, ensureTurnChallenge, turnChallenge.directionRef]);

  const runDetectionLoop = useCallback(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || video.readyState < 2) {
      rafRef.current = requestAnimationFrame(runDetectionLoop);
      return;
    }

    faceapi
      .detectSingleFace(video, liveOptionsRef.current)
      .withFaceLandmarks()
      .then(result => {
        if (FACE_FLOW_V2) {
          // Detection rate over a sliding window: reported for diagnostics, and used to drop the PREVIEW loop to the
          // cheaper detector input on a slow device (capture-time detection is unaffected).
          const times = fpsTimesRef.current;
          times.push(performance.now());
          if (times.length >= FPS_WINDOW_FRAMES) {
            const fps = ((times.length - 1) * 1000) / (times[times.length - 1] - times[0]);
            telemetryRef.current.recordFps(fps);
            applyLiveDetectorInput("", fps);
            fpsTimesRef.current = [];
          }
        }
        const shouldContinue = handleFrame(result, canvas, video);
        if (shouldContinue) rafRef.current = requestAnimationFrame(runDetectionLoop);
        return undefined;
      })
      .catch(() => { rafRef.current = requestAnimationFrame(runDetectionLoop); });
  }, [handleFrame, applyLiveDetectorInput]);

  // Opens the camera for this session and starts the preview. Returns false (phase already set to the right error)
  // when the camera is denied or unavailable, or when the session went stale meanwhile (camera released again).
  const startCamera = useCallback(async (isStale: () => boolean): Promise<boolean> => {
    let stream: MediaStream;
    try {
      stream = await openFaceCamera(navigator.mediaDevices, FACE_FLOW_V2);
    } catch (err: unknown) {
      if (isStale()) return false;
      const name = (err as { name?: string } | null)?.name;
      const denied = name === "NotAllowedError" || name === "PermissionDeniedError";
      telemetryRef.current.recordFailure(denied ? "camera_denied" : "camera_error");
      telemetryRef.current.finish("error");
      if (denied) {
        setPhase("camera_denied");
      } else {
        setErrorMessage("Could not access the camera. Please check it isn't in use by another app.");
        setPhase("error");
      }
      return false;
    }
    if (isStale()) { stream.getTracks().forEach(track => track.stop()); return false; }

    try {
      streamRef.current = stream;
      boostRef.current = FLOW.cameraBoost ? await prepareCameraBoost(stream) : null;
      // Keep the screen awake (and from dimming) while the camera is in use.
      try {
        const nav = navigator as Navigator & { wakeLock?: { request: (type: "screen") => Promise<WakeLockSentinelLike> } };
        wakeLockRef.current = (await nav.wakeLock?.request("screen")) ?? null;
      } catch { /* unsupported or denied - harmless */ }
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
    } catch {
      if (isStale()) return false;
      telemetryRef.current.recordFailure("camera_error");
      telemetryRef.current.finish("error");
      stopCamera();
      setErrorMessage("Could not access the camera. Please check it isn't in use by another app.");
      setPhase("error");
      return false;
    }
    if (isStale()) { stopCamera(); return false; }
    return true;
  }, [stopCamera]);

  const start = useCallback(async () => {
    setErrorMessage(null);
    stableFrameCountRef.current = 0;
    captureSessionIdRef.current = generateCaptureSessionId(); // fresh camera session
    requestTurnChallenge(captureSessionIdRef.current);
    telemetryRef.current.begin(captureSessionIdRef.current, "");
    telemetryRef.current.recordFlag("loader_v2", isFaceLoaderV2()); // face_clockin_report splits load times by it
    telemetryRef.current.recordFlag("min_detection_score", minDetectionScore); // which capture bar this session used
    poseSettleRef.current.reset();
    lowLightFramesRef.current = 0;
    lowLightLatchedRef.current = false;
    lumaRef.current = null;
    frameTickRef.current = 0;
    fpsTimesRef.current = [];
    liveOptionsRef.current = DETECTOR_OPTIONS;
    modelsWaitMsRef.current = 0;
    hintCodeRef.current = null;
    setLiveHint(null);
    setLowLight(false);
    resetProgress();

    const session = ++sessionRef.current;
    const isStale = () => sessionRef.current !== session;

    // Ask for the camera at once and load the models alongside it: the permission prompt appears the moment Punch In
    // is clicked, and the person can be allowing it while any remaining model / warm-up work finishes (normally
    // already done - see FaceModelPreloader). Only the small detector + landmark models gate the flow; the large
    // recognition model keeps downloading in the background and is awaited only at the final capture step.
    setPhase("requesting_camera");
    const modelsOutcome: Promise<unknown> = loadDetectionModels().then(() => null, (err: unknown) => err ?? new Error("models"));
    void loadRecognitionModel().catch(() => undefined);

    const isLive = await startCamera(isStale);
    if (!isLive) return;

    // Camera is live; only now wait for the models (usually already loaded, so this is instant).
    if (!isDetectionReady()) setPhase("loading_models");
    const modelsWaitStartedAt = Date.now();
    const modelsError = await modelsOutcome;
    if (isStale()) return;
    recordModelsWait(Date.now() - modelsWaitStartedAt);
    if (modelsError) {
      failOnModels(modelsError);
      return;
    }

    let backend = "";
    try { backend = faceapi.tf.getBackend() ?? ""; } catch { /* diagnostics only */ }
    telemetryRef.current.setTfBackend(backend);
    // No WebGL means every detection runs on the CPU: start the preview on the cheaper detector input at once.
    applyLiveDetectorInput(backend, null);

    setPhase("detecting");
    rafRef.current = requestAnimationFrame(runDetectionLoop);
  }, [runDetectionLoop, resetProgress, startCamera, recordModelsWait, failOnModels, applyLiveDetectorInput, minDetectionScore, requestTurnChallenge]);

  const retry = useCallback(() => {
    setErrorMessage(null);
    stableFrameCountRef.current = 0;
    livenessTrackerRef.current.reset();
    poseSettleRef.current.reset();
    resetProgress();
    telemetryRef.current.recordManualRetry();
    showHint(null, null);

    // No live camera yet (denied, or a hard error before/without one) - only option is asking again.
    if (!streamRef.current || phase === "camera_denied" || phase === "error") {
      void start();
      return;
    }
    // Camera is already live - just re-run framing + liveness, no new permission prompt (and a new turn direction).
    requestTurnChallenge(captureSessionIdRef.current);
    setPhase("detecting");
    rafRef.current = requestAnimationFrame(runDetectionLoop);
  }, [phase, runDetectionLoop, start, resetProgress, showHint, requestTurnChallenge]);

  const stop = useCallback(() => {
    sessionRef.current += 1; // any start() still awaiting the camera/models must not resume
    cancelTurnChallenge();
    const endedOn = phaseRef.current;
    telemetryRef.current.finish(
      endedOn === "quality_failed" || endedOn === "liveness_failed" ? "failed"
        : endedOn === "error" || endedOn === "camera_denied" ? "error"
        : "cancelled",
    );
    stopCamera();
    setPhase("idle");
    setErrorMessage(null);
    stableFrameCountRef.current = 0;
    livenessTrackerRef.current.reset();
    poseSettleRef.current.reset();
    resetProgress();
    hintCodeRef.current = null;
    setLiveHint(null);
    setLowLight(false);
    lowLightLatchedRef.current = false;
  }, [stopCamera, resetProgress, cancelTurnChallenge]);

  return {
    phase, errorMessage, liveHint, lowLight, livenessProgress, modelProgress, turnDirection: turnChallenge.direction,
    videoRef, canvasRef, start, retry, stop,
  };
}
