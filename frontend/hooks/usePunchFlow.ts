"use client";

// The Punch In / Punch Out sequence, shared by every punch button (the dashboard ClockInButton and the My Attendance
// ClockWidget) so the order and the guards live in ONE place.
//
//   1. ensureFaceReady(): not registered / pending / rejected / locked out -> the server's instruction; no location
//      request and no camera.
//   2. Face required: the face modal (and its camera prompt) opens AT ONCE and the GPS + geofence check runs alongside
//      it instead of in front of it. The punch still cannot happen until the geofence passes: a refusal closes the
//      modal (prepareLocation shows the reason), and a captured face waits for the same verdict before punching.
//   3. No face required (Face ID off, exempt seat, audited fallback): location check, then the punch.
//
// Every attempt has an id: closing the modal, or starting a new attempt, makes the older attempt's late results
// (a geofence verdict, a captured face) do nothing - no stray punch, no modal re-opened. The server re-checks the
// geofence and the face itself, in that order, so nothing here is a security boundary - it is the experience.
import { useCallback, useRef, useState } from "react";
import { useClockWidget } from "@/hooks/useClockWidget";
import type { AttendanceMode, PunchLocation } from "@/types/attendance";

type LocationVerdict = { ok: boolean; location: PunchLocation | null };

interface UsePunchFlowOptions {
  mode: AttendanceMode;
  /** Called after a punch succeeds, e.g. to refresh sibling widgets reading the same data. */
  onPunchSuccess?: () => void;
}

export interface FaceModalBinding {
  isOpen: boolean;
  onCaptured: (embedding: number[], livenessScore: number, captureSessionId: string) => void;
  onClose: () => void;
}

export function usePunchFlow({ mode, onPunchSuccess }: UsePunchFlowOptions) {
  const clock = useClockWidget();
  const { session, isLoading, isPunching, isLocating, isLockedOut, faceVerificationRequired, prepareLocation, punch, ensureFaceReady } = clock;
  const [isFaceModalOpen, setFaceModalOpen] = useState(false);
  const attemptRef = useRef(0);
  const locationCheckRef = useRef<Promise<LocationVerdict> | null>(null);

  const isClockedIn = session?.is_clocked_in ?? false;
  // Busy while anything of an attempt is in flight, so a second click can never start a second, independent attempt.
  const isBusy = isLoading || isPunching || isLocating || isLockedOut || isFaceModalOpen;
  const punchType: "IN" | "OUT" = isClockedIn ? "OUT" : "IN";

  const closeFaceModal = useCallback(() => {
    attemptRef.current += 1; // anything still pending for the closed attempt is now ignored
    locationCheckRef.current = null;
    setFaceModalOpen(false);
  }, []);

  const handlePunch = useCallback(async () => {
    if (isBusy || !ensureFaceReady()) return;
    const attempt = ++attemptRef.current;
    if (faceVerificationRequired) {
      const check = prepareLocation(mode);
      locationCheckRef.current = check;
      setFaceModalOpen(true);
      const verdict = await check;
      if (!verdict.ok && attemptRef.current === attempt) closeFaceModal();
      return;
    }
    const verdict = await prepareLocation(mode);
    if (!verdict.ok || attemptRef.current !== attempt) return;
    if (await punch(punchType, mode, verdict.location)) onPunchSuccess?.();
  }, [isBusy, ensureFaceReady, faceVerificationRequired, prepareLocation, mode, closeFaceModal, punch, punchType, onPunchSuccess]);

  const handleFaceCaptured = useCallback(async (embedding: number[], livenessScore: number, captureSessionId: string) => {
    const attempt = attemptRef.current;
    const check = locationCheckRef.current;
    locationCheckRef.current = null;
    setFaceModalOpen(false);
    if (!check) return; // the attempt was closed before the face arrived
    // The geofence check started when the camera opened - wait for its verdict (usually already in).
    const verdict = await check;
    if (!verdict.ok || attemptRef.current !== attempt) return;
    if (await punch(punchType, mode, verdict.location, embedding, livenessScore, captureSessionId)) onPunchSuccess?.();
  }, [punch, punchType, mode, onPunchSuccess]);

  const faceModal: FaceModalBinding = { isOpen: isFaceModalOpen, onCaptured: handleFaceCaptured, onClose: closeFaceModal };

  return { ...clock, isClockedIn, isBusy, handlePunch, faceModal };
}
