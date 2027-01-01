"use client";

// The full profile photo on a dark screen: nothing cropped, closed with the X, Esc or a click beside the photo. `onChange` adds a
// "Change photo" button for people who may replace it.

import { useRef, useState, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { useDialogFocus } from "@/hooks/useDialogFocus";
import { useT } from "@/hooks/useI18n";
import "./photo.css";

interface PhotoViewerProps {
  name: string;
  photoUrl: string;
  onClose: () => void;
  onChange?: () => void;
  isChanging?: boolean;
}

export default function PhotoViewer({ name, photoUrl, onClose, onChange, isChanging = false }: PhotoViewerProps) {
  const t = useT();
  const dialogRef = useRef<HTMLDivElement>(null);
  const [hasFailed, setHasFailed] = useState(false);
  useDialogFocus(dialogRef, onClose);

  // React passes a click on to the screen the photo was opened from (a table row that opens the record, a panel): it stays here.
  const keepClick = (event: MouseEvent) => event.stopPropagation();

  return createPortal(
    <div ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label={t("Photo of {name}", { name })} className="photo-viewer" onClick={keepClick} onMouseDown={keepClick}>
      <div className="photo-viewer-bar">
        <p>{name}</p>
        {onChange && (
          <button type="button" onClick={onChange} disabled={isChanging}>
            <i className={isChanging ? "ti ti-loader-2 animate-spin" : "ti ti-camera"} aria-hidden="true" /> {t("Change photo")}
          </button>
        )}
        <button type="button" onClick={onClose} aria-label={t("Close")}><i className="ti ti-x" aria-hidden="true" /></button>
      </div>
      <div className="photo-viewer-stage" onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
        {hasFailed
          ? <p className="photo-viewer-note">{t("The photo could not be loaded.")}</p>
          // eslint-disable-next-line @next/next/no-img-element -- a user-uploaded photo from file storage; next/image would need every storage host configured
          : <img src={photoUrl} alt={t("Photo of {name}", { name })} onError={() => setHasFailed(true)} />}
      </div>
    </div>,
    document.body,
  );
}
