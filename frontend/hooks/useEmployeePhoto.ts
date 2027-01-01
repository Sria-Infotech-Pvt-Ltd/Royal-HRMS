"use client";

// The photo of an employee, replaced by somebody who may edit the record. It is stored at once; every screen that shows the person
// loads it again (PROFILE_PHOTO_UPDATED_EVENT).

import { useCallback, useState } from "react";
import { PROFILE_PHOTO_UPDATED_EVENT } from "@/hooks/useProfilePhotoUpload";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import clientApi from "@/lib/clientApi";
import { tr } from "@/lib/i18n/tr";

// The server fits the photo to its storage size and sends it on before it answers, which can take longer than the usual limit.
const PHOTO_REQUEST = { headers: { "Content-Type": "multipart/form-data" }, timeout: 60_000 };

export function useEmployeePhoto(employeeId: string, savedPhotoUrl: string | null | undefined) {
  const [uploaded, setUploaded] = useState<{ employeeId: string; url: string | null } | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState("");

  const upload = useCallback(async (file: File): Promise<boolean> => {
    setError("");
    setIsUploading(true);
    try {
      const body = new FormData();
      body.append("photo", file);
      const { data } = await clientApi.post<{ data: { profile_photo_url: string | null } }>(API.employees.photo(employeeId), body, PHOTO_REQUEST);
      const url = data.data.profile_photo_url;
      setUploaded({ employeeId, url });
      window.dispatchEvent(new CustomEvent(PROFILE_PHOTO_UPDATED_EVENT, { detail: { url } }));
      return true;
    } catch (err: unknown) {
      setError(parseApiError(err, tr("Failed to upload photo. Please try again.")).message);
      return false;
    } finally {
      setIsUploading(false);
    }
  }, [employeeId]);

  return { photoUrl: uploaded?.employeeId === employeeId ? uploaded.url : savedPhotoUrl, isUploading, error, upload };
}
