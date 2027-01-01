"use client";

// The shared camera + face-detection + liveness engine behind every face capture flow in the app: loads models ->
// gets the camera -> frames the face -> runs the liveness challenge -> extracts the descriptor, then hands it to the
// caller via onCaptured. What happens with that descriptor (submit it for registration approval, or verify it against
// an approved one at punch time) is entirely up to the caller - this hook knows nothing about either.
//
// Built from focused parts: useFaceCamera (camera, wake lock, brightness boost), useLivenessPreview (the preview loop:
// framing, liveness, "look straight"), useBestFrameCapture (the capture step), useTurnChallenge (directed head turn),
// with the numbers and shared types in lib/faceApi/livenessCaptureConfig.ts. This hook owns the state, the per-session
// refs, and start / retry / stop.
//
// Flow V2 (NEXT_PUBLIC_FACE_FLOW_V2, default on - see lib/faceApi/flowConfig.ts) adds live framing hints, a readiness
// gate, a screen "fill light", a camera-brightness boost, faster frame spacing and diagnostics. With the switch off none
// of those run; liveness requirements, the quality gate and the consistency check are identical either way.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  faceapi, loadDetectionModels, loadRecognitionModel, isDetectionReady,
  getModelLoadProgress, subscribeModelLoadProgress, getModelLoadInfo, describeModelLoadFailure,
} from "@/lib/faceApi/loadModels";
import { DETECTOR_INPUT, FAST_DETECTOR_INPUT, liveDetectorInput } from "@/lib/faceApi/camera";
import { LivenessTracker } from "@/lib/faceApi/liveness";
import { prepareExtraModels } from "@/lib/faceApi/onnx/captureExtras";
import { CaptureTelemetry } from "@/lib/faceApi/telemetry";
import { FACE_FLOW_V2, isDirectedTurnEnabled, isFaceLoaderV2, verifyMinDetectionScore } from "@/lib/faceApi/flowConfig";
import { QUALITY_THRESHOLDS } from "@/lib/faceApi/qualityGate";
import { PoseSettleTracker } from "@/lib/faceApi/poseSettle";
import {
  DETECTOR_OPTIONS, FAST_DETECTOR_OPTIONS, VERIFY_STABLE_FRAMES, generateCaptureSessionId,
  type CaptureContext, type LivenessCapturePhase, type UseFaceLivenessCapture, type UseFaceLivenessCaptureOptions,
} from "@/lib/faceApi/livenessCaptureConfig";
import { useTurnChallenge } from "@/hooks/useTurnChallenge";
import { useFaceCamera } from "@/hooks/useFaceCamera";
import { useBestFrameCapture } from "@/hooks/useBestFrameCapture";
import { useLivenessPreview, type PreviewRefs } from "@/hooks/useLivenessPreview";
import { faceSwitchStore } from "@/lib/faceApi/runtimeSwitches";

