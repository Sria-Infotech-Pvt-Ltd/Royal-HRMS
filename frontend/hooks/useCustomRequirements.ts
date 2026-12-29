"use client";

// Creating, editing and archiving the requirements HR makes themselves (the employee confirms a statement), plus the lists HR
// can narrow them by. Each call answers with a toast; `onChanged` lets the screen reload the full list afterwards.
import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { CustomRequirementInput, RequirementOptions } from "@/types/attendanceRequirements";

type NormalisedError = { message?: string };

export function useCustomRequirements(onChanged: () => void, isOpen: boolean) {
  const t = useT();
  const { showToast } = useToast();
  // The lists load only once HR opens the form.
  const options = useFetch<RequirementOptions>(isOpen ? API.attendance.requirements.customOptions : null);
  const [isSaving, setIsSaving] = useState(false);

  const run = useCallback(async (request: () => Promise<{ data?: { message?: string } }>, failure: string): Promise<boolean> => {
    setIsSaving(true);
    try {
      const response = await request();
      if (response.data?.message) showToast(response.data.message, "success");
      onChanged();
      return true;
    } catch (err: unknown) {
      showToast((err as NormalisedError)?.message ?? failure, "error");
      return false;
    } finally {
      setIsSaving(false);
    }
  }, [onChanged, showToast]);

  const create = useCallback((input: CustomRequirementInput) =>
    run(() => clientApi.post(API.attendance.requirements.custom, input), t("Could not save the requirement. Please try again.")), [run, t]);
  const update = useCallback((id: string, input: CustomRequirementInput) =>
    run(() => clientApi.patch(API.attendance.requirements.customDetail(id), input), t("Could not save the requirement. Please try again.")), [run, t]);
  const archive = useCallback((id: string) =>
    run(() => clientApi.delete(API.attendance.requirements.customDetail(id)), t("Could not archive the requirement. Please try again.")), [run, t]);

  return { options: options.data ?? undefined, optionsList: options, create, update, archive, isSaving };
}
