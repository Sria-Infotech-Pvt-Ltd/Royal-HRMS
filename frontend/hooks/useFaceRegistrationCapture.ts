"use client";

// Thin wrapper around useFaceLivenessCapture: once a face descriptor is
// captured, submits it for HR approval. All the camera/detection/liveness
// engine lives in useFaceLivenessCapture — this hook only owns the
// submit/submitted/error states layered on top of a successful capture.
import { tr } from "@/lib/i18n/tr";
import { useCallback, useEffect, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useFaceLivenessCapture, type LivenessCapturePhase, type CaptureQualityMeta } from "@/hooks/useFaceLivenessCapture";
import type { CaptureExtras } from "@/lib/faceApi/onnx/captureExtras";
import { isConsentOutdatedError } from "@/lib/faceApi/consentNotice";
import type { FaceRegistrationRequest, FaceRegistrationSubmitPayload } from "@/types/faceRegistration";

// A registered face is a long-lived reference every future clock-in gets
// compared against — worth a few extra seconds up front to get right.
// Punch-time verification (FaceVerificationModal) shares the same
// normalizeLighting: true and the same per-frame quality gate, just with a
// lower framesToCapture (3) so a routine daily clock-in stays quicker than
// enrollment — see useFaceLivenessCapture.ts's docstring on framesToCapture
// for the full reasoning.
const REGISTRATION_FRAMES_TO_CAPTURE = 4;
const REGISTRATION_NORMALIZE_LIGHTING = true;

export type CapturePhase = LivenessCapturePhase | "submitting" | "submitted";

interface UseFaceRegistrationCapture {
  phase:            CapturePhase;
  errorMessage:     string | null;
  submittedRequest: FaceRegistrationRequest | null;
  modelProgress:    number;
  liveHint:         string | null;
  /** True once the preview has been consistently dim - the modal then shows the "raise your brightness" tip. */
  lowLight:         boolean;
  livenessProgress: { blink: boolean; turn: boolean };
  videoRef:         ReturnType<typeof useFaceLivenessCapture>["videoRef"];
  canvasRef:        ReturnType<typeof useFaceLivenessCapture>["canvasRef"];
  /** consentVersion: the version of the notice the person agreed to (useConsentStep), sent with the registration.
   *  No-ops (does not open the camera) if consentAcknowledged is false —
   *  the caller (FaceRegistrationModal) is expected to gate the "Start"
   *  action behind its own consent screen, but this guard exists so the
   *  hook can never submit a capture without consent even if that gating
   *  is ever bypassed by a future caller. */
  start:            (consentAcknowledged: boolean, consentVersion: string) => void;
  retry:            () => void;
  stop:             () => void;
}

interface FaceRegistrationCaptureOptions {
  /** The server refused the registration because the notice shown is out of date: the camera is released and the
   *  caller shows the updated notice again (useConsentStep.requireUpdatedNotice). */
  onConsentOutdated?: () => void;
}

