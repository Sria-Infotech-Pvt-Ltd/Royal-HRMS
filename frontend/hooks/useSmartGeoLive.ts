"use client";

// Live mode (Settings -> Smart Geo -> Live mode): the company switch, the emergency stop, who is live, and the lists that need a look.
// Only an all-branches Smart Geo manager may change anything; the server answers 403 with its own message, which is shown as it is.
import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoLiveSettings, SmartGeoPage } from "@/types/smartGeo";

type NormalisedError = { message?: string };

/** One page of a live-mode list (pilot people, held days or drift). */
export function useSmartGeoLiveList<Row>(url: string) {
  const { data, loading, error, refetch } = useFetch<SmartGeoPage<Row>>(url);
  return { page: data, loading, error, refetch };
}

export function useSmartGeoLive(onChanged: () => void) {
  const t = useT();
  const { showToast } = useToast();
  const { data, loading, error, status, refetch } = useFetch<SmartGeoLiveSettings>(API.smartGeo.liveSettings);
  const [isBusy, setIsBusy] = useState(false);

  const run = useCallback(async (request: () => Promise<unknown>, done: string): Promise<boolean> => {
    setIsBusy(true);
    try {
      await request();
      showToast(done, "success");
      refetch();
      onChanged();
      return true;
    } catch (err: unknown) {
      showToast((err as NormalisedError)?.message ?? t("Could not change live mode. Please try again."), "error");
      return false;
    } finally {
      setIsBusy(false);
    }
  }, [refetch, onChanged, showToast, t]);

  const setLiveEnabled = useCallback(
    (liveEnabled: boolean, reason: string) => run(() => clientApi.put(API.smartGeo.liveSettings, { liveEnabled, reason }), liveEnabled ? t("Live mode is now on.") : t("Live mode is now off.")),
    [run, t],
  );
  const stopLive = useCallback(
    (reason: string) => run(() => clientApi.post(API.smartGeo.liveStop, { reason }), t("Live mode stopped. No new official punches will be written.")),
    [run, t],
  );
  const setEmployeeMode = useCallback(
    (employeeId: string, mode: "live" | "shadow", reason: string) =>
      run(() => clientApi.put(API.smartGeo.liveEmployeeMode(employeeId), { mode, reason }), mode === "live" ? t("Person moved to live mode.") : t("Person moved back to shadow mode.")),
    [run, t],
  );

  return { settings: data, loading, error, status, isBusy, setLiveEnabled, stopLive, setEmployeeMode };
}
