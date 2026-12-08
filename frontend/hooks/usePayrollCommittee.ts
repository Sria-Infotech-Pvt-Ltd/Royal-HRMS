"use client";

// Data for the payroll committee (L1) review: the queue of payrolls to review, one cycle's review status, and a member's decision.

import { useCallback, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import type { CommitteeDecisionChoice, CommitteeQueueItem, CommitteeStatus } from "@/types/payrollCommittee";

interface PagedResponse<T> { results: T[]; count: number; }

export function useCommitteeQueue() {
  return useFetch<PagedResponse<CommitteeQueueItem>>(API.payroll.committeePending);
}

export function useCommitteeStatus(cycleId: string | null) {
  return useFetch<CommitteeStatus>(cycleId ? API.payroll.committeeStatus(cycleId) : null);
}

/** Records the signed-in member's decision on one cycle; onDecided runs after the server accepted it (to refetch). */
export function useCommitteeDecision(cycleId: string | null, onDecided: (message: string) => void) {
  const t = useT();
  const [isDeciding, setIsDeciding] = useState(false);
  const [decideError, setDecideError] = useState<string | null>(null);

  const decide = useCallback(async (decision: CommitteeDecisionChoice, note: string) => {
    if (!cycleId) return;
    setIsDeciding(true);
    setDecideError(null);
    try {
      const response = await clientApi.post(API.payroll.committeeDecide(cycleId), { decision, note: note.trim() });
      onDecided((response.data as { message?: string })?.message ?? "");
    } catch (error: unknown) {
      setDecideError((error as { message?: string })?.message ?? t("Could not record your decision. Please try again."));
    } finally {
      setIsDeciding(false);
    }
  }, [cycleId, onDecided, t]);

  return { decide, isDeciding, decideError, clearDecideError: () => setDecideError(null) };
}
