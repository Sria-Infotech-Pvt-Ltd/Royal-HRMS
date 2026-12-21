import { useFetch } from "@/hooks/useFetch"
import { API } from "@/lib/api/endpoints"
import type { AppraisalReview } from "@/types/appraisal"
import type { PaginatedResponse } from "@/types/performanceHub"

/** The appraisals the signed-in user reviews in the active cycles (their direct reports, and anyone HR assigned to
 *  them). The server pages the list at up to 100 a page; a team is one page in practice. */
export function useTeamReviews() {
  const team = useFetch<PaginatedResponse<AppraisalReview>>(`${API.performance.teamReviews}?page_size=100`)
  return { reviews: team.data?.results ?? [], total: team.data?.count ?? 0, isLoading: team.loading, error: team.error ?? "", reload: team.refetch }
}
