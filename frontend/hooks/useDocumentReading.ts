"use client";

// Reads identity and bank documents to fill in a hire draft or an employee record. The addresses are given by the caller
// (API.hireActions.documentReading / API.employees.documentReading), everything else is the same for both.

import { useCallback, useMemo, useState } from "react";
import clientApi from "@/lib/clientApi";
import { parseApiError } from "@/lib/apiError";
import { lockedRows } from "@/lib/documentReading";
import { tr } from "@/lib/i18n/tr";
import { useFetch } from "@/hooks/useFetch";
import { shrinkImageForUpload } from "@/lib/shrinkImage";
import type { AppliedReading, DocumentReadingState, DocumentResult } from "@/types/documentReading";

export interface ReadingAddress { state: string; apply: string; consent: string }

const NO_STATE: DocumentReadingState = {
  is_ready: true, waiting_message: "", can_read_pictures: true, has_consent: false, consent_text_version: "", consent_history: [], readings: [],
};

export function useDocumentReading<ChangedRecord>(address: ReadingAddress) {
  const { data, refetchQuietly } = useFetch<DocumentReadingState>(address.state);
  /** The newest state a write answered with; it replaces what was loaded. */
  const [answered, setAnswered] = useState<DocumentReadingState | null>(null);
  const [result, setResult] = useState<DocumentResult | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState("");
  const state = answered ?? data ?? NO_STATE;
  const locks = useMemo(() => lockedRows(state.readings), [state.readings]);

  const attempt = useCallback(async <T,>(fallback: string, action: () => Promise<T>): Promise<T | null> => {
    setIsBusy(true);
    setError("");
    try {
      return await action();
    } catch (err: unknown) {
      setError(parseApiError(err, fallback).message);
      return null;
    } finally {
      setIsBusy(false);
    }
  }, []);

  const read = useCallback(async (file: File, documentType: string, hasConsent: boolean) => {
    setResult(null);
    const found = await attempt(tr("Could not read this document. Please try again."), async () => {
      const body = new FormData();
      const toSend = await shrinkImageForUpload(file);
      body.append("file", toSend, toSend.name);
      body.append("document_type", documentType);
      body.append("has_consent", String(hasConsent));
      const answer = await clientApi.post<{ data: DocumentResult }>(address.state, body);
      return answer.data.data;
    });
    if (found) {
      setResult(found);
      refetchQuietly();   // the consent that was just given is on record now
      setAnswered(null);
    }
  }, [address.state, attempt, refetchQuietly]);

  const apply = useCallback(async (fields: string[]): Promise<AppliedReading<ChangedRecord> | null> => {
    if (!result) return null;
    const written = await attempt(tr("Could not fill in these details. Please try again."), async () => {
      const answer = await clientApi.post<{ data: AppliedReading<ChangedRecord> }>(address.apply, { token: result.token, fields_to_use: fields });
      return answer.data.data;
    });
    if (written) {
      setAnswered(written.reading);
      setResult(null);
    }
    return written;
  }, [address.apply, attempt, result]);

  const decideConsent = useCallback(async (action: "given" | "withdrawn") => {
    const answer = await attempt(tr("Could not record this. Please try again."), async () =>
      (await clientApi.post<{ data: DocumentReadingState }>(address.consent, { action })).data.data);
    if (answer) setAnswered(answer);
  }, [address.consent, attempt]);

  const reset = useCallback(() => { setResult(null); setError(""); }, []);

  /** After a save that corrected a detail read from a document: which fields are still locked is asked again. */
  const refresh = useCallback(() => { setAnswered(null); refetchQuietly(); }, [refetchQuietly]);

  return { state, locks, result, isBusy, error, read, apply, decideConsent, reset, refresh };
}
