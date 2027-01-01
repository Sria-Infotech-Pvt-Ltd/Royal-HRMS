"use client";

// Edit full record > Personal: the employee's photo. A chosen file is cropped by hand and stored at once, not with the form's Save.

import { useRef } from "react";
import EditablePhoto from "@/components/photo/EditablePhoto";
import type { useEditRecordUploads } from "@/hooks/useEditRecordUploads";
import { useT } from "@/hooks/useI18n";
import Avatar from "./Avatar";

interface Props {
  name: string;
  initialsText: string;
  uploads: ReturnType<typeof useEditRecordUploads>;
}

export default function EditRecordPhotoField({ name, initialsText, uploads }: Props) {
  const t = useT();
  const { photoUrl, isUploadingPhoto, photoError, uploadPhoto } = uploads;
  const fileInputRef = useRef<HTMLInputElement>(null);
  return (
    <div className="flex items-center gap-4">
      <EditablePhoto name={name} photoUrl={photoUrl} isUploading={isUploadingPhoto} onUpload={uploadPhoto} fileInputRef={fileInputRef}>
        <Avatar text={initialsText} size={64} photoUrl={photoUrl} />
      </EditablePhoto>
      <div>
        <div className="text-[12.5px] font-semibold mb-1">{t("Employee photo")}</div>
        <div className="text-[11px] mb-1.5" style={{ color: "var(--on-variant)" }}>{t("Square JPG or PNG, at least 400×400px. Cropped to a circle on ID cards and reports.")}</div>
        <button type="button" className="btn btn-ghost btn-sm" disabled={isUploadingPhoto} onClick={() => fileInputRef.current?.click()}>
          {isUploadingPhoto ? <><i className="ti ti-loader-2 animate-spin" /> {t("Uploading…")}</> : <><i className="ti ti-upload" /> {t("Upload file")}</>}
        </button>
        {photoError && <div className="text-[11px] mt-1" role="alert" style={{ color: "var(--error)" }}>{photoError}</div>}
      </div>
    </div>
  );
}
