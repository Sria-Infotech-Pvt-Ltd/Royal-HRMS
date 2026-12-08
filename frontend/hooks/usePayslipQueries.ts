"use client";

// Payslip queries. An employee checks a dispatched payslip: confirms it ("Looks correct") or raises a query to HR during the
// query window. Branch HR / branch admins and payroll admins answer the queries in their scope (Approvals > Payslip Queries);
// the server decides whose queries each person sees (backend apps/payroll/payslip_queries.py).

import { useCallback, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { tr } from "@/lib/i18n/tr";
import type { PayslipQuery } from "@/types/payroll";

interface PagedResponse<T> { results: T[]; count: number; }

export type PayslipQueryFilter = "open" | "resolved" | "all";

/** The longest query or answer the server accepts (apps/payroll/views/payslip_queries.py MAX_TEXT_LENGTH). */
export const MAX_QUERY_TEXT = 2000;

/** The signed-in employee's own queries on one payslip, newest first. */
export function useMyPayslipQueries(payslipId: string | null) {
  return useFetch<PagedResponse<PayslipQuery>>(
    payslipId ? `${API.payroll.queries}?mine=1&payslip=${encodeURIComponent(payslipId)}` : null,
  );
}

/** The queries this person answers, open ones first. */
export function usePayslipQueryQueue(filter: PayslipQueryFilter, page: number) {
  return useFetch<PagedResponse<PayslipQuery>>(`${API.payroll.queries}?status=${filter}&page=${page}`);
}

/** Runs one request, keeping its busy flag and the server's refusal message; onDone runs after the server accepted it. */
function useAction(onDone: () => void) {
  const [isSaving, setIsSaving] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const run = useCallback(async (request: () => Promise<unknown>): Promise<boolean> => {
    setIsSaving(true);
    setActionError(null);
    try {
      await request();
      onDone();
      return true;
    } catch (error: unknown) {
      setActionError((error as { message?: string })?.message ?? tr("Something went wrong. Please try again."));
      return false;
    } finally {
      setIsSaving(false);
    }
  }, [onDone]);
  return { run, isSaving, actionError };
}

/** An employee confirming their payslip, or raising a query on it. */
export function usePayslipActions(payslipId: string | null, onDone: () => void) {
  const { run, isSaving, actionError } = useAction(onDone);
  const acknowledge = useCallback(
    () => (payslipId ? run(() => clientApi.post(API.payroll.acknowledgePayslip(payslipId))) : Promise.resolve(false)),
    [payslipId, run],
  );
  const raiseQuery = useCallback(
    (description: string) => (payslipId
      ? run(() => clientApi.post(API.payroll.queries, { payslip: payslipId, description: description.trim() }))
      : Promise.resolve(false)),
    [payslipId, run],
  );
  return { acknowledge, raiseQuery, isSaving, actionError };
}

/** Answering a query from the queue. */
export function useAnswerPayslipQuery(onAnswered: () => void) {
  const { run, isSaving, actionError } = useAction(onAnswered);
  const answer = useCallback(
    (queryId: string, note: string) => run(() => clientApi.post(API.payroll.resolveQuery(queryId), { resolution_note: note.trim() })),
    [run],
  );
  return { answer, isSaving, actionError };
}
