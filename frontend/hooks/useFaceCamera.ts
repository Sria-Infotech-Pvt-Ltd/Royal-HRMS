"use client";

// The camera part of the face capture engine (useFaceLivenessCapture): open it for a session, keep the screen awake,
// nudge the camera's own brightness in a dim room, and release everything again - including putting the camera's
// brightness back, since some drivers keep the setting after the page closes.
import { useCallback, useRef } from "react";
import { openFaceCamera, prepareCameraBoost, type CameraBoostState } from "@/lib/faceApi/camera";
import { isHdCameraEnabled } from "@/lib/faceApi/distanceConfig";
import { nextBoostValue } from "@/lib/faceApi/cameraBoost";
import { FACE_FLOW_V2 } from "@/lib/faceApi/flowConfig";
import { CAMERA_BOOST_INTERVAL_MS, FLOW, type CaptureContext } from "@/lib/faceApi/livenessCaptureConfig";

interface WakeLockSentinelLike { release: () => Promise<void> }

const CAMERA_ERROR_MESSAGE = "Could not access the camera. Please check it isn't in use by another app.";

export function useFaceCamera(context: CaptureContext) {
  const { videoRef, rafRef, telemetryRef, setPhase, setErrorMessage } = context;
  const streamRef   = useRef<MediaStream | null>(null);
  const wakeLockRef = useRef<WakeLockSentinelLike | null>(null);
  const boostRef    = useRef<CameraBoostState | null>(null);

  const stopCamera = useCallback(() => {
    if (rafRef.current !== null) { cancelAnimationFrame(rafRef.current); rafRef.current = null; }
    const tracks = streamRef.current?.getTracks() ?? [];
    streamRef.current = null;
    const boost = boostRef.current;
    boostRef.current = null;
    if (boost && boost.value !== boost.original) {
      // Put the camera's own brightness back first - some drivers keep the setting after the page
      // closes. The timeout guarantees the camera is released even if the restore never settles.
      const release = () => tracks.forEach(track => track.stop());
      void boost.track
        .applyConstraints({ advanced: [{ [boost.control]: boost.original } as unknown as MediaTrackConstraintSet] })
        .catch(() => undefined)
        .finally(release);
      window.setTimeout(release, 500);
    } else {
      tracks.forEach(track => track.stop());
    }
    void wakeLockRef.current?.release().catch(() => undefined);
    wakeLockRef.current = null;
  }, [rafRef]);

  // Dim face -> raise the CAMERA's own exposure/brightness one small step (see cameraBoost.ts); a
  // no-op on cameras that expose neither control. Restored in stopCamera().
  const maybeBoostCamera = useCallback((faceLuminance: number) => {
    const boost = boostRef.current;
    if (!boost) return;
    const now = Date.now();
    if (now - boost.lastAt < CAMERA_BOOST_INTERVAL_MS) return;
    const next = nextBoostValue(boost.value, boost.range, faceLuminance);
    if (next === null) return;
    boost.lastAt = now;
    boost.value = next;
    void boost.track
      .applyConstraints({ advanced: [{ [boost.control]: next } as unknown as MediaTrackConstraintSet] })
      .catch(() => undefined);
    telemetryRef.current.recordFlag("camera_boost", boost.control);
  }, [telemetryRef]);

  // Brightness control and screen wake lock: set up beside the preview, never before it - both can take a while and
  // neither is needed to see the face. A result that arrives after this camera was released is dropped again.
  const prepareExtras = useCallback((stream: MediaStream): void => {
    const isCurrent = () => streamRef.current === stream;
    boostRef.current = null;
    if (FLOW.cameraBoost) {
      void prepareCameraBoost(stream).then(boost => { if (isCurrent()) boostRef.current = boost; });
    }
    const nav = navigator as Navigator & { wakeLock?: { request: (type: "screen") => Promise<WakeLockSentinelLike> } };
    void Promise.resolve(nav.wakeLock?.request("screen")).then(lock => {
      if (!lock) return;
      if (isCurrent()) wakeLockRef.current = lock;
      else void lock.release().catch(() => undefined);
    }).catch(() => undefined); // unsupported or denied - harmless
  }, []);

  // Opens the camera for this session and starts the preview. Returns false (phase already set to the right error)
  // when the camera is denied or unavailable, or when the session went stale meanwhile (camera released again).
  const startCamera = useCallback(async (isStale: () => boolean): Promise<boolean> => {
    let stream: MediaStream;
    try {
      stream = await openFaceCamera(navigator.mediaDevices, FACE_FLOW_V2, isHdCameraEnabled());
    } catch (err: unknown) {
      if (isStale()) return false;
      const name = (err as { name?: string } | null)?.name;
      const denied = name === "NotAllowedError" || name === "PermissionDeniedError";
      telemetryRef.current.recordFailure(denied ? "camera_denied" : "camera_error");
      telemetryRef.current.finish("error");
      if (denied) {
        setPhase("camera_denied");
      } else {
        setErrorMessage(CAMERA_ERROR_MESSAGE);
        setPhase("error");
      }
      return false;
    }
    if (isStale()) { stream.getTracks().forEach(track => track.stop()); return false; }

    try {
      streamRef.current = stream;
      telemetryRef.current.recordStep("camera_opened");
      prepareExtras(stream);
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
        // Which resolution the camera really delivered - face_clockin_report splits the distance numbers by it.
        telemetryRef.current.recordFlag("video_size", `${videoRef.current.videoWidth}x${videoRef.current.videoHeight}`);
      }
    } catch {
      if (isStale()) return false;
      telemetryRef.current.recordFailure("camera_error");
      telemetryRef.current.finish("error");
      stopCamera();
      setErrorMessage(CAMERA_ERROR_MESSAGE);
      setPhase("error");
      return false;
    }
    if (isStale()) { stopCamera(); return false; }
    return true;
  }, [stopCamera, prepareExtras, telemetryRef, videoRef, setPhase, setErrorMessage]);

  return { streamRef, stopCamera, startCamera, maybeBoostCamera };
}
