import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { VoiceParseResult, VoiceProposal } from "@/types/voice";
import { voiceLockoutNotice } from "@/lib/voiceLockout";
import { acquirePunchPosition, isGeoPermissionDenied } from "@/lib/geolocation";
import { READING_MS_PER_WORD, MIN_READING_TIME_MS, LOCATION_UNSUPPORTED_MESSAGE, LOCATION_PERMISSION_DENIED_MESSAGE, LOCATION_UNAVAILABLE_MESSAGE } from "./useVoiceCommand.constants";
import type { VoiceParseOutcome, VoiceParseExtra, LocationResult, FaceProofPendingResult } from "./useVoiceCommand.types";

export function estimateReadingTimeMs(displayedText: string): number {
  const wordCount = displayedText.trim().split(/\s+/).filter(Boolean).length;
  return Math.max(MIN_READING_TIME_MS, wordCount * READING_MS_PER_WORD);
}

export function isAwaitingFaceProof(result: unknown): boolean {
  return (
    typeof result === "object" && result !== null && "awaiting_face_proof" in result &&
    (result as FaceProofPendingResult).awaiting_face_proof === true
  );
}

// One round trip to /voice/parse/ — used for the original submission and,
// when needed, a silent resubmit of the SAME transcript with `extra` fields
// attached (a geofence retry's coordinates, or a face-proof turn's captured
// descriptor).
//
// Per-call timeout override, not clientApi's global 15000ms default: this
// endpoint's backend pipeline can fall through to sarvam-105b's chat
// completion on a genuine no-match, which is a reasoning model that
// measured (2026-08-17) up to ~17s on its "reasoning path" for a single
// short classification — backend/apps/voice_commands/sarvam_client.py's
// _CHAT_TIMEOUT_SECONDS was raised to 20s to tolerate that. clientApi's
// 15s default would then cut the frontend off before the backend's own
// (longer, intentional) budget expires, surfacing as a client-side
// "timeout of 15000ms exceeded" even though the backend was still working
// and would have answered correctly. 25s matches that 20s backend budget
// with margin, not guessed.
export async function postVoiceParse(transcript: string, lang: string, extra?: VoiceParseExtra): Promise<VoiceParseOutcome> {
  const res = await clientApi.post(API.voice.parse, { transcript, lang, ...(extra ?? {}) }, { timeout: 25000 });
  const envelope = res.data as { message?: string; data?: VoiceParseResult };
  const data = envelope.data;
  return {
    intent: data?.intent ?? "",
    message: envelope.message ?? data?.message ?? "Command processed.",
    speechMessage: data?.speech_message ?? null,
    conversational: !!data?.conversational,
    awaitingInput: !!data?.awaiting_input,
    success: data?.success ?? true,
    result: data?.result,
    language: data?.language === "hi" ? "hi" : "en",
    isClarification: !!data?.is_clarification,
    proposal: toProposal(data?.proposal),
  };
}

/** Only a well-formed proposal is shown (the Confirm button must always refer to a real server-side proposal). */
export function toProposal(raw: unknown): VoiceProposal | null {
  if (!raw || typeof raw !== "object") return null;
  const { id, tool, summary } = raw as Record<string, unknown>;
  if (typeof id !== "string" || !id || typeof tool !== "string" || typeof summary !== "string" || !summary) return null;
  return { id, tool, summary };
}

// Decision A: while a valid local face lockout is active, a face-proof turn must NOT open the camera. The server has
// already asked for a face capture (it keeps no pre-check), so this turns that response into a plain, terminal
// "Face check locked" answer instead: no awaiting_input, no awaiting_face_proof, nothing for the modal to open on.
// `blocked`/`retry_after_seconds` are kept on `result`. Any other response is returned untouched, and once the
// countdown (lockoutSeconds) reaches 0 the normal face-proof flow is back. The server stays the authority.
export function applyFaceLockoutGuard(outcome: VoiceParseOutcome, lockoutSeconds: number): VoiceParseOutcome {
  if (lockoutSeconds <= 0 || !outcome.awaitingInput || !isAwaitingFaceProof(outcome.result)) return outcome;
  return {
    ...outcome,
    message: voiceLockoutNotice(lockoutSeconds),
    speechMessage: null,
    awaitingInput: false,
    success: false,
    result: { blocked: true, retry_after_seconds: lockoutSeconds },
    language: "en",
  };
}

// Same position reading the punch buttons use (lib/geolocation.ts: a recent fix first, a fresh precise lock only when
// needed), with the same error strings - this is the one-time retry prompted by a geofencing rejection, not a
// proactive background capture.
export async function captureLocationOrErrorMessage(): Promise<LocationResult> {
  if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
    return { errorMessage: LOCATION_UNSUPPORTED_MESSAGE };
  }
  try {
    const pos = await acquirePunchPosition(navigator.geolocation);
    return { latitude: pos.coords.latitude, longitude: pos.coords.longitude };
  } catch (geoErr: unknown) {
    return { errorMessage: isGeoPermissionDenied(geoErr) ? LOCATION_PERMISSION_DENIED_MESSAGE : LOCATION_UNAVAILABLE_MESSAGE };
  }
}

export function getSpeechRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  return window.SpeechRecognition ?? window.webkitSpeechRecognition ?? null;
}
