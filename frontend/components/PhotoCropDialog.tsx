"use client";

// A centred dialog around PhotoCropper, for screens that are not already a photo modal (onboarding, the hire wizard). The chosen file is
// cropped here first; only the cropped square is handed back for upload.

import { useRef } from "react";
import { createPortal } from "react-dom";
import PhotoCropper from "@/components/PhotoCropper";
import { useDialogFocus } from "@/hooks/useDialogFocus";
import { useT } from "@/hooks/useI18n";

interface PhotoCropDialogProps {
  file: File;
  onCropped: (file: File) => void;
  onCancel: () => void;
}

export default function PhotoCropDialog({ file, onCropped, onCancel }: PhotoCropDialogProps) {
  const t = useT();

  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef, onCancel);   // Esc closes this dialog only, not the form underneath

  return createPortal(
    <div className="fixed inset-0 flex items-center justify-center p-6" style={{ background: "rgba(0,0,0,0.55)", zIndex: 9999 }} onClick={event => { event.stopPropagation(); onCancel(); }}>
      <div
        ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label={t("Adjust your photo")}
        className="relative flex flex-col rounded-2xl overflow-hidden shadow-2xl"
        style={{ background: "var(--surface)", width: "min(440px, 92vw)", maxHeight: "92vh" }}
        onClick={event => event.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 px-5 py-3.5 flex-shrink-0" style={{ background: "var(--primary)" }}>
          <i className="ti ti-crop text-white text-[18px]" aria-hidden />
          <p className="text-[14px] font-semibold text-white leading-tight">{t("Profile Photo")}</p>
        </div>
        <div className="p-6" style={{ overflowY: "auto" }}>
          <PhotoCropper file={file} onCropped={onCropped} onCancel={onCancel} />
        </div>
      </div>
    </div>,
    document.body,
  );
}
