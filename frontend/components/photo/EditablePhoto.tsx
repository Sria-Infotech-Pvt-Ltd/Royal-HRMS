"use client";

// A person's round picture for somebody who may replace it: a click opens the full photo with "Change photo", and without a photo it
// asks for one. A chosen file is cropped by hand first, as everywhere else.

import { useRef, useState, type ReactNode, type RefObject } from "react";
import PhotoCropDialog from "@/components/PhotoCropDialog";
import { useT } from "@/hooks/useI18n";
import ViewablePhoto from "./ViewablePhoto";
import "./photo.css";

const PHOTO_TYPES = "image/jpeg,image/png";

interface EditablePhotoProps {
  name: string;
  photoUrl: string | null | undefined;
  isUploading: boolean;
  onUpload: (file: File) => void;
  /** The round picture. */
  children: ReactNode;
  /** The file box, for a separate upload button elsewhere on the screen. */
  fileInputRef?: RefObject<HTMLInputElement | null>;
}

export default function EditablePhoto({ name, photoUrl, isUploading, onUpload, children, fileInputRef }: EditablePhotoProps) {
  const t = useT();
  const ownInputRef = useRef<HTMLInputElement>(null);
  const inputRef = fileInputRef ?? ownInputRef;
  const [cropFile, setCropFile] = useState<File | null>(null);
  const chooseFile = () => inputRef.current?.click();
  return (
    <>
      {photoUrl
        ? <ViewablePhoto name={name} photoUrl={photoUrl} onChange={isUploading ? undefined : chooseFile}>{children}</ViewablePhoto>
        : (
          <button type="button" className="photo-open" style={{ cursor: isUploading ? "wait" : "pointer" }} disabled={isUploading} onClick={event => { event.stopPropagation(); chooseFile(); }}
            aria-label={t("Add a photo of {name}", { name })} title={t("Add a photo of {name}", { name })}>{children}</button>
        )}
      <input ref={inputRef} type="file" accept={PHOTO_TYPES} className="sr-only" tabIndex={-1} aria-hidden="true" disabled={isUploading}
        onClick={event => event.stopPropagation()}
        onChange={event => { const file = event.target.files?.[0]; event.target.value = ""; if (file) setCropFile(file); }} />
      {cropFile && <PhotoCropDialog file={cropFile} onCancel={() => setCropFile(null)} onCropped={cropped => { setCropFile(null); onUpload(cropped); }} />}
    </>
  );
}
