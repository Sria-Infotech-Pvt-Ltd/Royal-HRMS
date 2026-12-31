"use client";

// The live preview loop of the face capture engine (useFaceLivenessCapture): detects the face on every animation
// frame, guides the framing (readiness gate, hints, fill light), runs the liveness challenge (with the "look straight"
// pause after the head turn and the stretched window), and hands over to the capture step once liveness passes.
import { useCallback, useRef, type RefObject } from "react";
import { faceapi } from "@/lib/faceApi/loadModels";
import { faceInsideGuide } from "@/lib/faceApi/guide";
import { syncCanvasSize, drawDetectionBox, clearOverlay, OVERLAY_COLOR } from "@/lib/faceApi/overlay";
import { sampleFaceAndFrameLuminance } from "@/lib/faceApi/frameCapture";
import { assessLiveReadiness } from "@/lib/faceApi/readiness";
import { FACE_FLOW_V2 } from "@/lib/faceApi/flowConfig";
import { computeFrontality } from "@/lib/faceApi/qualityGate";
import { LOOK_STRAIGHT_HINT, type PoseSettleStatus, type PoseSettleTracker } from "@/lib/faceApi/poseSettle";
import { isLivenessWindowOver } from "@/lib/faceApi/livenessWindow";
import { wrongWayHint } from "@/lib/faceApi/turnChallenge";
import type { TurnDirection } from "@/lib/faceApi/liveness";
import type { CapturePurpose } from "@/lib/faceApi/telemetry";
import {
  assessPixelDistance, assessRatioDistance, capturePixelScale, interEyeDistance, isBoxClipped, type DistanceCode,
} from "@/lib/faceApi/pixelGate";
import { isAutoZoomEnabled, isPixelGateEnabled, isRoiDetectEnabled, minInterEyePixels } from "@/lib/faceApi/distanceConfig";
import { FAR_MODE_OFF, nextFarMode, type FarModeState } from "@/lib/faceApi/farMode";
import { isSameZoom, NO_ZOOM, stepZoom, targetZoom, zoomTransform, type ZoomState } from "@/lib/faceApi/autoZoom";
import {
  FAR_DETECTOR_OPTIONS, FLOW, FPS_WINDOW_FRAMES, LIVENESS_EXTENDED_TIMEOUT_MS, LIVENESS_TIMEOUT_MS, LOW_LIGHT_FRAMES_TO_LATCH,
  LUMINANCE_SAMPLE_EVERY_N_FRAMES, STABLE_FRAMES_TO_START_LIVENESS, VERIFY_STABLE_FRAMES, CAPTURE_MAX_FRAME_WIDTH, type CaptureContext,
  type DetectionWithLandmarks,
} from "@/lib/faceApi/livenessCaptureConfig";

interface PreviewDistance {
  ratioCode: DistanceCode | null;
  pixelCode: DistanceCode | null;
}

/** Plan Phase 1D: one smoothing step of the preview zoom towards this face (or back to no zoom when the face is
 *  lost). Writes the style directly - once per frame through React state would re-render the modal every frame. */
function applyAutoZoom(
  video: HTMLVideoElement, result: DetectionWithLandmarks | undefined, zoomRef: RefObject<ZoomState>,
): void {
  const layer = video.parentElement;
  if (!layer || layer.dataset.faceZoom !== "1") return;
  const target = result ? targetZoom(result.detection.box, { width: video.videoWidth, height: video.videoHeight }) : NO_ZOOM;
  const next = stepZoom(zoomRef.current, target);
  if (isSameZoom(next, zoomRef.current)) return;
  zoomRef.current = next;
  layer.style.transform = zoomTransform(next);
}

/** Both distance rules on one live-preview face. The eye distance is converted into the pixels the capture step will
 *  hand the recognition network (capturePixelScale), so the preview never calls "ready" a face the capture would
 *  then refuse as too far. */
function previewDistance(
  result: DetectionWithLandmarks, nativeSize: { width: number; height: number }, purpose: CapturePurpose,
): PreviewDistance {
  const box = result.detection.box;
  const faceWidthRatio = nativeSize.width > 0 ? box.width / nativeSize.width : 0;
  const scale = capturePixelScale(nativeSize.width, CAPTURE_MAX_FRAME_WIDTH, isRoiDetectEnabled());
  const iedPx = interEyeDistance(result.landmarks.getLeftEye(), result.landmarks.getRightEye()) * scale;
  return {
    ratioCode: assessRatioDistance(faceWidthRatio),
    pixelCode: assessPixelDistance({
      iedPx, faceWidthRatio, clipped: isBoxClipped(box, nativeSize), minIedPx: minInterEyePixels(purpose),
    }),
  };
}

