"use client";

// One Payroll Entry (a bulk run in shadow mode): its progress, its failed employees, and the pre-run report. While slips are
// being created the entry is read again every few seconds, so the progress bar moves without the person reloading.

import { useEffect, useMemo } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useSetupSend } from "@/hooks/usePayrollSetup";
import { rowsOf } from "@/lib/listResponse";
import { API } from "@/lib/api/endpoints";
import type { EntryFailure, EntryRequest, Paged, PayrollEntry, PreRunReport } from "@/types/payrollSetup";

const POLL_MS = 3000;

export function usePayrollEntry(entryId: string | null) {
  const { data, loading, refetch } = useFetch<PayrollEntry>(entryId ? API.payroll.setup.entry(entryId) : null);
  const failures = useFetch<Paged<EntryFailure>>(entryId ? `${API.payroll.setup.entryErrors(entryId)}?page_size=100` : null);
  const isRunning = data?.status === "creating";
  const { refetch: refetchFailures } = failures;

  useEffect(() => {
    if (!isRunning) return;
    const timer = window.setInterval(() => { refetch(); refetchFailures(); }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [isRunning, refetch, refetchFailures]);

  const failedRows = useMemo(() => rowsOf<EntryFailure>(failures.data), [failures.data]);
  const reload = () => { refetch(); refetchFailures(); };
  return { entry: data, loading, failedRows, reload };
}

/** The actions on entries. Each returns the outcome (ok / reasons) and never throws. */
export function usePayrollEntryActions() {
  const { send, isSending } = useSetupSend();
  return {
    isSending,
    check: (request: EntryRequest) => send<PreRunReport>("post", API.payroll.setup.entryValidate, request),
    create: (request: EntryRequest) => send<PayrollEntry>("post", API.payroll.setup.entries, request),
    run: (id: string, retryFailed: boolean) => send<PayrollEntry>("post", API.payroll.setup.entryRun(id), { retry_failed: retryFailed }),
    submit: (id: string, acknowledgeFailed: boolean) => send<PayrollEntry>("post", API.payroll.setup.entrySubmit(id), { acknowledge_failed: acknowledgeFailed }),
    cancel: (id: string, reason: string) => send<PayrollEntry>("post", API.payroll.setup.entryCancel(id), { reason }),
  };
}
