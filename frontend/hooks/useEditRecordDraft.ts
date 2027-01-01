"use client";

// "Save as draft" of the edit form: kept on the server for this employee and this person, and offered again the next time the form is
// opened. A draft never changes the employee's record.

import { useCallback, useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { EditRecordForm } from "@/app/dashboard/employees/_components/editRecordForm";
import type { StoredDraft } from "@/app/dashboard/employees/_components/editRecordDraft";

interface ServerDraft { id: string; data: StoredDraft; last_step: number; updated_at: string }

export function useEditRecordDraft(employeeId: string) {
  /** The draft found on opening. It is only offered: nothing on screen changes until the person resumes it. */
  const [offered, setOffered] = useState<ServerDraft | null>(null);
  const [isSavingDraft, setIsSavingDraft] = useState(false);

  useEffect(() => {
    let isCurrent = true;
    clientApi.get<{ data: { draft: ServerDraft | null } }>(API.employees.editDraft(employeeId))
      .then(({ data }) => { if (isCurrent) setOffered(data.data.draft); })
      .catch(() => {});   // no draft to offer; the form works without it
    return () => { isCurrent = false; };
  }, [employeeId]);

  const saveDraft = useCallback(async (form: EditRecordForm, step: number): Promise<boolean> => {
    setIsSavingDraft(true);
    try {
      await clientApi.post(API.employees.editDraft(employeeId), { data: form, last_step: step });
      return true;
    } catch {
      return false;
    } finally {
      setIsSavingDraft(false);
    }
  }, [employeeId]);

  const resumeDraft = useCallback(async (): Promise<{ data: StoredDraft; step: number } | null> => {
    try {
      const { data } = await clientApi.post<{ data: { draft: ServerDraft } }>(API.employees.editDraftResume(employeeId));
      setOffered(null);
      return { data: data.data.draft.data, step: data.data.draft.last_step || 0 };
    } catch {
      return null;
    }
  }, [employeeId]);

  /** Harmless when there is none. If it fails, the old draft is simply offered again next time. */
  const removeDraft = useCallback(async () => {
    await clientApi.delete(API.employees.editDraft(employeeId)).catch(() => {});
    setOffered(null);
  }, [employeeId]);

  return { offered, isSavingDraft, saveDraft, resumeDraft, removeDraft };
}
