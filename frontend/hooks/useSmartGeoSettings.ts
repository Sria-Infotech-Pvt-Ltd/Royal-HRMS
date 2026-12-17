"use client";

// The company-wide Smart Geo switch (Settings -> Smart Geo). Reading is for any Smart Geo manager; changing it is for an
// all-branches manager only - the server decides, and answers 403 with its own message, which is shown as it is.
import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoSettings } from "@/types/smartGeo";

type NormalisedError = { message?: string };

export function useSmartGeoSettings() {
  const t = useT();
  const { showToast } = useToast();
  const { data, loading, error, status, refetch } = useFetch<SmartGeoSettings>(API.smartGeo.settings);
  const [isSaving, setIsSaving] = useState(false);

  const setEnabled = useCallback(async (isEnabled: boolean) => {
    setIsSaving(true);
    try {
      await clientApi.put(API.smartGeo.settings, { isEnabled });
      showToast(isEnabled ? t("Smart Geo is now on for the company.") : t("Smart Geo is now off for the company."), "success");
      refetch();
    } catch (err: unknown) {
      showToast((err as NormalisedError)?.message ?? t("Could not change the switch. Please try again."), "error");
    } finally {
      setIsSaving(false);
    }
  }, [refetch, showToast, t]);

  return { settings: data, loading, error, status, isSaving, setEnabled };
}