// Re-exported: callers have always imported these types from this hook.
export type { CaptureQualityMeta, LivenessCapturePhase } from "@/lib/faceApi/livenessCaptureConfig";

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

  // Shared by every part of the engine (see CaptureContext).
  const videoRef            = useRef<HTMLVideoElement | null>(null);
  const canvasRef           = useRef<HTMLCanvasElement | null>(null);
  const rafRef              = useRef<number | null>(null);
  const telemetryRef        = useRef(new CaptureTelemetry(purpose, FACE_FLOW_V2));
  const sessionRef          = useRef(0);          // bumped by start()/stop(): a late camera/model result for a closed session is discarded
  const captureSessionIdRef = useRef(generateCaptureSessionId()); // re-minted in start(), once per camera session
  const phaseRef            = useRef<LivenessCapturePhase>("idle"); // read fresh inside the raf loop, avoids stale closures
  const livenessTrackerRef  = useRef(new LivenessTracker(livenessMode, purpose === "verify" ? VERIFY_STABLE_FRAMES : undefined));
  const onCapturedRef       = useRef(onCaptured);                  // avoids restarting the loop when the caller's callback identity changes
  // Per-session preview state (see PreviewRefs); start / retry / stop reset it.
  const stableFrameCountRef = useRef(0);
  const steadyFramesRef     = useRef<faceapi.FaceLandmarks68[]>([]); // the framed, frontal frames just before liveness
  const livenessStartRef    = useRef(0);
  const livenessFramesRef   = useRef({ total: 0, withFace: 0 });   // face presence during the current liveness window
  const livenessScoreRef    = useRef(0);                           // liveness score at the moment the challenge passed
  const poseSettleRef       = useRef(new PoseSettleTracker());     // "look straight" pause after the head turn
  const progressRef         = useRef({ blink: false, turn: false });
  const lowLightFramesRef   = useRef(0);
  const lowLightLatchedRef  = useRef(false);
  const lumaRef             = useRef<{ face: number; frame: number } | null>(null);
  const frameTickRef        = useRef(0);
  const sampleCanvasRef     = useRef<HTMLCanvasElement | null>(null);
  const fpsTimesRef         = useRef<number[]>([]);
  const liveOptionsRef      = useRef(DETECTOR_OPTIONS);            // preview loop only; back to the normal size each session
  const hintCodeRef         = useRef<string | null>(null);
  const modelsWaitMsRef     = useRef(0);                           // time this session spent waiting for models (telemetry)

  const context = useMemo<CaptureContext>(() => ({
    videoRef, canvasRef, rafRef, telemetryRef, sessionRef, captureSessionIdRef, phaseRef, livenessTrackerRef,
    onCapturedRef, setPhase, setErrorMessage,
  }), []);
  const previewRefs = useMemo<PreviewRefs>(() => ({
    stableFrameCountRef, steadyFramesRef, livenessStartRef, livenessFramesRef, livenessScoreRef, poseSettleRef, progressRef,
    lowLightFramesRef, lowLightLatchedRef, lumaRef, frameTickRef, sampleCanvasRef, fpsTimesRef, liveOptionsRef,
  }), []);

  // Punch-time capture may use a lower detector-confidence bar (flowConfig.ts); registration always keeps 0.8.
  const minDetectionScore = purpose === "verify" ? verifyMinDetectionScore() : QUALITY_THRESHOLDS.MIN_DETECTION_SCORE;
  // Directed head turn (punch only): the server names the direction for each capture session (useTurnChallenge).
  const isDirectedTurn = purpose === "verify" && livenessMode === "turn_only" && isDirectedTurnEnabled();
  const turnChallenge = useTurnChallenge(isDirectedTurn, livenessTrackerRef, telemetryRef);
  const { request: requestTurnChallenge, ensure: ensureTurnChallenge, cancel: cancelTurnChallenge } = turnChallenge;

  useEffect(() => { phaseRef.current = phase; telemetryRef.current.recordStep(phase); }, [phase]);
  useEffect(() => { onCapturedRef.current = onCaptured; }, [onCaptured]);
  useEffect(() => { livenessTrackerRef.current.setMode(livenessMode); }, [livenessMode]);

  const { streamRef, stopCamera, startCamera, maybeBoostCamera } = useFaceCamera(context);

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

  // Puts the live preview on the cheaper detector input when there is no WebGL (camera.ts).
  const applyLiveDetectorInput = useCallback((backend: string) => {
    if (!FACE_FLOW_V2 || liveOptionsRef.current === FAST_DETECTOR_OPTIONS) return;
    if (liveDetectorInput(DETECTOR_INPUT, backend) !== FAST_DETECTOR_INPUT) return;
    liveOptionsRef.current = FAST_DETECTOR_OPTIONS;
    telemetryRef.current.recordFlag("detector_input_160", true);
  }, []);

  const captureAndFinish = useBestFrameCapture(
    context, { framesToCapture, normalizeLighting, minDetectionScore, purpose },
    { showHint, stopCamera, failOnModels, recordModelsWait },
  );
  const runDetectionLoop = useLivenessPreview(context, previewRefs, {
    captureAndFinish, showHint, resetProgress, maybeBoostCamera, ensureTurnChallenge,
    turnDirectionRef: turnChallenge.directionRef, setLowLight, setLivenessProgress, purpose,
  });

  const start = useCallback(async () => {
    setErrorMessage(null);
    stableFrameCountRef.current = 0;
    steadyFramesRef.current = [];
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
    void prepareExtraModels();

    // The in-app Face ID upgrade switches are NEVER waited for here (no latency versus production): the camera opens
    // with the values already in the browser - fetched at login (FaceModelPreloader) and when the registration window
    // opens - and old ones are refreshed in the background. A value that arrives later still turns on the preview
    // switches (zoom, distance rules) for this capture; the camera size (HD) applies from the next capture.
    faceSwitchStore.refresh();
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
    applyLiveDetectorInput(backend);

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
  }, [phase, runDetectionLoop, start, resetProgress, showHint, requestTurnChallenge, streamRef]);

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
