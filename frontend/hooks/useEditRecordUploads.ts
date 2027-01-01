"use client";

// The photo and the documents of an existing employee. They are stored as soon as they are chosen, not with the form's Save.

import { useCallback, useState } from "react";
import clientApi from "@/lib/clientApi";
import { parseApiError } from "@/lib/apiError";
import { API } from "@/lib/api/endpoints";
import { tr } from "@/lib/i18n/tr";
import { useEmployeePhoto } from "@/hooks/useEmployeePhoto";

const MULTIPART = { headers: { "Content-Type": "multipart/form-data" } };

export function useEditRecordUploads(employeeId: string, savedPhotoUrl: string | null | undefined, refreshDocuments: () => Promise<void>,
  /** Called with a document that was stored, so its details can be offered for the record. */
  onDocumentStored?: (file: File, documentType: string) => void) {
  const { photoUrl, isUploading: isUploadingPhoto, error: photoError, upload: storePhoto } = useEmployeePhoto(employeeId, savedPhotoUrl);
  const [uploadingType, setUploadingType] = useState<string | null>(null);
  const [documentError, setDocumentError] = useState("");
  /** Something was stored already, so closing the form must refresh what shows the employee. */
  const [hasUploaded, setHasUploaded] = useState(false);

  const uploadPhoto = useCallback(async (file: File) => {
    if (await storePhoto(file)) setHasUploaded(true);
  }, [storePhoto]);

  const uploadDocument = useCallback(async (documentType: string, file: File) => {
    setDocumentError("");
    setUploadingType(documentType);
    try {
      const body = new FormData();
      body.append("document_type", documentType);
      body.append("file", file);
      await clientApi.post(API.employees.documents(employeeId), body, MULTIPART);
      setHasUploaded(true);
      onDocumentStored?.(file, documentType);
      await refreshDocuments();
    } catch (err: unknown) {
      setDocumentError(parseApiError(err, tr("Failed to upload document. Please try again.")).message);
    } finally {
      setUploadingType(null);
    }
  }, [employeeId, onDocumentStored, refreshDocuments]);

  const refuseDelete = useCallback(() => setDocumentError(tr("To replace a document, upload a new file of the same type.")), []);

  return { photoUrl, isUploadingPhoto, photoError, uploadPhoto, uploadingType, documentError, uploadDocument, refuseDelete, hasUploaded };
}
