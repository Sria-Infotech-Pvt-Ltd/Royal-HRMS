"use client";

// Data and changes for the Payroll setup screens (new engine). Lists come through useFetch; changes go through one
// `send` that returns either the saved record or the reasons it was refused (field messages and, for submit/check, the
// full list of structure problems), so each tab only renders.

import { useCallback, useEffect, useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { parseApiError } from "@/lib/apiError";
import { rowsOf } from "@/lib/listResponse";
import { tr } from "@/lib/i18n/tr";
import { API } from "@/lib/api/endpoints";
import { downloadBlob, filenameFromDisposition } from "@/lib/downloadBlob";
import type { FormulaCheck, Paged } from "@/types/payrollSetup";

export interface SendResult<T> {
  ok: boolean;
  data: T | null;
  message: string;
  fieldErrors: Record<string, string>;
  problems: string[];
}

type Method = "post" | "patch" | "put";

function problemsOf(err: unknown): string[] {
  const data = (err as { response?: { data?: { data?: { problems?: unknown } } } })?.response?.data?.data;
  return Array.isArray(data?.problems) ? data.problems.filter((item): item is string => typeof item === "string") : [];
}

/** One list from the setup API (first 100 rows; the setup lists are small). */
export function useSetupList<T>(url: string, query: Record<string, string> = {}) {
  const search = new URLSearchParams({ page_size: "100", ...query }).toString();
  const { data, loading, error, refetch } = useFetch<Paged<T>>(`${url}?${search}`);
  const rows = useMemo(() => rowsOf<T>(data), [data]);
  return { rows, count: data?.count ?? rows.length, loading, error, refetch };
}

/** Sends a change and reports the outcome without throwing. `isSending` is true while a request is in flight. */
export function useSetupSend() {
  const [isSending, setIsSending] = useState(false);
  const send = useCallback(async <T,>(method: Method, url: string, body?: unknown): Promise<SendResult<T>> => {
    setIsSending(true);
    try {
      const response = await clientApi[method]<{ data: T; message: string }>(url, body ?? {});
      return { ok: true, data: response.data.data, message: response.data.message, fieldErrors: {}, problems: [] };
    } catch (err: unknown) {
      const parsed = parseApiError(err, tr("Could not save. Please try again."));
      return { ok: false, data: null, message: parsed.message, fieldErrors: parsed.fieldErrors, problems: problemsOf(err) };
    } finally {
      setIsSending(false);
    }
  }, []);
  return { send, isSending };
}

/** Checks a formula or condition on the server as it is typed (debounced). Blank text is "nothing to check". */
export function useFormulaCheck(expression: string, known: string[], delayMs = 400) {
  const [result, setResult] = useState<FormulaCheck | null>(null);
  const knownKey = known.join(",");
  useEffect(() => {
    const text = expression.trim();
    if (!text) { setResult(null); return; }
    let isCurrent = true;
    const timer = window.setTimeout(() => {
      clientApi.post<{ data: FormulaCheck }>(API.payroll.setup.formulaCheck, { expression: text, known: knownKey ? knownKey.split(",") : [] })
        .then(response => { if (isCurrent) setResult(response.data.data); })
        .catch(() => { if (isCurrent) setResult(null); });
    }, delayMs);
    return () => { isCurrent = false; window.clearTimeout(timer); };
  }, [expression, knownKey, delayMs]);
  return result;
}

interface EmployeeRow { uuid: string; employee_id: string; full_name: string }

/** Active employees as picker options (value = database id): code and name only, readable with payroll.view. */
export function useEmployeeOptions() {
  const { data } = useFetch<{ results: EmployeeRow[] }>(`${API.payroll.setup.employeeOptions}?page_size=100`);
  return useMemo(() => rowsOf<EmployeeRow>(data).map(person => ({ value: person.uuid, label: `${person.full_name} (${person.employee_id})` })), [data]);
}

/** Downloads a file (PDF / CSV) from the setup API with the signed-in session. Returns an error message or "". */
export function useSetupDownload() {
  const [isDownloading, setIsDownloading] = useState(false);
  const download = useCallback(async (url: string, fallbackName: string, params?: Record<string, string>): Promise<string> => {
    setIsDownloading(true);
    try {
      const response = await clientApi.get<Blob>(url, { responseType: "blob", params });
      downloadBlob(response.data, filenameFromDisposition(response.headers["content-disposition"], fallbackName));
      return "";
    } catch (err: unknown) {
      return parseApiError(err, tr("Could not download the file.")).message;
    } finally {
      setIsDownloading(false);
    }
  }, []);
  return { download, isDownloading };
}
