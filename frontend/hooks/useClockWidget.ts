"use client";

import { tr } from "@/lib/i18n/tr";
import { useState, useEffect, useCallback, useMemo } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useElapsedSeconds, useRefetchWhileActive } from "@/hooks/useElapsedSeconds";
import clientApi from "@/lib/clientApi";
import { useToast } from "@/components/ToastProvider";
import { API } from "@/lib/api/endpoints";
import { useFaceVerificationStatus } from "@/hooks/useFaceVerificationStatus";
import { faceGateFor } from "@/lib/faceApi/punchGate";
import { acquirePunchPosition, isGeoPermissionDenied } from "@/lib/geolocation";
import {
  formatLockoutCountdown, loadLockoutUntil, lockoutUntilFromError, saveLockoutUntil, secondsRemaining,
} from "@/lib/faceApi/lockout";
import type { TodaySession, AttendanceMode, PunchLocation } from "@/types/attendance";

// `data` carries the lockout payload ({ blocked, retry_after_seconds }) on a face-verification lockout 403.
type NormalisedError = { message?: string; data?: unknown };

// Modes the server checks a location for: an office punch against the branch, a WFH punch against the approved request's saved
// point. A WFH punch sent without coordinates is refused ("Your location is required..."), so both must capture one.
const LOCATION_CHECKED_MODES: ReadonlyArray<AttendanceMode> = ["office", "wfh"];

function parseBrowser(): string {
  if (typeof navigator === "undefined") return "Unknown";
  const ua = navigator.userAgent;
  if (ua.includes("Edg"))     return "Edge";
  if (ua.includes("Chrome"))  return "Chrome";
  if (ua.includes("Firefox")) return "Firefox";
  if (ua.includes("Safari"))  return "Safari";
  if (ua.includes("Opera"))   return "Opera";
  return "Unknown";
}

function parseOS(): string {
  if (typeof navigator === "undefined") return "Unknown";
  const ua = navigator.userAgent;
  if (ua.includes("Windows NT 10")) return "Windows 11/10";
  if (ua.includes("Windows"))       return "Windows";
  if (ua.includes("Mac OS X"))      return "macOS";
  if (ua.includes("Android"))       return "Android";
  if (ua.includes("iPhone"))        return "iOS";
  if (ua.includes("Linux"))         return "Linux";
  return "Unknown";
}

