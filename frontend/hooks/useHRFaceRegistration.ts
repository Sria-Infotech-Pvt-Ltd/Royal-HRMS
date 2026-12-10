"use client";

// Data/mutation hooks behind the HR "Face ID Registrations" page
// (app/dashboard/face-id-registrations) — keeps the page and its capture
// modal free of direct API calls, per project convention.
import { useCallback, useEffect, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { useFaceLivenessCapture, type LivenessCapturePhase, type CaptureQualityMeta } from "@/hooks/useFaceLivenessCapture";
import type { CaptureExtras } from "@/lib/faceApi/onnx/captureExtras";
import { isConsentOutdatedError } from "@/lib/faceApi/consentNotice";
import { readRosterCounts } from "@/lib/faceRegistrationStatus";
import type {
  FaceRosterFilter,
  FaceRegistrationEmployee,
  FaceRegistrationHRRegisterPayload,
  FaceRegistrationRequest,
  PaginatedFaceRegistrationEmployees,
} from "@/types/faceRegistration";

// Same reasoning as useFaceRegistrationCapture.ts's own constants — an
// HR-captured face is just as much a permanent verification reference as a
// self-submitted one, so it gets the same stricter capture bar.
const REGISTRATION_FRAMES_TO_CAPTURE = 4;
const REGISTRATION_NORMALIZE_LIGHTING = true;

/** Org-wide employee picker, one page at a time, with each person's Face ID state and overall counts — re-fetches as `search`, `page` or the filter changes. */
export function useFaceRegistrationEmployeePicker(search: string, page = 1, faceFilter: FaceRosterFilter = "") {
  const { data, loading, error, refetch } = useFetch<PaginatedFaceRegistrationEmployees>(
    API.attendance.faceRegistration.employees(search, page, faceFilter)
  );
  const employees: FaceRegistrationEmployee[] = data?.results ?? [];
  return {
    employees, loading, error, refetch, counts: readRosterCounts(data?.counts),
    total: data?.count ?? 0, totalPages: data?.total_pages ?? 1, pageSize: data?.page_size ?? employees.length, page: data?.page ?? page,
  };
}

/** A specific employee's current face-registration status (none/pending/approved/rejected). */
export function useEmployeeFaceStatus(employeeUuid: string | null) {
  const { data, loading, error, refetch } = useFetch<Partial<FaceRegistrationRequest>>(
    employeeUuid ? API.attendance.faceRegistration.employeeStatus(employeeUuid) : null
  );
  return { status: data, loading, error, refetch };
}

export type HRCapturePhase = LivenessCapturePhase | "submitting" | "submitted";

interface UseHRFaceCapture {
  phase:             HRCapturePhase;
  errorMessage:      string | null;
  registeredRequest: FaceRegistrationRequest | null;
  modelProgress:     number;
  liveHint:          string | null;
  /** True once the preview has been consistently dim - the modal then shows the "raise your brightness" tip. */
  lowLight:          boolean;
  livenessProgress:  { blink: boolean; turn: boolean };
  videoRef:          ReturnType<typeof useFaceLivenessCapture>["videoRef"];
  canvasRef:         ReturnType<typeof useFaceLivenessCapture>["canvasRef"];
  /** No-op (does not open the camera) if consentAcknowledged is false — see
   *  useFaceRegistrationCapture's identical guard for the reasoning. consentVersion: the notice HR was shown. */
  start:             (consentAcknowledged: boolean, consentVersion: string) => void;
  retry:             () => void;
  stop:              () => void;
}

/**
 * Captures a face for a specific employee (HR sitting with them in person)
 * and registers it — auto-approved, since HR directly witnessed the capture.
 * Same submitting/submitted/error-layered-on-capture shape as
 * useFaceRegistrationCapture.ts, just posting to a different endpoint with
 * a target employee_uuid instead of the caller's own identity.
 */
export function useHRFaceCapture(employeeUuid: string | null, onConsentOutdated?: () => void): UseHRFaceCapture {
  const [submitPhase, setSubmitPhase] = useState<"idle" | "submitting" | "submitted" | "error">("idle");
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [registeredRequest, setRegisteredRequest] = useState<FaceRegistrationRequest | null>(null);
  const stopCaptureRef = useRef<() => void>(() => {});
  const consentAcknowledgedRef = useRef(false);
  const consentVersionRef = useRef("");
  // The server refused because the notice HR was shown is out of date: release the camera, show the new notice.
  const onConsentOutdatedRef = useRef(onConsentOutdated);
  useEffect(() => { onConsentOutdatedRef.current = onConsentOutdated; }, [onConsentOutdated]);

  const submit = useCallback(async (
    descriptor: number[], livenessScore: number, captureQuality?: CaptureQualityMeta, extras?: CaptureExtras,
  ) => {
    if (!employeeUuid) return;
    setSubmitPhase("submitting");
    try {
      const payload: FaceRegistrationHRRegisterPayload = {
        employee_uuid:        employeeUuid,
        face_embedding:       descriptor,
        liveness_passed:      true,
        liveness_score:       livenessScore,
        consent_acknowledged: consentAcknowledgedRef.current,
        consent_text_version: consentVersionRef.current,
        capture_frame_count:  captureQuality?.frameCount,
        capture_variance:     captureQuality?.variance,
        shadow_embedding:     extras?.shadowEmbedding,
        shadow_model_version: extras?.shadowModelVersion,
        capture_quality_score: captureQuality?.qualityScore ?? null,
      };
      const res = await clientApi.post<{ data: FaceRegistrationRequest }>(API.attendance.faceRegistration.register, payload);
      stopCaptureRef.current();
      setRegisteredRequest(res.data.data);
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
        "Failed to register face ID. Please try again.";
      setSubmitError(msg);
      setSubmitPhase("error");
    }
  }, [employeeUuid]);

  const handleCaptured = useCallback(
    (
      descriptor: number[], livenessScore: number, _captureSessionId: string, captureQuality?: CaptureQualityMeta,
      extras?: CaptureExtras,
    ) => {
      void submit(descriptor, livenessScore, captureQuality, extras);
    },
    [submit],
  );

  const capture = useFaceLivenessCapture({
    onCaptured: handleCaptured,
    framesToCapture: REGISTRATION_FRAMES_TO_CAPTURE,
    normalizeLighting: REGISTRATION_NORMALIZE_LIGHTING,
    // Product decision (Dec 2026): registration liveness is the head turn alone, as at punch time. HR is present
    // and approves the registration.
    livenessMode: "turn_only",
    purpose: "register",
  });
  useEffect(() => { stopCaptureRef.current = capture.stop; }, [capture.stop]);

  const start = useCallback((consentAcknowledged: boolean, consentVersion: string) => {
    if (!consentAcknowledged) {
      console.error("[useHRFaceCapture] start() called without consent acknowledged — refusing to open the camera.");
      return;
    }
    consentAcknowledgedRef.current = true;
    consentVersionRef.current = consentVersion;
    setSubmitPhase("idle");
    setSubmitError(null);
    setRegisteredRequest(null);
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
    setRegisteredRequest(null);
  }, [capture]);

  const phase: HRCapturePhase = submitPhase === "idle" ? capture.phase : submitPhase;
  const errorMessage = submitPhase === "error" ? submitError : capture.errorMessage;

  return {
    phase, errorMessage, registeredRequest, modelProgress: capture.modelProgress,
    liveHint: capture.liveHint, lowLight: capture.lowLight, livenessProgress: capture.livenessProgress,
    videoRef: capture.videoRef, canvasRef: capture.canvasRef,
    start, retry, stop,
  };
}