type Progress = { blink: boolean; turn: boolean };

/** Per-session preview state, owned by useFaceLivenessCapture (start/retry/stop reset it). */
export interface PreviewRefs {
  stableFrameCountRef: RefObject<number>;
  /** Landmarks of the current run of well-framed frames: the "looking straight" baseline of the head-turn check. */
  steadyFramesRef: RefObject<faceapi.FaceLandmarks68[]>;
  livenessStartRef: RefObject<number>;
  livenessFramesRef: RefObject<{ total: number; withFace: number }>;
  livenessScoreRef: RefObject<number>;
  poseSettleRef: RefObject<PoseSettleTracker>;
  progressRef: RefObject<Progress>;
  lowLightFramesRef: RefObject<number>;
  lowLightLatchedRef: RefObject<boolean>;
  lumaRef: RefObject<{ face: number; frame: number } | null>;
  frameTickRef: RefObject<number>;
  sampleCanvasRef: RefObject<HTMLCanvasElement | null>;
  fpsTimesRef: RefObject<number[]>;
  liveOptionsRef: RefObject<faceapi.TinyFaceDetectorOptions>;
}

interface PreviewDeps {
  captureAndFinish: (livenessScore: number) => Promise<void>;
  showHint: (code: string | null, text: string | null) => void;
  resetProgress: () => void;
  maybeBoostCamera: (faceLuminance: number) => void;
  ensureTurnChallenge: () => void;
  turnDirectionRef: RefObject<TurnDirection | null>;
  setLowLight: (isLow: boolean) => void;
  setLivenessProgress: (progress: Progress) => void;
  purpose: CapturePurpose;
}

