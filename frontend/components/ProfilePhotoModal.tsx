"use client";

// Upload-from-device or live-capture a profile display photo. Every member of
// the org uses this from their own Profile tab (see ProfileClient.tsx) —
// self-service, no permission gate. The photo is stored as a plain image on
// the backend (apps.accounts.User.profile_photo), never as a face-embedding
// vector — unrelated to the separate Face ID verification feature.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useProfilePhotoCapture } from "@/hooks/useProfilePhotoCapture";
import { useProfilePhotoUpload } from "@/hooks/useProfilePhotoUpload";
import FaceStatusPanel from "@/components/FaceStatusPanel";
import PhotoCropper from "@/components/PhotoCropper";
import { type CropRect, cropPhotoFile } from "@/lib/photoFit";

const ACCEPTED_TYPES = ["image/jpeg", "image/png"];
const ACCEPT_ATTR     = ".jpg,.jpeg,.png,image/jpeg,image/png";
// The chosen photo is cropped and re-saved inside the server's 100 KB – 1 MB range before
// upload (lib/photoFit), so any size can be picked; this only refuses files too big to open.
const MAX_SOURCE_SIZE = 25 * 1024 * 1024;

interface ProfilePhotoModalProps {
  onClose:    () => void;
  onUploaded: (url: string) => void;
  /** Whether the user currently has a photo set — shows a "Remove Photo" option when true. */
  hasExistingPhoto?: boolean;
  /** The current photo, shown on the "View Photo" screen. */
  currentPhotoUrl?: string | null;
  /** "view" opens straight on the current photo (clicking the avatar on My Profile). */
  initialMode?: "choose" | "view";
  onRemoved?: () => void;
}

type Mode = "choose" | "view" | "device" | "camera";

