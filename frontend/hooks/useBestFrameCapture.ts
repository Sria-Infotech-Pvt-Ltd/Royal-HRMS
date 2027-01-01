"use client";

// The capture step of the face capture engine (useFaceLivenessCapture), run once liveness has passed: best-frame
// capture (lib/faceApi/bestFrames.ts), the cross-frame consistency check, the final descriptor check, the optional
// extra signals (new model / passive liveness), then onCaptured. Never calls onCaptured with a capture that didn't
// clear the gate(s) that apply; the phase moves to "quality_failed" instead, same retry shape as "liveness_failed".
import { useCallback, useRef } from "react";
import { isRecognitionReady, loadRecognitionModel } from "@/lib/faceApi/loadModels";
import { isValidDescriptor } from "@/lib/faceApi/descriptor";
import { assessCaptureConsistency, averageDescriptors, selectFailureMessage } from "@/lib/faceApi/qualityGate";
import { captureBestDescriptors, type ScannedFrame } from "@/lib/faceApi/bestFrames";
import { describeFrame, facePosition, scanQualityGatedFrame, type DetectedFace, type FrameScanResult, type RoiCanvases } from "@/lib/faceApi/frameScan";
import { captureQualityScore } from "@/lib/faceApi/captureQuality";
import { computeCaptureExtras, hasExtraModels, prepareExtraModels, type BestFrameFace, type CaptureExtras } from "@/lib/faceApi/onnx/captureExtras";
import { hasSignals, sendCaptureSignals, type CaptureSignals } from "@/lib/faceApi/onnx/sendSignals";
import { LOOK_STRAIGHT_HINT } from "@/lib/faceApi/poseSettle";
import { encodeFaceCrop } from "@/lib/faceApi/faceCrop";
import { shouldSendFaceCrop } from "@/lib/faceApi/serverCheckNotice";
import type { CapturePurpose } from "@/lib/faceApi/telemetry";
import { isPixelGateEnabled, isRoiDetectEnabled, minInterEyePixels } from "@/lib/faceApi/distanceConfig";
import {
  BEST_FRAME_SPARE, CAPTURE_MAX_FRAME_WIDTH, DETECTOR_OPTIONS, MAX_INTRA_CAPTURE_DISTANCE,
  MULTI_FRAME_ATTEMPTS_PER_TARGET_FRAME, MULTI_FRAME_INTERVAL_MS, VERIFY_FRAME_SPARE, VERIFY_MAX_SCANS, VERIFY_MIN_FRAMES,
  VERIFY_TIME_LIMIT_MS, generateCaptureSessionId, sleep, type CaptureContext,
} from "@/lib/faceApi/livenessCaptureConfig";

interface BestFrameCaptureOptions {
  framesToCapture: number;
  normalizeLighting: boolean;
  minDetectionScore: number;
  purpose: CapturePurpose;
}

interface BestFrameCaptureDeps {
  showHint: (code: string | null, text: string | null) => void;
  stopCamera: () => void;
  failOnModels: (err: unknown) => void;
  recordModelsWait: (addedMs: number) => void;
}

const NOT_ENOUGH_FRAMES = "Couldn't get enough clear captures — make sure you're well-lit, centered, and holding still, then try again.";
const NO_CLEAR_FRAME = "Couldn't get a clear capture — make sure you're well-lit, centered, and holding still, then try again.";

