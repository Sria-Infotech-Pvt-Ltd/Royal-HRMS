"use client";

// The Change Position form: the part the server fills in, what the manager types, the files they attach, and the two ways to save it.
// Both ways save the draft first (the server keeps one draft per manager and employee, so saving again updates it) and then upload the
// waiting files to it. Submitting adds the last step; if the server refuses that one, the draft and its files are already safe.

import { useCallback, useEffect, useRef, useState } from "react";
import { useApiErrors } from "@/hooks/useApiErrors";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { draftPayload, missingFields, todayIso, valuesFromDraft, withEdit } from "@/lib/positionChange";
import type {
  PositionChangeDetail, PositionChangeDocument, PositionChangeFormData, PositionChangeOptions, PositionChangeSeat, PositionChangeValues, PositionPick,
} from "@/types/positionChange";

export type FormAction = "draft" | "submit";

const NO_SEATS: PositionChangeSeat[] = [];

async function uploadFile(requestId: string, file: File): Promise<PositionChangeDocument> {
  const body = new FormData();
  body.append("file", file);
  const answer = await clientApi.post<{ data: PositionChangeDocument }>(API.positionChanges.documents(requestId), body);
  return answer.data.data;
}

export function usePositionChangeForm(employeeCode: string, pick?: PositionPick) {
  const form = useFetch<PositionChangeFormData>(API.employees.positionChangeForm(employeeCode));
  const [values, setValues] = useState<PositionChangeValues>(() => valuesFromDraft(null));
  const [documents, setDocuments] = useState<PositionChangeDocument[]>([]);
  const [waitingFiles, setWaitingFiles] = useState<File[]>([]);
  const [draftId, setDraftId] = useState<string | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [busy, setBusy] = useState<FormAction | "file" | null>(null);
  const isRunning = useRef(false);   // a second click can arrive before the disabled button is drawn
  const [missing, setMissing] = useState<Record<string, string>>({});
  const { fieldErrors, formError, handleError, clearAll, clearField } = useApiErrors();

  const loadDraft = useCallback((draft: PositionChangeDetail | null) => {
    setValues({ ...valuesFromDraft(draft), ...pick });
    setDocuments(draft?.documents ?? []);
    setDraftId(draft?.id ?? null);
  }, [pick]);
  useEffect(() => { if (form.data) loadDraft(form.data.draft); }, [form.data, loadDraft]);

  // Which positions are vacant depends on the day the change starts.
  const onDate = values.effective_date || todayIso();
  const options = useFetch<PositionChangeOptions>(form.data?.can_raise ? `${API.employees.positionChangeOptions(employeeCode)}?effective_date=${onDate}` : null);
  const seats = options.data?.positions ?? NO_SEATS;

  const edit = useCallback((field: keyof PositionChangeValues, value: string) => {
    setValues(previous => withEdit(previous, field, value, seats));
    setIsDirty(true);
    setMissing(previous => ({ ...previous, [field]: "" }));
    clearField(field);
  }, [seats, clearField]);

  const saveWithFiles = useCallback(async (): Promise<string> => {
    const answer = await clientApi.post<{ data: PositionChangeDetail }>(API.positionChanges.list, draftPayload(employeeCode, values));
    const savedId = answer.data.data.id;
    setDraftId(savedId);
    for (const file of waitingFiles) {
      const added = await uploadFile(savedId, file);
      setDocuments(previous => [...previous, added]);
      setWaitingFiles(previous => previous.filter(other => other !== file));
    }
    setIsDirty(false);
    return savedId;
  }, [employeeCode, values, waitingFiles]);

  /** Runs one server action at a time; false when it failed (the message is then shown in the form). */
  const run = useCallback(async (name: FormAction | "file", work: () => Promise<void>, fallback: string): Promise<boolean> => {
    if (isRunning.current) return false;
    isRunning.current = true;
    setBusy(name);
    clearAll();
    try {
      await work();
      return true;
    } catch (failure: unknown) {
      handleError(failure, fallback);
      return false;
    } finally {
      isRunning.current = false;
      setBusy(null);
    }
  }, [clearAll, handleError]);

  const saveDraft = useCallback(
    (fallback: string) => run("draft", async () => { await saveWithFiles(); }, fallback), [run, saveWithFiles]);

  /** The request as the server stored it, or null when it was not accepted. */
  const submit = useCallback(async (fallback: string): Promise<PositionChangeDetail | null> => {
    const empty = missingFields(values, form.data?.is_admin_override === true);
    setMissing(empty);
    if (Object.keys(empty).length > 0) return null;
    let stored: PositionChangeDetail | null = null;
    await run("submit", async () => {
      const answer = await clientApi.post<{ data: PositionChangeDetail }>(API.positionChanges.submit(await saveWithFiles()));
      stored = answer.data.data;
    }, fallback);
    return stored;
  }, [values, form.data, run, saveWithFiles]);

  const addFiles = useCallback((files: File[]) => { setWaitingFiles(previous => [...previous, ...files]); setIsDirty(true); }, []);
  const removeWaitingFile = useCallback((file: File) => setWaitingFiles(previous => previous.filter(other => other !== file)), []);
  const removeDocument = useCallback((document: PositionChangeDocument, fallback: string) => run("file", async () => {
    if (draftId) await clientApi.delete(API.positionChanges.document(draftId, document.id));
    setDocuments(previous => previous.filter(other => other.id !== document.id));
  }, fallback), [draftId, run]);

  return {
    form, options, seats, values, edit, missing, fieldErrors, formError, isDirty, busy, saveDraft, submit,
    documents, waitingFiles, addFiles, removeWaitingFile, removeDocument,
  };
}

export type PositionChangeForm = ReturnType<typeof usePositionChangeForm>;
