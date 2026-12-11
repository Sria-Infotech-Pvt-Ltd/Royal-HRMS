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
import RemovePhotoButton from "@/components/RemovePhotoButton";
import { useT } from "@/hooks/useI18n";

const ACCEPTED_TYPES = ["image/jpeg", "image/png"];
const ACCEPT_ATTR     = ".jpg,.jpeg,.png,image/jpeg,image/png";

interface ProfilePhotoModalProps {
  onClose:    () => void;
  onUploaded: (url: string) => void;
  /** Whether the user currently has a photo set — shows a "Remove Photo" option when true. */
  hasExistingPhoto?: boolean;
  onRemoved?: () => void;
}

type Mode = "choose" | "device" | "camera";

export default function ProfilePhotoModal({ onClose, onUploaded, hasExistingPhoto, onRemoved }: ProfilePhotoModalProps) {
  const t = useT();
  const [mode, setMode]                 = useState<Mode>("choose");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  // The photo the person chose, waiting to be cropped (the cropper is open while this is set), and the original kept so "Adjust Crop" can
  // reopen it from the start instead of cropping an already-cropped copy.
  const [cropSource, setCropSource]     = useState<File | null>(null);
  const [originalFile, setOriginalFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl]     = useState<string | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const { upload, remove, uploading, error: uploadError } = useProfilePhotoUpload();
  const {
    phase: cameraPhase, errorMessage: cameraError,
    videoRef, canvasRef, start: startCamera, capture, stop: stopCamera,
  } = useProfilePhotoCapture({
    onCaptured: blob => {
      const file = new File([blob], "profile-photo.jpg", { type: "image/jpeg" });
      applySelection(file);
    },
  });

  // A chosen or captured photo is cropped by hand first: it opens in the cropper, centred (the automatic position), ready to adjust.
  function applySelection(file: File) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setValidationError(null);
    setSelectedFile(null);
    setPreviewUrl(null);
    setOriginalFile(file);
    setCropSource(file);
  }

  function finishCrop(cropped: File) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setCropSource(null);
    setSelectedFile(cropped);
    setPreviewUrl(URL.createObjectURL(cropped));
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

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const input = e.target;
    const files = input.files;
    // Read everything needed from `files` BEFORE touching input.value below —
    // resetting .value in some browsers invalidates the live FileList in
    // place, which made files.length read back as 0 immediately after, so a
    // real, valid selection silently landed on the "No photo selected" state
    // with no error at all.
    if (!files || files.length === 0) { input.value = ""; return; }
    // The <input> has no `multiple` attribute so the browser only ever offers
    // one, but a defensive check costs nothing and covers pasted/dropped lists.
    if (files.length > 1) {
      setValidationError(t("Please select only one photo."));
      input.value = "";
      return;
    }
    const file = files[0];
    if (!ACCEPTED_TYPES.includes(file.type)) {
      setValidationError(t("Only JPG, JPEG, and PNG files are allowed."));
      input.value = "";
      return;
    }
    // No client-side size gate — the backend re-encodes/resizes whatever is
    // uploaded to fit its storage size band, so any reasonable photo (a
    // multi-MB phone/camera shot included) just works.
    applySelection(file);
    input.value = ""; // reset after reading, so choosing the same file twice still fires onChange
  }

  function handleRetake() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setSelectedFile(null);
    setCropSource(null);
    setOriginalFile(null);
    setValidationError(null);
    if (mode === "camera") void startCamera();
  }

  async function handleConfirm() {
    if (!selectedFile) return;
    const url = await upload(selectedFile);
    if (url) onUploaded(url);
  }

  async function handleRemove() {
    const ok = await remove();
    if (ok) onRemoved?.();
  }

  const showLiveCamera = mode === "camera" && cameraPhase === "live" && !previewUrl && !cropSource;

  const overlay = (
    <div
      className="fixed inset-0 flex items-center justify-center p-6"
      style={{ background: "rgba(0,0,0,0.55)", zIndex: 9999 }}
      onClick={handleClose}
    >
      <div
        className="relative flex flex-col rounded-2xl overflow-hidden shadow-2xl"
        style={{ background: "var(--surface)", width: "min(440px, 92vw)", maxHeight: "88vh" }}
        onClick={e => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-3.5 flex-shrink-0" style={{ background: "var(--primary)" }}>
          <div className="flex items-center gap-2.5">
            <i className="ti ti-user-circle text-white text-[18px]" />
            <p className="text-[14px] font-semibold text-white leading-tight">{t("Profile Photo")}</p>
          </div>
          <button
            onClick={handleClose}
            suppressHydrationWarning
            className="w-8 h-8 flex items-center justify-center rounded-lg text-white/80 hover:bg-white/15 transition-colors"
           aria-label={t("Close")}>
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
              <FaceStatusPanel
                icon="ti-user-circle" iconColor="var(--primary)" iconBg="color-mix(in srgb, var(--brand) 8%, transparent)"
                title={t("Add a profile photo")}
                message={t("JPG, JPEG, or PNG — resized automatically to fit. Choose one photo, or capture a new one with your camera.")}
                action={{ label: t("Capture Photo"), onClick: handleChooseCamera }}
                secondaryAction={{ label: t("Upload from Device"), onClick: handleChooseDevice }}
              />
              {hasExistingPhoto && (
                <div className="flex justify-center -mt-3">
                  <RemovePhotoButton isBusy={uploading} onConfirm={handleRemove} />
                </div>
              )}
            </>
          )}

          {mode === "camera" && cameraPhase === "requesting_camera" && (
            <FaceStatusPanel
              icon="ti-camera" iconColor="var(--primary)" iconBg="color-mix(in srgb, var(--brand) 8%, transparent)" spinning
              title={t("Requesting camera access")} message={t("Please allow camera access in the browser prompt.")}
            />
          )}

          {mode === "camera" && cameraPhase === "camera_denied" && (
            <FaceStatusPanel
              icon="ti-camera-off" iconColor="var(--error)" iconBg="rgba(239,68,68,0.08)"
              title={t("Camera access denied")}
              message={t("Allow camera access for this site in your browser's settings, then try again — or upload a photo from your device instead.")}
              action={{ label: t("Try Again"), onClick: handleChooseCamera }}
              secondaryAction={{ label: t("Upload Instead"), onClick: handleChooseDevice }}
            />
          )}

          {mode === "camera" && cameraPhase === "error" && (
            <FaceStatusPanel
              icon="ti-alert-circle" iconColor="var(--error)" iconBg="rgba(239,68,68,0.08)"
              title={t("Something went wrong")}
              message={cameraError ?? t("Please try again.")}
              action={{ label: t("Try Again"), onClick: handleChooseCamera }}
              secondaryAction={{ label: t("Cancel"), onClick: handleClose }}
            />
          )}

          {showLiveCamera && (
            <div className="flex flex-col items-center">
              <div className="relative rounded-2xl overflow-hidden mx-auto" style={{ width: 320, height: 240, background: "#111" }}>
                <video ref={videoRef} muted playsInline className="w-full h-full object-cover" style={{ transform: "scaleX(-1)" }} />
              </div>
              <canvas ref={canvasRef} className="hidden" />
              <button className="btn btn-filled btn-sm mt-4" suppressHydrationWarning onClick={capture}>
                <i className="ti ti-camera" /> {t("Capture")}
              </button>
            </div>
          )}

          {cropSource && <PhotoCropper file={cropSource} onCropped={finishCrop} onCancel={handleRetake} />}

          {previewUrl && !cropSource && (
            <div className="flex flex-col items-center">
              {/* eslint-disable-next-line @next/next/no-img-element -- transient blob: preview URL, not a static/remote asset next/image can optimise */}
              <img
                src={previewUrl}
                alt={t("Selected profile photo preview")}
                className="rounded-2xl"
                style={{ width: 200, height: 200 }}
              />
              {(validationError || uploadError) && (
                <p className="text-sm mt-3" style={{ color: "var(--error)" }}>{validationError || uploadError}</p>
              )}
              <div className="flex gap-3 mt-4">
                <button className="btn btn-ghost btn-sm" suppressHydrationWarning onClick={handleRetake} disabled={uploading}>
                  {mode === "camera" ? t("Retake") : t("Choose Another")}
                </button>
                <button className="btn btn-ghost btn-sm" suppressHydrationWarning onClick={() => setCropSource(originalFile)} disabled={uploading || !originalFile}>
                  {t("Adjust Crop")}
                </button>
                <button className="btn btn-filled btn-sm" suppressHydrationWarning onClick={handleConfirm} disabled={uploading}>
                  {uploading
                    ? <><i className="ti ti-loader-2 animate-spin" /> {t("Uploading…")}</>
                    : <>{t("Use This Photo")}</>}
                </button>
              </div>
            </div>
          )}

          {/* Covers BOTH the real validation-error case and the otherwise
              blank dead end that used to happen when the OS file picker was
              cancelled (or closed with no file chosen) — mode had already
              left "choose" by then, so nothing rendered at all and the only
              way out was closing the whole modal. */}
          {mode === "device" && !previewUrl && !cropSource && (
            <FaceStatusPanel
              icon={validationError ? "ti-alert-circle" : "ti-photo"}
              iconColor={validationError ? "var(--error)" : "var(--primary)"}
              iconBg={validationError ? "rgba(239,68,68,0.08)" : "color-mix(in srgb, var(--brand) 8%, transparent)"}
              title={validationError ? t("That photo won't work") : t("No photo selected")}
              message={validationError ?? t("Choose a JPG or PNG from your device to continue.")}
              action={{ label: t("Choose Another"), onClick: handleChooseDevice }}
              secondaryAction={{ label: t("Cancel"), onClick: handleClose }}
            />
          )}
        </div>
      </div>
    </div>
  );

  return createPortal(overlay, document.body ?? document.documentElement);
}
