"use client";

// Every change HR can make on the Smart Geo screen: switch one person or a chosen group on or off, give a phone code, remove a phone.
// Each one needs a written reason (the server keeps it in the audit log). A failure shows the server's own message and changes nothing.
import { useCallback, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoBulkResult, SmartGeoEnrollment } from "@/types/smartGeo";

type NormalisedError = { message?: string };

export function useSmartGeoActions(onChanged: () => void) {
  const t = useT();
  const { showToast } = useToast();
  const [isBusy, setIsBusy] = useState(false);

  /** Runs one request; resolves with the server's data, or null after showing why it failed. */
  const send = useCallback(async <T,>(request: () => Promise<{ data: { data: T } }>, failure: string): Promise<T | null> => {
    setIsBusy(true);
    try {
      const response = await request();
      return response.data.data;
    } catch (err: unknown) {
      showToast((err as NormalisedError)?.message ?? failure, "error");
      return null;
    } finally {
      setIsBusy(false);
    }
  }, [showToast]);

  const setBranchEmployees = useCallback(async (branchId: number, employeeIds: string[], isEnabled: boolean, reason: string, sendCodes = false) => {
    const result = await send<SmartGeoBulkResult>(
      () => clientApi.post(API.smartGeo.branchBulk(branchId), { isEnabled, employeeIds, reason, ...(sendCodes ? { sendCodes: true } : {}) }),
      t("Could not update the chosen employees. Please try again."),
    );
    if (result) onChanged();
    return result;
  }, [send, onChanged, t]);

  const openEnrollment = useCallback(async (employeeId: string, reason: string) => {
    const result = await send<SmartGeoEnrollment>(
      () => clientApi.post(API.smartGeo.openEnrollment(employeeId), { reason, sendEmail: true }),
      t("Could not create the phone code. Please try again."),
    );
    if (result) onChanged();
    return result;
  }, [send, onChanged, t]);

  const revokeDevice = useCallback(async (employeeId: string, reason: string) => {
    const result = await send<object>(
      () => clientApi.post(API.smartGeo.revokeDevice(employeeId), { reason }),
      t("Could not remove the phone. Please try again."),
    );
    if (result) { showToast(t("The phone was removed."), "success"); onChanged(); }
    return result !== null;
  }, [send, onChanged, showToast, t]);

  return { isBusy, setBranchEmployees, openEnrollment, revokeDevice };
}
