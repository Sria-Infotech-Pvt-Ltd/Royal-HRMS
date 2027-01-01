"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { AutomaticApprovers } from "@/types/approvers";

interface HirePlacement { position: string; branch: string; /** The dotted-line manager chosen for the hire: they approve first. */ dottedLineManager?: string }

/** Who a new hire's reporting manager, L1 and L2 will be (the server decides, from the organisation chart). Null until a position is
 * known or while it is being looked up. */
export function useApproverPreview({ position, branch, dottedLineManager }: HirePlacement): AutomaticApprovers | null {
  const params = new URLSearchParams({ position, branch });
  if (dottedLineManager) params.set("dotted_line", dottedLineManager);
  const { data } = useFetch<AutomaticApprovers>(position ? `${API.employees.approverPreview}?${params.toString()}` : null);
  return data;
}