export function useFaceRegistrationCapture(options: FaceRegistrationCaptureOptions = {}): UseFaceRegistrationCapture {
  const [submitPhase, setSubmitPhase]   = useState<"idle" | "submitting" | "submitted" | "error">("idle");
  const [submitError, setSubmitError]   = useState<string | null>(null);
  const [submittedRequest, setSubmittedRequest] = useState<FaceRegistrationRequest | null>(null);
  const stopCaptureRef = useRef<() => void>(() => {});
  // Set once per session by start(consentAcknowledged) below, read only when
  // a capture actually completes (handleCaptured) — by construction that's
  // always after start() already ran, so this is never stale/unset at read time.
  const consentAcknowledgedRef = useRef(false);
  const consentVersionRef = useRef("");
  const onConsentOutdatedRef = useRef(options.onConsentOutdated);
  useEffect(() => { onConsentOutdatedRef.current = options.onConsentOutdated; }, [options.onConsentOutdated]);

  const submit = useCallback(async (payload: FaceRegistrationSubmitPayload) => {
    setSubmitPhase("submitting");
    try {
      const res = await clientApi.post<{ data: FaceRegistrationRequest }>(API.attendance.faceRegistration.submit, payload);
      stopCaptureRef.current();
      setSubmittedRequest(res.data.data);
      setSubmitPhase("submitted");
    } catch (err: unknown) {
      if (isConsentOutdatedError(err)) {
        stopCaptureRef.current();
        setSubmitPhase("idle");
        onConsentOutdatedRef.current?.();
        return;
      }
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data?.message ??
        (err as { message?: string })?.message ??
        tr("Failed to submit registration. Please try again.");
      setSubmitError(msg);
      setSubmitPhase("error");
    }
  }, []);

  const handleCaptured = useCallback(
    (
      descriptor: number[], livenessScore: number, _captureSessionId: string, captureQuality?: CaptureQualityMeta,
      extras?: CaptureExtras,
    ) => {
      void submit({
        face_embedding: descriptor, liveness_passed: true, liveness_score: livenessScore,
        consent_acknowledged: consentAcknowledgedRef.current,
        consent_text_version: consentVersionRef.current,
        capture_frame_count: captureQuality?.frameCount,
        capture_variance: captureQuality?.variance,
        shadow_embedding: extras?.shadowEmbedding,
        shadow_model_version: extras?.shadowModelVersion,
        capture_quality_score: captureQuality?.qualityScore ?? null,
      });
    },
    [submit],
  );

  const capture = useFaceLivenessCapture({
    onCaptured: handleCaptured,
    framesToCapture: REGISTRATION_FRAMES_TO_CAPTURE,
    normalizeLighting: REGISTRATION_NORMALIZE_LIGHTING,
    // Product decision (Dec 2026): registration liveness is the head turn alone, the same as Punch In / Punch Out.
    // The face is then matched at every punch and each registration is approved by HR.
    livenessMode: "turn_only",
    purpose: "register",
  });
  useEffect(() => { stopCaptureRef.current = capture.stop; }, [capture.stop]);

  const start = useCallback((consentAcknowledged: boolean, consentVersion: string) => {
    if (!consentAcknowledged) {
      // Should be unreachable — FaceRegistrationModal only renders the
      // "Start" action after its own consent screen is acknowledged. Logged
      // rather than silently ignored so a future caller that skips the
      // consent screen fails loudly in the console, not just mysteriously
      // never opens the camera.
      console.error("[useFaceRegistrationCapture] start() called without consent acknowledged — refusing to open the camera.");
      return;
    }
    consentAcknowledgedRef.current = true;
    consentVersionRef.current = consentVersion;
    setSubmitPhase("idle");
    setSubmitError(null);
    setSubmittedRequest(null);
    capture.start();
  }, [capture]);

  const retry = useCallback(() => {
    setSubmitError(null);
    // A failed submission still has the camera live — same "full restart"
    // rule useFaceLivenessCapture's own retry uses for a hard camera error.
    if (submitPhase === "error") {
      setSubmitPhase("idle");
      capture.start();
      return;
    }
    capture.retry();
  }, [capture, submitPhase]);

  const stop = useCallback(() => {
    capture.stop();
    setSubmitPhase("idle");
    setSubmitError(null);
    setSubmittedRequest(null);
  }, [capture]);

  const phase: CapturePhase = submitPhase === "idle" ? capture.phase : submitPhase;
  const errorMessage = submitPhase === "error" ? submitError : capture.errorMessage;

  return {
    phase, errorMessage, submittedRequest, modelProgress: capture.modelProgress,
    liveHint: capture.liveHint, lowLight: capture.lowLight, livenessProgress: capture.livenessProgress,
    videoRef: capture.videoRef, canvasRef: capture.canvasRef,
    start, retry, stop,
  };
}
