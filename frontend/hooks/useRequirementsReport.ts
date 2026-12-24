"use client";

// "Who is missing what": one page of employees with unmet requirements, plus HR's waive / undo-waiver actions.
import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { RequirementPage, RequirementReportRow, RequirementWaiverInput } from "@/types/attendanceRequirements";

type NormalisedError = { message?: string };

export function useRequirementsReport(page: number, search: string, key: string) {
  const t = useT();
  const { showToast } = useToast();
  const { data, loading, error, refetch } = useFetch<RequirementPage<RequirementReportRow>>(API.attendance.requirements.report(page, search, key));
  const [isBusy, setIsBusy] = useState(false);

  const run = useCallback(async (request: () => Promise<unknown>, done: string, failure: string): Promise<boolean> => {
    setIsBusy(true);
    try {
      await request();
      showToast(done, "success");
      refetch();
      return true;
    } catch (err: unknown) {
      showToast((err as NormalisedError)?.message ?? failure, "error");
      return false;
    } finally {
      setIsBusy(false);
    }
  }, [refetch, showToast]);

  const waive = useCallback((input: RequirementWaiverInput) =>
    run(() => clientApi.post(API.attendance.requirements.waivers, input), t("Waiver added."), t("Could not add the waiver. Please try again.")), [run, t]);
  const undoWaiver = useCallback((waiverId: string, reason: string) =>
    run(() => clientApi.post(API.attendance.requirements.revokeWaiver(waiverId), { reason }), t("Waiver removed."), t("Could not remove the waiver. Please try again.")), [run, t]);

  return { page: data, loading, error, isBusy, waive, undoWaiver };
}
