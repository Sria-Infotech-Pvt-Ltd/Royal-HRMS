"use client";

import { useCallback, useState } from "react";
import { API } from "@/lib/api/endpoints";
import { useFamilyNominationSave } from "@/hooks/useFamilyNominationSave";
import { saveEditedRecord, type EditProgress, type SaveRequest, type SaveResult } from "@/app/dashboard/employees/_components/editRecordSave";
import type { ContactChanges } from "@/app/dashboard/employees/_components/editRecordContact";

/** The edit form's Save: everything that differs from the loaded record, or a readable reason why it was refused. */
export function useEditRecordSave(employeeCode: string, employeeUuid: string) {
  const saveFamily = useFamilyNominationSave(API.onboarding.employees.familyNomination(employeeUuid));
  const [isSaving, setIsSaving] = useState(false);

  const save = useCallback(async (progress: EditProgress, contactChanges: ContactChanges, reasonsFor?: SaveRequest["reasonsFor"]): Promise<SaveResult> => {
    setIsSaving(true);
    try {
      return await saveEditedRecord({ ...progress, employeeCode, employeeUuid, contactChanges, saveFamily, reasonsFor });
    } finally {
      setIsSaving(false);
    }
  }, [employeeCode, employeeUuid, saveFamily]);

  return { isSaving, save };
}