export function useBestFrameCapture(context: CaptureContext, options: BestFrameCaptureOptions, deps: BestFrameCaptureDeps) {
  const { videoRef, telemetryRef, sessionRef, captureSessionIdRef, onCapturedRef, setPhase, setErrorMessage } = context;
  const { framesToCapture, normalizeLighting, minDetectionScore, purpose } = options;
  const { showHint, stopCamera, failOnModels, recordModelsWait } = deps;
  // Offscreen canvas for the quality-gated capture (never the visible overlay canvas) - one per hook instance.
  const workingCanvasRef = useRef<HTMLCanvasElement | null>(null);
  // Plan Phase 1B (NEXT_PUBLIC_FACE_ROI_DETECT): the native-resolution frame and the crop cut out of it.
  const roiCanvasesRef = useRef<RoiCanvases | null>(null);

  // One cheap quality-gated scan of the current frame (detector + landmarks + gate, no recognition network). Every
  // judged face feeds the gate-score telemetry that face_clockin_report uses to pick the punch-time detection bar.
  const scanFrame = useCallback(async (): Promise<FrameScanResult> => {
    const video = videoRef.current;
    if (!video) return { frame: null, score: 0, reasons: [], codes: [], gateSample: null, quality: 0, distanceSample: null };
    if (!workingCanvasRef.current) workingCanvasRef.current = document.createElement("canvas");
    if (isRoiDetectEnabled() && !roiCanvasesRef.current) {
      roiCanvasesRef.current = { native: document.createElement("canvas"), crop: document.createElement("canvas") };
    }
    const scanned = await scanQualityGatedFrame(video, workingCanvasRef.current, {
      normalizeLighting, minDetectionScore, maxFrameWidth: CAPTURE_MAX_FRAME_WIDTH, detectorOptions: DETECTOR_OPTIONS,
      minIedPx: minInterEyePixels(purpose), pixelGate: isPixelGateEnabled(),
      ...(isRoiDetectEnabled() && roiCanvasesRef.current ? { roiCanvases: roiCanvasesRef.current } : {}),
    });
    if (scanned.gateSample) telemetryRef.current.recordGateScore(scanned.gateSample.detectionScore, scanned.gateSample.frontality);
    if (scanned.distanceSample) telemetryRef.current.recordDistance(scanned.distanceSample);
    if (scanned.roi) telemetryRef.current.countFlag(scanned.roi === "used" ? "roi_used" : "roi_fallback");
    return scanned;
  }, [normalizeLighting, minDetectionScore, purpose, videoRef, telemetryRef]);

  // The big recognition model normally finishes downloading while the person is turning their head; only if it has
  // not yet do we wait for it here, with a plain notice. False when the wait failed or the session went stale.
  const waitForRecognitionModel = useCallback(async (isStale: () => boolean): Promise<boolean> => {
    if (isRecognitionReady()) return true;
    showHint("recognition_wait", "Almost ready — finishing setup…");
    const waitStartedAt = Date.now();
    try {
      await loadRecognitionModel();
    } catch (err: unknown) {
      if (!isStale()) failOnModels(err);
      return false;
    }
    if (isStale()) return false;
    telemetryRef.current.recordFlag("recognition_wait_ms", Date.now() - waitStartedAt);
    recordModelsWait(Date.now() - waitStartedAt);
    return true;
  }, [showHint, failOnModels, recordModelsWait, telemetryRef]);

  return useCallback(async (livenessScore: number) => {
    // If the modal is closed (stop()) while frames are still being captured, this capture belongs to a
    // dead session: it must never reach onCaptured (which would submit a punch/registration unasked).
    const session = sessionRef.current;
    const isStale = () => sessionRef.current !== session;
    setPhase("capturing_multi");
    if (!await waitForRecognitionModel(isStale)) return;
    // Framing hints are done. A punch starts while the person is still turning back, so it says "look straight" until the
    // first good picture; then (and at registration at once) the stage shows "Hold still".
    if (purpose === "verify") showHint("look_straight", LOOK_STRAIGHT_HINT);
    else showHint(null, null);
    const scanMs: number[] = [];
    const describeMs: number[] = [];

    // The optional extra models (new recognition model, passive liveness - onnx/captureExtras.ts) run on the best-ranked
    // frame, in a worker, beside the descriptors. A punch also sends their result meanwhile, so nothing waits for it at
    // the end. The server may refuse a punch without it, so the model's first download is waited for as well.
    const best: { face: BestFrameFace | null; extras: Promise<CaptureExtras> | null; sent: Promise<boolean> | null } = {
      face: null, extras: null, sent: null,
    };
    // Plan Phase 3 (server face check on): punch captures also send one small picture of the same best frame for the
    // server's own check - but only from someone who has agreed to the notice that describes it (serverCheckNotice.ts).
    // A picture leaves the device only for a finished capture, so with it the signals go at the end, in one request.
    const isCropWanted = purpose === "verify" && shouldSendFaceCrop();
    const startExtras = (face: BestFrameFace): Promise<CaptureExtras> => prepareExtraModels()
      .then(() => computeCaptureExtras(face, code => telemetryRef.current.recordFailure(code)));
    const onBest = (frame: HTMLCanvasElement) => {
      const face = passed.get(frame)?.face;
      if (!face) return;
      best.face = { frame, ...facePosition(face) };
      if (!hasExtraModels()) return;
      best.extras = startExtras(best.face);
      if (purpose !== "verify" || isCropWanted) return;
      const captureSessionId = captureSessionIdRef.current;
      const isAbandoned = () => isStale() || captureSessionIdRef.current !== captureSessionId;
      best.sent = best.extras.then(extras => (isAbandoned() ? false : sendCaptureSignals(captureSessionId, extras)));
    };
    // A capture that fails after its signals went out must not leave them for the next try: that one gets its own id.
    const dropSentSignals = () => {
      if (best.sent) captureSessionIdRef.current = generateCaptureSessionId();
    };
    const passed = new Map<HTMLCanvasElement, { quality: number; face?: DetectedFace }>();
    const usedQualities: number[] = [];
    const scan = async (): Promise<ScannedFrame<HTMLCanvasElement>> => {
      const startedAt = performance.now();
      const scanned = await scanFrame();
      scanMs.push(Math.round(performance.now() - startedAt));
      if (scanned.frame) {
        passed.set(scanned.frame, { quality: scanned.quality, face: scanned.face });
        if (!isStale()) showHint(null, null);
      }
      return scanned;
    };
    const describe = async (frame: HTMLCanvasElement): Promise<number[] | null> => {
      const startedAt = performance.now();
      const found = passed.get(frame);
      const descriptor = found?.face ? await describeFrame(frame, found.face) : null;
      describeMs.push(Math.round(performance.now() - startedAt));
      if (descriptor) usedQualities.push(found?.quality ?? Number.NaN);
      return descriptor;
    };
    const outcome = await captureBestDescriptors<HTMLCanvasElement>(
      { scan, describe, onBest, sleep, isStale },
      {
        framesToCapture, intervalMs: MULTI_FRAME_INTERVAL_MS,
        ...(purpose === "verify"
          ? { maxScans: VERIFY_MAX_SCANS, spare: VERIFY_FRAME_SPARE, timeLimitMs: VERIFY_TIME_LIMIT_MS, minFrames: VERIFY_MIN_FRAMES }
          : { maxScans: framesToCapture * MULTI_FRAME_ATTEMPTS_PER_TARGET_FRAME, spare: BEST_FRAME_SPARE }),
      },
    );
    if (outcome.kind === "stale") return;
    outcome.rejectedCodes.forEach(codes => codes.forEach(code => telemetryRef.current.recordFailure(code)));
    telemetryRef.current.recordFlag("frame_scans", outcome.scans);
    telemetryRef.current.recordStep("frames_done");
    telemetryRef.current.recordFlag("scan_ms", scanMs);
    telemetryRef.current.recordFlag("describe_ms", describeMs);
    telemetryRef.current.recordFlag("tab_hidden", document.visibilityState === "hidden");

    if (outcome.kind === "not_enough") {
      dropSentSignals();
      // The most recent attempt with an identifiable cause wins (see selectFailureMessage) - the generic copy only
      // when no attempt ever pinned down a specific reason (e.g. a face was never detected at all).
      setErrorMessage(selectFailureMessage(outcome.reasonsPerAttempt) ?? (framesToCapture > 1 ? NOT_ENOUGH_FRAMES : NO_CLEAR_FRAME));
      setPhase("quality_failed");
      return;
    }

    const collected = outcome.descriptors;
    const consistency = assessCaptureConsistency(collected, MAX_INTRA_CAPTURE_DISTANCE);
    if (!consistency.passed) {
      dropSentSignals();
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
      dropSentSignals();
      telemetryRef.current.recordFailure("descriptor_invalid");
      telemetryRef.current.finish("error");
      stopCamera();
      setErrorMessage("Face capture didn't produce a valid result. Please try again.");
      setPhase("error");
      return;
    }

    let extras: CaptureExtras = {};
    const extrasStartedAt = Date.now();
    if (best.extras) {
      const slowNotice = setTimeout(() => { if (!isStale()) showHint("recognition_wait", "Almost ready — finishing setup…"); }, 300);
      extras = await best.extras;
      clearTimeout(slowNotice);
      if (isStale()) return;
      showHint(null, null);
      telemetryRef.current.recordFlag("extra_models_wait_ms", Date.now() - extrasStartedAt);
    }
    // The picture goes only in the signals request - never in `extras`, which goes to the callers.
    const faceCrop = best.face && isCropWanted ? encodeFaceCrop(best.face.frame, best.face.box) : null;
    if (isCropWanted && !faceCrop) telemetryRef.current.recordFailure("face_crop_failed");
    const signals: CaptureSignals = faceCrop ? { ...extras, faceCrop } : extras;
    // Punch captures: attach the signals to this capture session on the server (web and voice punches alike).
    if (purpose === "verify" && hasSignals(signals)) {
      const isSent = await (best.sent ?? sendCaptureSignals(captureSessionIdRef.current, signals));
      if (isStale()) return;
      if (!isSent) telemetryRef.current.recordFailure("signals_not_sent");
      if (faceCrop) telemetryRef.current.recordFlag("face_crop_sent", isSent);
    }
    if (best.face && hasExtraModels()) telemetryRef.current.recordFlag("extras_ms", Date.now() - extrasStartedAt);

    telemetryRef.current.finish("captured");
    setPhase("captured");
    onCapturedRef.current(finalDescriptor, livenessScore, captureSessionIdRef.current, {
      frameCount: collected.length,
      variance: consistency.meanPairwiseDistance,
      qualityScore: captureQualityScore(usedQualities),
    }, extras);
  }, [
    framesToCapture, purpose, scanFrame, waitForRecognitionModel, showHint, stopCamera,
    sessionRef, telemetryRef, captureSessionIdRef, onCapturedRef, setPhase, setErrorMessage,
  ]);
}
