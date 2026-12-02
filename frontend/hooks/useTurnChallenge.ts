"use client";

// The directed head-turn challenge for one capture hook (Punch In / Punch Out only): asks the server for this capture
// session's direction, applies it to the liveness tracker, and makes sure a direction is in place by the time the
// liveness step starts. Kept out of useFaceLivenessCapture so that hook stays about the capture flow itself.
import { useCallback, useRef, useState, type RefObject } from "react";
import type { LivenessTracker, TurnDirection } from "@/lib/faceApi/liveness";
import type { CaptureTelemetry } from "@/lib/faceApi/telemetry";
import { randomDirection, requestTurnChallenge } from "@/lib/faceApi/turnChallenge";

export function useTurnChallenge(
  isEnabled: boolean, tracker: RefObject<LivenessTracker>, telemetry: RefObject<CaptureTelemetry>,
) {
  const [direction, setDirection] = useState<TurnDirection | null>(null);
  const directionRef = useRef<TurnDirection | null>(null);
  const requestIdRef = useRef(0);

  const apply = useCallback((next: TurnDirection, source: string) => {
    directionRef.current = next;
    setDirection(next);
    tracker.current.setRequiredDirection(next);
    telemetry.current.recordFlag("turn_challenge", source);
  }, [tracker, telemetry]);

  /** A new direction for this capture session (start, and every retry). A late answer for an older request is ignored. */
  const request = useCallback((captureSessionId: string) => {
    if (!isEnabled) return;
    const requestId = ++requestIdRef.current;
    directionRef.current = null;
    setDirection(null);
    void requestTurnChallenge(captureSessionId).then(challenge => {
      if (requestId !== requestIdRef.current || directionRef.current) return;
      apply(challenge.direction, challenge.fromServer ? "server" : "local");
    });
  }, [isEnabled, apply]);

  /** Called as the liveness step starts: if the server has not answered yet, pick a direction now (never no direction). */
  const ensure = useCallback(() => {
    if (isEnabled && !directionRef.current) apply(randomDirection(), "local_late");
  }, [isEnabled, apply]);

  const cancel = useCallback(() => {
    requestIdRef.current += 1;
    directionRef.current = null;
    setDirection(null);
  }, []);

  return { direction, directionRef, request, ensure, cancel };
}
