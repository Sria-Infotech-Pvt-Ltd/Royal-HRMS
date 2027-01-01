"use client";

// The people an administrator allows to change positions and org units directly. Every answer of the server is the complete list.

import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import type { PositionEditorSettings } from "@/types/positionChange";

export function usePositionEditors() {
  const { data, loading, error, refetch, refetchQuietly } = useFetch<PositionEditorSettings>(API.positionChanges.editors);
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

  const addEditor = useCallback((user: string, branch: string) => save(() => clientApi.post(API.positionChanges.editors, { user, branch: branch || null })), [save]);
  const removeEditor = useCallback((id: string) => save(() => clientApi.delete(API.positionChanges.editor(id))), [save]);

  return { settings: data, loading, error, refetch, isSaving, addEditor, removeEditor };
}