export function useLivenessPreview(context: CaptureContext, refs: PreviewRefs, deps: PreviewDeps) {
  const { videoRef, canvasRef, rafRef, telemetryRef, phaseRef, livenessTrackerRef, setPhase } = context;
  const { captureAndFinish, showHint, resetProgress, maybeBoostCamera, ensureTurnChallenge } = deps;
  const { turnDirectionRef, setLowLight, setLivenessProgress, purpose } = deps;
  const zoomRef = useRef<ZoomState>(NO_ZOOM);
  const farModeRef = useRef<FarModeState>(FAR_MODE_OFF);

  // Ends the "look straight" pause once it has settled or timed out: records how it went, then starts the capture
  // with the liveness score taken when the challenge passed. Returns whether the preview loop should keep running.
  const continueAfterSettle = useCallback((status: PoseSettleStatus): boolean => {
    if (status === "waiting") return true;
    const settle = refs.poseSettleRef.current;
    telemetryRef.current.recordFlag("pose_settle", status);
    telemetryRef.current.recordFlag("pose_settle_ms", settle.elapsedMs(Date.now()));
    settle.reset();
    showHint(null, null);
    void captureAndFinish(refs.livenessScoreRef.current);
    return false; // capture takes over - stop the detection loop
  }, [captureAndFinish, showHint, refs, telemetryRef]);

  // Framing step: tell the employee what to fix NOW - before liveness + capture have run and failed - and only start
  // liveness once the face is inside the dotted guide at a workable distance. Lighting only ever produces hints.
  const handleFraming = useCallback((result: DetectionWithLandmarks, canvas: HTMLCanvasElement, nativeSize: { width: number; height: number }) => {
    const box = result.detection.box;
    let ready = true;
    if (FLOW.readinessGate) {
      const distance = previewDistance(result, nativeSize, purpose);
      if (distance.ratioCode === "too_far") telemetryRef.current.recordPreviewTooFar(distance.pixelCode === null);
      const readiness = assessLiveReadiness({
        faceWidthRatio: box.width / nativeSize.width,
        frontality: computeFrontality(result.landmarks.getLeftEye(), result.landmarks.getRightEye(), result.landmarks.getNose()[3]),
        detectionScore: result.detection.score,
        // With auto-zoom the preview centres the face in the oval itself; "fully in frame" is the pixel rule's job.
        insideGuide: isAutoZoomEnabled() ? undefined : faceInsideGuide(box, nativeSize),
        faceLuminance: refs.lumaRef.current?.face ?? null,
        frameLuminance: refs.lumaRef.current?.frame ?? null,
        ...(isPixelGateEnabled() ? { distanceCode: distance.pixelCode } : {}),
        isZoomed: isAutoZoomEnabled(),
      });
      refs.lowLightFramesRef.current = readiness.lowLight ? refs.lowLightFramesRef.current + 1 : 0;
      if (!refs.lowLightLatchedRef.current && refs.lowLightFramesRef.current >= LOW_LIGHT_FRAMES_TO_LATCH) {
        refs.lowLightLatchedRef.current = true;
        setLowLight(true);
        telemetryRef.current.recordFlag("fill_light", true);
      }
      if (readiness.code && readiness.hint) showHint(readiness.code, readiness.hint);
      else showHint(null, null);
      ready = readiness.ready;
    }
    drawDetectionBox(canvas, box, nativeSize, ready ? OVERLAY_COLOR.detecting : OVERLAY_COLOR.checking);
    if (!ready || refs.stableFrameCountRef.current === 0) refs.steadyFramesRef.current = [];
    refs.stableFrameCountRef.current = ready ? refs.stableFrameCountRef.current + 1 : 0;
    if (ready) refs.steadyFramesRef.current.push(result.landmarks);
    const framesNeeded = FACE_FLOW_V2 && purpose === "verify" ? VERIFY_STABLE_FRAMES : STABLE_FRAMES_TO_START_LIVENESS;
    if (refs.stableFrameCountRef.current >= framesNeeded) {
      livenessTrackerRef.current.reset();
      // These frames were just checked to be frontal and steady, so they ARE the "looking straight" baseline. It used to
      // be taken from the first frames after the "turn your head" prompt: on a slow device people had already started
      // turning, the baseline was off-centre, and the check ran out of time (9-15 s) before asking them to try again.
      refs.steadyFramesRef.current.forEach(landmarks => livenessTrackerRef.current.addSample(landmarks));
      refs.steadyFramesRef.current = [];
      ensureTurnChallenge();
      resetProgress();
      refs.livenessStartRef.current = Date.now();
      refs.livenessFramesRef.current = { total: 0, withFace: 0 };
      telemetryRef.current.recordLivenessAttempt();
      showHint(null, null);
      setPhase("liveness_checking");
    }
  }, [refs, showHint, setLowLight, ensureTurnChallenge, resetProgress, setPhase, telemetryRef, livenessTrackerRef, purpose]);

  // Liveness step; returns whether the preview loop should keep running.
  const handleLiveness = useCallback((result: DetectionWithLandmarks, canvas: HTMLCanvasElement, nativeSize: { width: number; height: number }): boolean => {
    const tracker = livenessTrackerRef.current;
    tracker.addSample(result.landmarks);
    const liveness = tracker.getResult();
    drawDetectionBox(canvas, result.detection.box, nativeSize, liveness.passed ? OVERLAY_COLOR.passed : OVERLAY_COLOR.checking);

    const seen = tracker.getProgress();
    const requiredDirection = turnDirectionRef.current;
    if (requiredDirection && tracker.turnedTheWrongWay) showHint("turn_other_way", wrongWayHint(requiredDirection));
    if (seen.blink !== refs.progressRef.current.blink || seen.turn !== refs.progressRef.current.turn) {
      refs.progressRef.current = seen;
      setLivenessProgress(seen);
    }

    if (liveness.passed) {
      // A punch does not wait for a straight face first: the capture skips the pictures that are not frontal by itself.
      if (!FLOW.poseSettle || purpose === "verify") {
        void captureAndFinish(liveness.score);
        return false; // capture takes over - stop the detection loop
      }
      // The turn that passed liveness usually leaves the face still turned: wait (briefly) for a frontal pose so the
      // capture's frames are not rejected as not_frontal. See lib/faceApi/poseSettle.ts.
      const now = Date.now();
      const settle = refs.poseSettleRef.current;
      if (!settle.isActive) {
        settle.begin(now);
        refs.livenessScoreRef.current = liveness.score;
        showHint("look_straight", LOOK_STRAIGHT_HINT);
      }
      const frontality = computeFrontality(result.landmarks.getLeftEye(), result.landmarks.getRightEye(), result.landmarks.getNose()[3]);
      return continueAfterSettle(settle.update(frontality, now));
    }
    const windowOver = isLivenessWindowOver({
      elapsedMs: Date.now() - refs.livenessStartRef.current, baseMs: LIVENESS_TIMEOUT_MS,
      extendedMs: LIVENESS_EXTENDED_TIMEOUT_MS, totalFrames: refs.livenessFramesRef.current.total,
      faceFrames: refs.livenessFramesRef.current.withFace, turnSeen: seen.turn,
    });
    if (windowOver) {
      telemetryRef.current.recordLivenessTimeout(seen.blink, seen.turn);
      setPhase("liveness_failed");
      return false;
    }
    return true;
  }, [refs, turnDirectionRef, showHint, setLivenessProgress, captureAndFinish, continueAfterSettle, setPhase, telemetryRef, livenessTrackerRef, purpose]);

  const handleFrame = useCallback((result: DetectionWithLandmarks | undefined, canvas: HTMLCanvasElement, video: HTMLVideoElement): boolean => {
    syncCanvasSize(canvas, video);
    const currentPhase = phaseRef.current;
    if (isAutoZoomEnabled() && (currentPhase === "detecting" || currentPhase === "liveness_checking")) {
      applyAutoZoom(video, result, zoomRef);
    }
    if (currentPhase === "liveness_checking") {
      refs.livenessFramesRef.current.total += 1;
      if (result) refs.livenessFramesRef.current.withFace += 1;
    }
    if (!result) {
      refs.stableFrameCountRef.current = 0;
      clearOverlay(canvas);
      if (currentPhase === "liveness_checking" && refs.poseSettleRef.current.isActive) {
        return continueAfterSettle(refs.poseSettleRef.current.noFace(Date.now()));
      }
      return true;
    }
    const nativeSize = { width: video.videoWidth, height: video.videoHeight };
    if (FLOW.luminanceSampling && (currentPhase === "detecting" || currentPhase === "liveness_checking")) {
      refs.frameTickRef.current += 1;
      if (refs.frameTickRef.current % LUMINANCE_SAMPLE_EVERY_N_FRAMES === 1) {
        try {
          if (!refs.sampleCanvasRef.current) refs.sampleCanvasRef.current = document.createElement("canvas");
          refs.lumaRef.current = sampleFaceAndFrameLuminance(video, refs.sampleCanvasRef.current, result.detection.box);
          maybeBoostCamera(refs.lumaRef.current.face);
        } catch { /* video not ready this instant - keep the last reading */ }
      }
    }
    if (currentPhase === "detecting") {
      handleFraming(result, canvas, nativeSize);
      return true;
    }
    if (currentPhase === "liveness_checking") return handleLiveness(result, canvas, nativeSize);
    return true;
  }, [refs, phaseRef, continueAfterSettle, maybeBoostCamera, handleFraming, handleLiveness]);

  // Far mode (farMode.ts): with the Full-detail switch on, a face not found for a second makes the preview look at a
  // bigger copy of the frame until the face is big enough again. Switch off = never on. Returns whether it changed.
  // The far-mode frames stay out of the fps sampling, so the reported rate is the normal preview's.
  const updateFarMode = useCallback((result: DetectionWithLandmarks | undefined, video: HTMLVideoElement, wasFar: boolean): boolean => {
    const faceWidthRatio = result && video.videoWidth > 0 ? result.detection.box.width / video.videoWidth : null;
    const next = nextFarMode(farModeRef.current, {
      isEnabled: isRoiDetectEnabled(), phase: phaseRef.current, faceWidthRatio, now: performance.now(),
    });
    farModeRef.current = next;
    if (next.isOn && !wasFar) telemetryRef.current.recordFlag("far_mode", true);
    return next.isOn !== wasFar;
  }, [phaseRef, telemetryRef]);

  const runDetectionLoop = useCallback(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || video.readyState < 2) {
      rafRef.current = requestAnimationFrame(runDetectionLoop);
      return;
    }
    const isFar = farModeRef.current.isOn;
    faceapi
      .detectSingleFace(video, isFar ? FAR_DETECTOR_OPTIONS : refs.liveOptionsRef.current)
      .withFaceLandmarks()
      .then(result => {
        if (updateFarMode(result, video, isFar)) refs.fpsTimesRef.current = []; // a mode change restarts the fps window
        if (FACE_FLOW_V2 && !isFar) {
          // Detection rate over a sliding window, for diagnostics only.
          const times = refs.fpsTimesRef.current;
          times.push(performance.now());
          if (times.length >= FPS_WINDOW_FRAMES) {
            const fps = ((times.length - 1) * 1000) / (times[times.length - 1] - times[0]);
            telemetryRef.current.recordFps(fps);
            refs.fpsTimesRef.current = [];
          }
        }
        const shouldContinue = handleFrame(result, canvas, video);
        if (shouldContinue) rafRef.current = requestAnimationFrame(runDetectionLoop);
        return undefined;
      })
      .catch(() => { rafRef.current = requestAnimationFrame(runDetectionLoop); });
  }, [handleFrame, updateFarMode, refs, videoRef, canvasRef, rafRef, telemetryRef]);

  return runDetectionLoop;
}
