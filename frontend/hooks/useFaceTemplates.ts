"use client";

// HR view of one employee's extra face references (learned from very confident punches - see the backend's
// services_face_templates). Metadata only; switching one off needs a reason and is audited on the server.
import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { FaceTemplate, PaginatedFaceTemplates } from "@/types/faceRegistration";

type NormalisedError = { message?: string };

export function useFaceTemplates(employeeUuid: string | null) {
  const { data, loading, error, refetch } = useFetch<PaginatedFaceTemplates>(
    employeeUuid ? API.attendance.faceTemplates.list(employeeUuid) : null,
  );
  const [savingId, setSavingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const deactivate = useCallback(async (template: FaceTemplate, reason: string): Promise<boolean> => {
    setSavingId(template.id);
    setActionError(null);
    try {
      await clientApi.post(API.attendance.faceTemplates.deactivate(template.id), { reason });
      refetch();
      return true;
    } catch (err: unknown) {
      setActionError((err as NormalisedError)?.message ?? "Could not switch the reference off. Please try again.");
      return false;
    } finally {
      setSavingId(null);
    }
  }, [refetch]);

  return {
    templates: data?.results ?? [],
    total: data?.count ?? 0,
    isLoading: loading,
    error,
    actionError,
    savingId,
    deactivate,
  };
}
