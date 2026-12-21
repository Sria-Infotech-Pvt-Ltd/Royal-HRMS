import { useState } from "react"
import { useFetch } from "@/hooks/useFetch"
import { API } from "@/lib/api/endpoints"
import type { AppraisalRow, PaginatedResponse } from "@/types/performanceHub"

const PAGE_SIZE = 20

/** Appraisals waiting for something only the signed-in user can do: approve, decide an increment or promotion, or apply
 *  an approved increment to the salary. The server works out the list from the user's permissions and scope. */
export function useApprovalQueue(isEnabled: boolean) {
  const [page, setPage] = useState(1)
  const queue = useFetch<PaginatedResponse<AppraisalRow>>(isEnabled ? `${API.performance.approvalQueue}?page=${page}&page_size=${PAGE_SIZE}` : null)
  return { data: queue.data, isLoading: queue.loading, error: queue.error ?? "", page, setPage, reload: queue.refetch }
}