export default function ProfilePhotoModal({
  onClose, onUploaded, hasExistingPhoto, currentPhotoUrl, initialMode, onRemoved,
}: ProfilePhotoModalProps) {
  const hasPhoto = Boolean(hasExistingPhoto || currentPhotoUrl);
  const [mode, setMode]                 = useState<Mode>(initialMode === "view" && currentPhotoUrl ? "view" : "choose");
  // The chosen / captured photo the employee is cropping.
  const [sourceBlob, setSourceBlob]     = useState<Blob | null>(null);
  const [previewUrl, setPreviewUrl]     = useState<string | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [preparing, setPreparing] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const { upload, remove, uploading, error: uploadError } = useProfilePhotoUpload();
  const {
    phase: cameraPhase, errorMessage: cameraError,
    videoRef, canvasRef, start: startCamera, capture, stop: stopCamera,
  } = useProfilePhotoCapture({
    onCaptured: blob => applySelection(blob),
  });

  function applySelection(blob: Blob) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setValidationError(null);
    setSourceBlob(blob);
    setPreviewUrl(URL.createObjectURL(blob));
  }

  function handleClose() {
    stopCamera();
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    onClose();
  }

  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === "Escape") handleClose(); };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- handleClose is stable enough for an Escape listener
  }, []);

  function handleChooseDevice() {
    setMode("device");
    fileInputRef.current?.click();
  }

  function handleChooseCamera() {
    setMode("camera");
    void startCamera();
  }

  async function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    // Copy the files BEFORE resetting the input: in Chrome / Edge, clearing `value` also
    // empties the live FileList, which made every selection look like "no file chosen".
    const files = Array.from(e.target.files ?? []);
    e.target.value = ""; // always reset so choosing the same file twice still fires onChange
    if (files.length === 0) return;
    // The <input> has no `multiple` attribute so the browser only ever offers
    // one, but a defensive check costs nothing and covers pasted/dropped lists.
    if (files.length > 1) {
      setValidationError("Please select only one photo.");
      return;
    }
    const file = files[0];
    if (!ACCEPTED_TYPES.includes(file.type)) {
      clearSelection();
      setValidationError("Only JPG, JPEG, and PNG files are allowed.");
      return;
    }
    if (file.size > MAX_SOURCE_SIZE) {
      clearSelection();
      setValidationError("This photo is too large to open (over 25 MB). Please choose another photo.");
      return;
    }
    applySelection(file);
  }

  function clearSelection() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setSourceBlob(null);
  }

  function handleRetake() {
    clearSelection();
    setValidationError(null);
    if (mode === "camera") void startCamera();
    else fileInputRef.current?.click();
  }

  // Crop the chosen square, size it to the server's 100 KB – 1 MB range, then upload.
  async function handleCropDone(crop: CropRect) {
    if (!sourceBlob) return;
    setValidationError(null);
    setPreparing(true);
    let file: File | null = null;
    try {
      file = await cropPhotoFile(sourceBlob, crop);
    } catch {
      file = null;
    } finally {
      setPreparing(false);
    }
    if (!file) {
      setValidationError("This photo could not be prepared for upload. Please zoom out a little or choose another photo.");
      return;
    }
    const url = await upload(file);
    if (url) onUploaded(url);
  }

  async function handleRemove() {
    const ok = await remove();
    if (ok) onRemoved?.();
  }

  const showLiveCamera = mode === "camera" && cameraPhase === "live" && !previewUrl;

  const overlay = (
    <div
      className="fixed inset-0 flex items-center justify-center p-6"
      style={{ background: "rgba(0,0,0,0.55)", zIndex: 9999 }}
      onClick={handleClose}
    >
      <div
        className="relative flex flex-col rounded-2xl overflow-hidden shadow-2xl"
        style={{ background: "#fff", width: "min(440px, 92vw)", maxHeight: "88vh" }}
        onClick={e => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-3.5 flex-shrink-0" style={{ background: "var(--primary)" }}>
          <div className="flex items-center gap-2.5">
            <i className="ti ti-user-circle text-white text-[18px]" />
            <p className="text-[14px] font-semibold text-white leading-tight">Profile Photo</p>
          </div>
          <button
            onClick={handleClose}
            suppressHydrationWarning
            className="w-8 h-8 flex items-center justify-center rounded-lg text-white/80 hover:bg-white/15 transition-colors"
          >
            <i className="ti ti-x text-[18px]" />
          </button>
        </div>

        <div className="p-6" style={{ minHeight: 260, overflowY: "auto" }}>
          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPT_ATTR}
            className="hidden"
            onChange={handleFileChange}
          />

          {mode === "choose" && (
            <>
              {currentPhotoUrl && (
                <div className="flex flex-col items-center mb-1">
                  <button
                    type="button" title="View photo" suppressHydrationWarning
                    onClick={() => setMode("view")}
                    style={{ background: "none", border: "none", padding: 0, cursor: "pointer" }}
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element -- a user-uploaded Cloudinary URL, not a static asset next/image needs to optimise */}
                    <img src={currentPhotoUrl} alt="Current profile photo" className="rounded-full object-cover" style={{ width: 88, height: 88 }} />
                  </button>
                  <button
                    type="button" className="text-sm mt-1.5" suppressHydrationWarning
                    style={{ color: "var(--primary)", background: "none", border: "none", cursor: "pointer" }}
                    onClick={() => setMode("view")}
                  >
                    <i className="ti ti-eye" /> View Photo
                  </button>
                </div>
              )}
              <FaceStatusPanel
                icon="ti-user-circle" iconColor="var(--primary)" iconBg="rgba(30,78,140,0.08)"
                title={currentPhotoUrl ? "Change your profile photo" : "Add a profile photo"}
                message="JPG, JPEG, or PNG. Choose one photo, or capture a new one with your camera — you can crop it before saving."
                action={{ label: "Capture Photo", onClick: handleChooseCamera }}
                secondaryAction={{ label: "Upload from Device", onClick: handleChooseDevice }}
              />
              {hasPhoto && (
                <div className="flex justify-center -mt-3">
                  <button
                    type="button"
                    className="text-sm"
                    style={{ color: "var(--error)", background: "none", border: "none", cursor: uploading ? "not-allowed" : "pointer" }}
                    onClick={handleRemove}
                    disabled={uploading}
                    suppressHydrationWarning
                  >
                    {uploading ? "Removing…" : "Remove Current Photo"}
                  </button>
                </div>
              )}
            </>
          )}

          {mode === "view" && currentPhotoUrl && (
            <div className="flex flex-col items-center">
              {/* eslint-disable-next-line @next/next/no-img-element -- a user-uploaded Cloudinary URL, not a static asset next/image needs to optimise */}
              <img
                src={currentPhotoUrl}
                alt="Your profile photo"
                className="rounded-2xl object-cover"
                style={{ width: "min(320px, 100%)", aspectRatio: "1 / 1" }}
              />
              {uploadError && <p className="text-sm mt-3" style={{ color: "var(--error)" }}>{uploadError}</p>}
              <div className="flex gap-3 mt-4">
                <button className="btn btn-ghost btn-sm" suppressHydrationWarning onClick={handleRemove} disabled={uploading}
                        style={{ color: "var(--error)" }}>
                  {uploading ? "Removing…" : "Remove Photo"}
                </button>
                <button className="btn btn-primary btn-sm" suppressHydrationWarning onClick={() => setMode("choose")} disabled={uploading}>
                  <i className="ti ti-camera" /> Change Photo
                </button>
              </div>
            </div>
          )}

          {mode === "camera" && cameraPhase === "requesting_camera" && (
            <FaceStatusPanel
              icon="ti-camera" iconColor="var(--primary)" iconBg="rgba(30,78,140,0.08)" spinning
              title="Requesting camera access" message="Please allow camera access in the browser prompt."
            />
          )}

          {mode === "camera" && cameraPhase === "camera_denied" && (
            <FaceStatusPanel
              icon="ti-camera-off" iconColor="var(--error)" iconBg="rgba(239,68,68,0.08)"
              title="Camera access denied"
              message="Allow camera access for this site in your browser's settings, then try again — or upload a photo from your device instead."
              action={{ label: "Try Again", onClick: handleChooseCamera }}
              secondaryAction={{ label: "Upload Instead", onClick: handleChooseDevice }}
            />
          )}

          {mode === "camera" && cameraPhase === "error" && (
            <FaceStatusPanel
              icon="ti-alert-circle" iconColor="var(--error)" iconBg="rgba(239,68,68,0.08)"
              title="Something went wrong"
              message={cameraError ?? "Please try again."}
              action={{ label: "Try Again", onClick: handleChooseCamera }}
              secondaryAction={{ label: "Cancel", onClick: handleClose }}
            />
          )}

          {showLiveCamera && (
            <div className="flex flex-col items-center">
              <div className="relative rounded-2xl overflow-hidden mx-auto" style={{ width: 320, height: 240, background: "#111" }}>
                <video ref={videoRef} muted playsInline className="w-full h-full object-cover" style={{ transform: "scaleX(-1)" }} />
              </div>
              <canvas ref={canvasRef} className="hidden" />
              {cameraError && <p className="text-sm mt-3" style={{ color: "var(--error)" }}>{cameraError}</p>}
              <button className="btn btn-primary btn-sm mt-4" suppressHydrationWarning onClick={() => void capture()}>
                <i className="ti ti-camera" /> Capture
              </button>
            </div>
          )}

          {previewUrl && (
            <PhotoCropper
              src={previewUrl}
              busy={preparing || uploading}
              error={validationError || uploadError}
              backLabel={mode === "camera" ? "Retake" : "Choose Another"}
              onBack={handleRetake}
              onDone={crop => void handleCropDone(crop)}
            />
          )}

          {mode === "camera" && cameraPhase === "idle" && !previewUrl && (
            <FaceStatusPanel
              icon="ti-camera" iconColor="var(--primary)" iconBg="rgba(30,78,140,0.08)"
              title="Take a photo"
              message="Start the camera, look at it and press Capture."
              action={{ label: "Start Camera", onClick: handleChooseCamera }}
              secondaryAction={{ label: "Upload Instead", onClick: handleChooseDevice }}
            />
          )}

          {/* Device mode before a file is chosen (picker open, or closed without choosing):
              never leave the box empty. */}
          {mode === "device" && !previewUrl && !validationError && (
            <FaceStatusPanel
              icon="ti-photo" iconColor="var(--primary)" iconBg="rgba(30,78,140,0.08)"
              title="Choose a photo"
              message="JPG, JPEG, or PNG. You can crop it before saving."
              action={{ label: "Choose Photo", onClick: handleChooseDevice }}
              secondaryAction={{ label: "Capture Instead", onClick: handleChooseCamera }}
            />
          )}

          {mode === "device" && !previewUrl && validationError && (
            <FaceStatusPanel
              icon="ti-alert-circle" iconColor="var(--error)" iconBg="rgba(239,68,68,0.08)"
              title="That photo won't work"
              message={validationError}
              action={{ label: "Choose Another", onClick: handleChooseDevice }}
              secondaryAction={{ label: "Cancel", onClick: handleClose }}
            />
          )}
        </div>
      </div>
    </div>
  );

  return createPortal(overlay, document.body ?? document.documentElement);
}
