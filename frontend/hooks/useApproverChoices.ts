"use client";

import { useApproverOptions } from "@/hooks/useApproverOptions";

/** The two lists to choose from, in one place: exactly the people the server accepts as dotted-line manager and as HR approver. */
export function useApproverChoices(employeeId?: string) {
  const dottedLine = useApproverOptions("dotted_line", employeeId);
  const hrPartners = useApproverOptions("l2", employeeId);
  return {
    dottedLine: dottedLine.options,
    hrPartners: hrPartners.options,
    /** How each list is doing, for the "(+) Add" when nobody can be chosen yet. */
    lists: { dottedLine, hrPartners },
    rule: dottedLine.rule,
    loading: dottedLine.loading || hrPartners.loading,
    failed: Boolean(dottedLine.error || hrPartners.error),
  };
}
