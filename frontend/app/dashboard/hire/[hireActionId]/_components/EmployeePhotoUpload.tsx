"use client";

// "Employee photo" — Personal Identity step's real photo upload, backed by
// HireActionPhotoView (a real ImageField, same validation/storage as the
// self-service profile photo everywhere else in this app). Copied onto the
// real employee's User.profile_photo once "Hire employee" completes.

import { useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import PhotoCropDialog from "@/components/PhotoCropDialog";
import ViewablePhoto from "@/components/photo/ViewablePhoto";
import { useT } from "@/hooks/useI18n";

interface Props {
  hireActionId: string;
  photoUrl: string | null;
  onPhotoChange: (url: string | null) => void;
}

export default function EmployeePhotoUpload({ hireActionId, photoUrl, onPhotoChange }: Props) {
  const t = useT();
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cropFile, setCropFile] = useState<File | null>(null);       // the chosen photo while it is being cropped

  async function handleFile(file: File) {
    setUploading(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("photo", file);
      const { data } = await clientApi.post<{ data: { photo_url: string } }>(
        API.hireActions.photo(hireActionId), formData,
        { headers: { "Content-Type": "multipart/form-data" } },
      );
      onPhotoChange(data.data.photo_url);
    } catch (e: unknown) {
      const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
      setError(msg ?? t("Could not upload this photo."));
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="photorow" style={{ marginBottom: 16 }}>
      <ViewablePhoto name={t("Employee photo")} photoUrl={photoUrl}>
        <div className="photodrop" style={photoUrl ? { backgroundImage: `url(${photoUrl})` } : undefined}>
          {!photoUrl && <>{t("ADD")}<br />{t("PHOTO")}</>}
        </div>
      </ViewablePhoto>
      <div>
        <div style={{ fontSize: 13, fontWeight: 700 }}>{t("Employee photo")}</div>
        <div className="hint" style={{ margin: "3px 0 8px" }}>
          {t("JPG or PNG — resized automatically to fit. Cropped to a circle on ID cards and reports.")}
        </div>
        <label className="filebtn" style={{ cursor: uploading ? "not-allowed" : "pointer", opacity: uploading ? 0.6 : 1 }}>
          {uploading ? t("Uploading…") : t("Upload file")}
          <input
            type="file"
            accept=".jpg,.jpeg,.png,image/jpeg,image/png"
            disabled={uploading}
            onChange={e => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) setCropFile(file);
            }}
          />
        </label>
        {error && <div className="hint" style={{ color: "var(--crit)", marginTop: 4 }}>{error}</div>}
      </div>
      {cropFile && (
        <PhotoCropDialog
          file={cropFile}
          onCancel={() => setCropFile(null)}
          onCropped={cropped => { setCropFile(null); void handleFile(cropped); }}
        />
      )}
    </div>
  );
}
