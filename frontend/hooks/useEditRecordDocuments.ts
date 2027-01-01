"use client";

// Reading documents for an existing employee. What is accepted is stored at once, not with the form's Save.

import { useCallback, useMemo, useState } from "react";
import { API } from "@/lib/api/endpoints";
import { useRecordDocuments } from "@/hooks/useRecordDocuments";
import type { EditableProfile } from "@/app/dashboard/employees/_components/editRecordForm";

export function useEditRecordDocuments(employeeId: string, onStored: (profile: EditableProfile, fields: string[]) => void) {
  /** Something was stored already, so closing the form must refresh what shows the employee. */
  const [hasFilledIn, setHasFilledIn] = useState(false);
  const address = useMemo(() => API.employees.documentReading(employeeId), [employeeId]);
  const onApplied = useCallback((profile: EditableProfile, fields: string[]) => {
    setHasFilledIn(true);
    onStored(profile, fields);
  }, [onStored]);
  const recordDocuments = useRecordDocuments<EditableProfile>({ address, revealUrl: API.employees.revealSensitive(employeeId), onApplied });
  return { recordDocuments, hasFilledIn };
}
