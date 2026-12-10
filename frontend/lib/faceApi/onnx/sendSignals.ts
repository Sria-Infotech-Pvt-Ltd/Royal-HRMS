// Attaches the optional extra signals of a punch capture to its capture session on the server (backend
// services_face_signals), right before the face is handed back. The server reads them once, inside the face check of
// the punch with the same capture_session_id - so the web punch buttons and the voice punch are covered alike.
// Best effort: a failure is reported for diagnostics and the punch goes ahead; the server decides what a missing
// signal means (only something it was told to enforce can refuse the punch).
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { CaptureExtras } from "@/lib/faceApi/onnx/captureExtras";

/** What is sent: the extra-model signals plus, with the server face check on, the face picture (plan Phase 3). The
 *  picture is deliberately NOT part of CaptureExtras, which is handed back to the punch / registration callers. */
export interface CaptureSignals extends CaptureExtras {
  faceCrop?: string;
}

export const SEND_SIGNALS_TIMEOUT_MS = 4000;

export function hasSignals(extras: CaptureSignals): boolean {
  return extras.passiveLivenessScore !== undefined || extras.shadowEmbedding !== undefined || !!extras.faceCrop;
}

export async function sendCaptureSignals(captureSessionId: string, extras: CaptureSignals): Promise<boolean> {
  if (!hasSignals(extras)) return true;
  const body = {
    capture_session_id: captureSessionId,
    passive_liveness_score: extras.passiveLivenessScore ?? null,
    passive_liveness_model: extras.passiveLivenessModel ?? "",
    shadow_embedding: extras.shadowEmbedding ?? null,
    shadow_model_version: extras.shadowModelVersion ?? "",
    ...(extras.faceCrop ? { face_crop: extras.faceCrop } : {}),
  };
  try {
    await Promise.race([
      clientApi.post(API.attendance.faceCaptureSignals, body),
      new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), SEND_SIGNALS_TIMEOUT_MS)),
    ]);
    return true;
  } catch {
    return false;
  }
}
