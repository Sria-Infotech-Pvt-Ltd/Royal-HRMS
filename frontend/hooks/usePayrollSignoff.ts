"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { PendingSignoffCycle } from "@/types/payroll";

export interface PayrollSignoffCounts {
  /** Payroll cycles waiting on attendance sign-off that this person can see. */
  waiting: number | null;
  /** Those that need this person's own sign-off now. */
  mine: number | null;
}

const UNKNOWN: PayrollSignoffCounts = { waiting: null, mine: null };

/** Counts for the My Approvals overview. Both null while loading, when not enabled, or when the list could not be read, so the
 *  card says the counts are inside the tab instead of showing a wrong zero. */
export function usePayrollSignoffPending(isEnabled: boolean): PayrollSignoffCounts {
  const { data } = useFetch<PendingSignoffCycle[]>(isEnabled ? API.payroll.pendingApprovalCycles : null);
  if (!isEnabled || !Array.isArray(data)) return UNKNOWN;
  return { waiting: data.length, mine: data.filter(cycle => cycle.awaits_me).length };
}
