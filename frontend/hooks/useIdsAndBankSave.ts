"use client";

import { useCallback, useState } from "react";
import clientApi from "@/lib/clientApi";
import { parseApiError } from "@/lib/apiError";
import { API } from "@/lib/api/endpoints";
import { useT } from "@/hooks/useI18n";
import type { IdsBankField } from "@/types/idsAndBank";

export type IdsBankChanges = Partial<Record<IdsBankField, string>>;

/** Saves the government IDs and bank details of a record at once: the signed-in person's own through their own address, which needs no
 * permission, and somebody else's through the employee record. `save` answers whether it was stored. */
export function useIdsAndBankSave(employeeCode: string, isOwn: boolean) {
  const t = useT();
  const [isSaving, setIsSaving] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  const clear = useCallback(() => { setFieldErrors({}); setError(null); }, []);

  const save = useCallback(async (changes: IdsBankChanges, reason: string): Promise<boolean> => {
    setIsSaving(true);
    clear();
    try {
      if (isOwn) {
        await clientApi.patch(API.employees.myIdsBank, changes);
        return true;
      }
      const reasons = reason.trim() ? { correction_reasons: Object.fromEntries(Object.keys(changes).map(field => [field, reason.trim()])) } : {};
      await clientApi.put(API.employees.detail(employeeCode), { ...changes, ...reasons });
      return true;
    } catch (err: unknown) {
      const parsed = parseApiError(err, t("Could not save. Please try again."));
      setFieldErrors(parsed.fieldErrors);
      setError(parsed.message);
      return false;
    } finally {
      setIsSaving(false);
    }
  }, [clear, employeeCode, isOwn, t]);

  return { save, isSaving, fieldErrors, error, clear };
}
