"use client";

// One position change request and the steps the server says this person may take on it: approve, reject, cancel, or discard a draft.
// A failed step keeps the server's message for the open dialog and loads the request again, because the usual reason is that somebody
// else decided it first.

import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import clientApi from "@/lib/clientApi";
import { downloadBlobFile } from "@/lib/downloadFile";
import type { PositionChangeDetail, PositionChangeDocument } from "@/types/positionChange";

export type PositionChangeStep = "approve" | "reject" | "cancel" | "discard";

function sendStep(requestId: string, step: PositionChangeStep, note: string) {
  if (step === "discard") return clientApi.delete(API.positionChanges.detail(requestId));
  if (step === "approve") return clientApi.post(API.positionChanges.approve(requestId), { note });
  return clientApi.post(step === "reject" ? API.positionChanges.reject(requestId) : API.positionChanges.cancel(requestId), { reason: note });
}

export function usePositionChangeDetail(requestId: string) {
  const { data: request, loading, error, refetchQuietly } = useFetch<PositionChangeDetail>(API.positionChanges.detail(requestId));
  const [isSaving, setIsSaving] = useState(false);
  const [stepError, setStepError] = useState("");

  /** Takes the step and says whether it succeeded. `fallback` is shown when the server gives no reason. */
  const take = useCallback(async (step: PositionChangeStep, note: string, fallback: string): Promise<boolean> => {
    setIsSaving(true);
    setStepError("");
    try {
      await sendStep(requestId, step, note);
      if (step !== "discard") refetchQuietly();
      return true;
    } catch (failure: unknown) {
      setStepError(parseApiError(failure, fallback).message);
      refetchQuietly();
      return false;
    } finally {
      setIsSaving(false);
    }
  }, [requestId, refetchQuietly]);

  const clearStepError = useCallback(() => setStepError(""), []);
  const download = useCallback(
    (file: PositionChangeDocument) => downloadBlobFile(API.positionChanges.document(requestId, file.id), {}, file.file_name),
    [requestId],
  );

  return { request, loading, error, isSaving, stepError, clearStepError, take, download };
}
