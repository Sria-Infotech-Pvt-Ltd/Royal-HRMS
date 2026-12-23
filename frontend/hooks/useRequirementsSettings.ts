"use client";

// HR's rules for "Requirements before marking attendance" (Settings). Reading and saving both answer with the full list, which is
// what the screen shows. A refusal (403) is passed on as `status` so the screen can say so; a failed save shows the server's message.
import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { RequirementSettingInput, RequirementSettingsPayload } from "@/types/attendanceRequirements";

type NormalisedError = { message?: string };

export function useRequirementsSettings() {
  const t = useT();
  const { showToast } = useToast();
  const { data, loading, error, status, refetch } = useFetch<RequirementSettingsPayload>(API.attendance.requirements.settings);
  const [isSaving, setIsSaving] = useState(false);

  /** Saves the rules; true when the server accepted them. */
  const save = useCallback(async (items: RequirementSettingInput[]): Promise<boolean> => {
    setIsSaving(true);
    try {
      await clientApi.put(API.attendance.requirements.settings, { items });
      showToast(t("Requirements saved."), "success");
      refetch();
      return true;
    } catch (err: unknown) {
      showToast((err as NormalisedError)?.message ?? t("Could not save the requirements. Please try again."), "error");
      return false;
    } finally {
      setIsSaving(false);
    }
  }, [refetch, showToast, t]);

  return { items: data?.items ?? [], notGated: data?.notGated ?? [], canEdit: data?.canEdit !== false, canWaive: data?.canWaive !== false, loading, error, status, isSaving, save, refetch };
}