export function useClockWidget() {
  const { showToast } = useToast();
  const { data: todayData, loading: fetchLoading, refetch } = useFetch<TodaySession>(API.attendance.today);
  // The server decides everything about Face ID (mode, this person's state, the instruction, the fallback), so this
  // hook never writes its own wording. The org toggle is the single source of truth: when it is off nobody is asked
  // to verify; when it is on, an employee with an approved Face ID must verify, and everyone else is stopped with the
  // server's instruction unless the audited fallback currently allows an office punch without one.
  const { isMandatory, requiresFaceToPunch, fallbackActive, message: faceMessage } = useFaceVerificationStatus();
  const { faceVerificationRequired, faceRegistrationMissing } = faceGateFor({ isMandatory, requiresFaceToPunch, fallbackActive });
  // The server's figures as last received (page load, a punch, or a refresh); `session` below adds the real time passed since.
  const [serverSession, setSession] = useState<TodaySession | null>(null);
  const [isPunching, setIsPunching] = useState(false);
  const [isLocating, setIsLocating] = useState(false);
  // Face-verification lockout (too many failed attempts): epoch ms the lock ends, plus a 1 s ticker
  // that only runs while locked. Restored from sessionStorage after mount (never during SSR/hydration).
  const [lockoutUntil, setLockoutUntil] = useState<number | null>(null);
  const [lockoutNow, setLockoutNow] = useState(() => Date.now());

  useEffect(() => {
    if (todayData) setSession(todayData);
  }, [todayData]);

  useEffect(() => {
    const stored = loadLockoutUntil();
    if (stored) { setLockoutUntil(stored); setLockoutNow(Date.now()); }
  }, []);

  useEffect(() => {
    if (!lockoutUntil) return;
    const id = setInterval(() => {
      const now = Date.now();
      setLockoutNow(now);
      if (now >= lockoutUntil) {
        setLockoutUntil(null);
        saveLockoutUntil(null);
      }
    }, 1000);
    return () => clearInterval(id);
  }, [lockoutUntil]);

  const lockoutSecondsRemaining = secondsRemaining(lockoutUntil, lockoutNow);
  const isLockedOut = lockoutSecondsRemaining > 0;

  useEffect(() => {
    function handleAttendanceUpdate() { refetch(); }
    window.addEventListener("attendance:updated", handleAttendanceUpdate);
    return () => window.removeEventListener("attendance:updated", handleAttendanceUpdate);
  }, [refetch]);

  const isClockedIn = serverSession?.is_clocked_in ?? false;
  // The timer shows the server's seconds plus the real time passed since they arrived, not a count of ticks: a hidden tab's timer is
  // slowed by the browser and a counter would fall behind. Back on the tab, or every few minutes, the server's figure is re-read.
  const elapsedSinceSync = useElapsedSeconds(serverSession, isClockedIn);
  useRefetchWhileActive(refetch, isClockedIn);
  const session = useMemo<TodaySession | null>(() => {
    if (!serverSession || !isClockedIn || elapsedSinceSync === 0) return serverSession;
    return {
      ...serverSession,
      session_seconds: serverSession.session_seconds + elapsedSinceSync,
      total_seconds: serverSession.total_seconds + elapsedSinceSync,
    };
  }, [serverSession, isClockedIn, elapsedSinceSync]);

  // Fetches GPS and validates it against the employee's geofence via a read-only backend check. When a face is
  // required, usePunchFlow runs this IN PARALLEL with the face modal (the camera opens at once) and the punch waits
  // for its verdict, so the geofence still gates every punch; otherwise it runs before the punch. The server re-checks
  // the geofence authoritatively on the punch itself, before the face check. Office and WFH punches carry a location
  // check; the other modes have no geofence and pass through with no location captured.
  const prepareLocation = useCallback(
    async (attendanceMode: AttendanceMode): Promise<{ ok: boolean; location: PunchLocation | null }> => {
      if (!LOCATION_CHECKED_MODES.includes(attendanceMode)) return { ok: true, location: null };

      if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
        showToast(tr("Your browser does not support location access."), "error");
        return { ok: false, location: null };
      }

      setIsLocating(true);
      let location: PunchLocation;
      try {
        // Fast path (recent / network fix) first, a fresh high-accuracy lock only when needed - see lib/geolocation.ts.
        const pos = await acquirePunchPosition(navigator.geolocation);
        location = { latitude: pos.coords.latitude, longitude: pos.coords.longitude, accuracy: pos.coords.accuracy };
      } catch (geoErr: unknown) {
        const isPermissionDenied = isGeoPermissionDenied(geoErr);
        showToast(
          isPermissionDenied
            ? (attendanceMode === "wfh"
              ? tr("Location access is required for work-from-home punch in/out. Please allow location in your browser settings.")
              : tr("Location access is required for office punch in/out. Please allow location in your browser settings."))
            : tr("Unable to determine your location. Please check your device's location settings and try again."),
          "error"
        );
        setIsLocating(false);
        return { ok: false, location: null };
      }

      try {
        await clientApi.post(API.attendance.geofenceCheck, {
          attendance_mode: attendanceMode,
          latitude:  location.latitude,
          longitude: location.longitude,
          accuracy:  location.accuracy,
        });
      } catch (err: unknown) {
        const e = err as NormalisedError;
        showToast(e?.message ?? tr("You are outside the allowed location for this branch."), "error");
        setIsLocating(false);
        return { ok: false, location: null };
      }

      setIsLocating(false);
      return { ok: true, location };
    },
    [showToast]
  );

  // Call BEFORE fetching GPS or opening the camera. When Face ID is mandatory and this employee has no approved
  // Face ID (not registered, pending or rejected) and no fallback applies, they are stopped here with the server's
  // own instruction - the camera never opens and no location is requested. Returns true when it is fine to go on.
  const ensureFaceReady = useCallback((): boolean => {
    if (faceRegistrationMissing) {
      showToast(
        faceMessage || tr("Please register your Face ID first (Profile > Register My Face), then come back to punch in."),
        "error",
      );
      return false;
    }
    if (isLockedOut) {
      showToast(
        tr("Too many failed face verification attempts. Please wait {time} before trying again.", { time: formatLockoutCountdown(lockoutSecondsRemaining) }),
        "error",
      );
      return false;
    }
    return true;
  }, [faceRegistrationMissing, faceMessage, isLockedOut, lockoutSecondsRemaining, showToast]);

  const punch = useCallback(
    async (
      punchType: "IN" | "OUT",
      attendanceMode: AttendanceMode = "office",
      location: PunchLocation | null = null,
      faceEmbedding?: number[],
      livenessScore?: number,
      captureSessionId?: string,
    ): Promise<boolean> => {
      if (!ensureFaceReady()) return false;

      setIsPunching(true);
      try {
        const res = await clientApi.post(API.attendance.punch, {
          punch_type:      punchType,
          attendance_mode: attendanceMode,
          source:          "web",
          latitude:  location?.latitude  ?? null,
          longitude: location?.longitude ?? null,
          accuracy:  location?.accuracy  ?? null,
          device_time:      new Date().toISOString(),
          browser:          parseBrowser(),
          operating_system: parseOS(),
          face_embedding:      faceEmbedding ?? null,
          // Only meaningful alongside face_embedding — see
          // FaceVerificationService.verify_for_punch's anti-replay check.
          liveness_passed:     faceEmbedding ? true : null,
          liveness_score:      livenessScore ?? null,
          capture_session_id:  captureSessionId ?? "",
        });
        const envelope = res.data as { message?: string; data?: TodaySession };
        if (envelope.data) setSession(envelope.data);
        showToast(
          envelope.message ?? (punchType === "IN" ? tr("Punched in successfully.") : tr("Punched out successfully.")),
          "success"
        );
        return true;
      } catch (err: unknown) {
        const e = err as NormalisedError;
        // A face-verification lockout carries how long to wait: start the countdown (button disabled,
        // "Please wait mm:ss") instead of letting the employee keep retrying into the same refusal.
        const until = lockoutUntilFromError(e?.data);
        if (until) {
          setLockoutUntil(until);
          setLockoutNow(Date.now());
          saveLockoutUntil(until);
        }
        showToast(e?.message ?? tr("Punch failed. Please try again."), "error");
        return false;
      } finally {
        setIsPunching(false);
      }
    },
    [showToast, ensureFaceReady]
  );

  return {
    session, isLoading: fetchLoading && !session, isPunching, isLocating,
    faceVerificationRequired, faceRegistrationMissing, faceFallbackActive: fallbackActive, prepareLocation, punch,
    ensureFaceReady, isLockedOut, lockoutSecondsRemaining,
  };
}
