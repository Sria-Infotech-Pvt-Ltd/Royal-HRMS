"use client";

// HR Admin's settings of the position change workflow: how far back a change may be dated, whether an administrator may raise one for
// somebody without a reporting manager, and who approves for which branch. Every answer of the server is the complete settings.

import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import type { PositionChangeSettings } from "@/types/positionChange";

export function usePositionChangeSettings() {
  const { data, loading, error, refetch, refetchQuietly } = useFetch<PositionChangeSettings>(API.positionChanges.settings);
  const [isSaving, setIsSaving] = useState(false);

  /** Runs one change; a failure is thrown to the caller after the button is usable again. */
  const save = useCallback(async (send: () => Promise<unknown>) => {
    setIsSaving(true);
    try {
      await send();
      refetchQuietly();
    } finally {
      setIsSaving(false);
    }
  }, [refetchQuietly]);

  const saveRules = useCallback(
    (rules: Pick<PositionChangeSettings, "max_backdate_days" | "can_admin_raise">) => save(() => clientApi.put(API.positionChanges.settings, rules)), [save]);
  const addApprover = useCallback(
    (user: string, branch: string) => save(() => clientApi.post(API.positionChanges.approvers, { user, branch: branch || null })), [save]);
  const removeApprover = useCallback((id: string) => save(() => clientApi.delete(API.positionChanges.approver(id))), [save]);

  return { settings: data, loading, error, refetch, isSaving, saveRules, addApprover, removeApprover };
}
