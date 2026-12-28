"use client";

// Plain camera capture for a profile display photo — deliberately NOT built
// on useFaceLivenessCapture: no face-api models, no liveness challenge, no
// detection loop. Just getUserMedia + a manual "Capture" button that snapshots
// the current video frame to a canvas and hands back a JPEG Blob. The camera
// lifecycle (open/close) mirrors useFaceLivenessCapture's pattern.
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { canvasEncoder } from "@/lib/photoFit";

export type PhotoCapturePhase =
  | "idle"
  | "requesting_camera"
  | "camera_denied"
  | "live"
  | "error";

interface UseProfilePhotoCaptureOptions {
  /** Fired once per Capture click with a full-resolution JPEG Blob of the current frame.
   *  The camera is released immediately after — call start() again to retake. */
  onCaptured: (blob: Blob) => void;
}

interface UseProfilePhotoCapture {
  phase:        PhotoCapturePhase;
  errorMessage: string | null;
  videoRef:     RefObject<HTMLVideoElement | null>;
  canvasRef:    RefObject<HTMLCanvasElement | null>;
  start:        () => void;
  capture:      () => void;
  stop:         () => void;
}

export function useProfilePhotoCapture(
  { onCaptured }: UseProfilePhotoCaptureOptions,
): UseProfilePhotoCapture {
  const [phase, setPhase] = useState<PhotoCapturePhase>("idle");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const videoRef      = useRef<HTMLVideoElement | null>(null);
  const canvasRef     = useRef<HTMLCanvasElement | null>(null);
  const streamRef     = useRef<MediaStream | null>(null);
  const onCapturedRef = useRef(onCaptured);

  useEffect(() => { onCapturedRef.current = onCaptured; }, [onCaptured]);

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach(track => track.stop());
    streamRef.current = null;
  }, []);

  useEffect(() => () => stopCamera(), [stopCamera]); // always release the camera on unmount

  // The <video> is only rendered once the phase is "live", so attach the stream then
  // (attaching inside start() found no element and left the preview black).
  useEffect(() => {
    const video = videoRef.current;
    const stream = streamRef.current;
    if (phase !== "live" || !video || !stream || video.srcObject === stream) return;
    video.srcObject = stream;
    video.play().catch(() => { /* autoplay of a muted inline video is allowed; ignore a racing pause */ });
  }, [phase]);

  const start = useCallback(async () => {
    setErrorMessage(null);
    setPhase("requesting_camera");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" } });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setPhase("live");
    } catch (err: unknown) {
      const name = (err as { name?: string })?.name;
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        setPhase("camera_denied");
      } else {
        setErrorMessage("Could not access the camera. Please check it isn't in use by another app.");
        setPhase("error");
      }
    }
  }, []);

  // Snapshot the whole current frame at full resolution. The employee then crops it in
  // ProfilePhotoModal, which also sizes it to the accepted 100 KB – 1 MB range.
  const capturing = useRef(false);
  const capture = useCallback(async () => {
    const video = videoRef.current;
    if (capturing.current) return;              // a second click while sizing the photo
    if (!video || !video.videoWidth || !video.videoHeight) {
      setErrorMessage("The camera is not ready yet. Wait for your picture to appear, then capture.");
      return;
    }
    setErrorMessage(null);
    capturing.current = true;
    let blob: Blob | null;
    try {
      const w = video.videoWidth, h = video.videoHeight;
      blob = await canvasEncoder(video, w, h)(Math.max(w, h), 0.95);
    } finally {
      capturing.current = false;
    }
    if (!blob) {
      setErrorMessage("Could not capture the photo. Please try again or upload one from your device.");
      setPhase("error");
      stopCamera();
      return;
    }
    stopCamera();
    setPhase("idle");
    onCapturedRef.current(blob);
  }, [stopCamera]);

  const stop = useCallback(() => {
    stopCamera();
    setPhase("idle");
    setErrorMessage(null);
  }, [stopCamera]);

  return { phase, errorMessage, videoRef, canvasRef, start, capture, stop };
}
