import { tr } from "@/lib/i18n/tr"
import { useCallback, useState } from "react"
import { useFetch } from "@/hooks/useFetch"
import { useDebouncedValue } from "@/hooks/useDebouncedValue"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { EMPTY_FILTERS, apiMessage, queueQuery } from "@/lib/performanceHub"
import type { ApiCycle, HrQueueData, HubFilters, PaginatedResponse } from "@/types/performanceHub"

export const QUEUE_PAGE_SIZE = 20

interface BranchOption { id: number; branch_name: string }

/**
 * Everything the HR Performance hub shows: real counts and one page of appraisals for the chosen filters (all worked out by
 * the server, over the employees in the user's scope), every review cycle, and closing a cycle. A refused change is
 * reported, not swallowed.
 */
export function usePerformanceHub() {
  const [filters, setFilters] = useState<HubFilters>(EMPTY_FILTERS)
  const search = useDebouncedValue(filters.search)
  const queue = useFetch<HrQueueData>(`${API.performance.hrQueue}?${queueQuery({ ...filters, search }, QUEUE_PAGE_SIZE)}`)
  const cycles = useFetch<PaginatedResponse<ApiCycle>>(`${API.performance.cycles}?page_size=100`)
  // The branch list endpoint caps page_size at 50.
  const branches = useFetch<BranchOption[] | PaginatedResponse<BranchOption>>(`${API.branches.list}?page_size=50`, { cache: true })
  const [busyId, setBusyId] = useState<string | null>(null)
  const [actionError, setActionError] = useState("")

  const { refetch: refetchQueue } = queue
  const { refetch: refetchCycles } = cycles
  const reload = useCallback(() => { refetchQueue(); refetchCycles() }, [refetchQueue, refetchCycles])

  /** Change some filters; any change other than the page itself goes back to page 1. */
  const updateFilters = useCallback((patch: Partial<HubFilters>) => {
    setFilters(previous => ({ ...previous, ...patch, page: patch.page ?? 1 }))
  }, [])

  const closeCycle = useCallback(async (id: string) => {
    setBusyId(id)
    setActionError("")
    try {
      await clientApi.patch(API.performance.cycleDetail(id), { status: "closed" })
      reload()
    } catch (error: unknown) {
      setActionError(apiMessage(error, tr("Could not close the cycle.")))
    } finally {
      setBusyId(null)
    }
  }, [reload])

  const branchRows = branches.data
  return {
    data: queue.data,
    cycles: cycles.data?.results ?? [],
    branches: Array.isArray(branchRows) ? branchRows : (branchRows?.results ?? []),
    branchList: branches,
    filters,
    updateFilters,
    clearFilters: () => setFilters(EMPTY_FILTERS),
    isLoading: queue.loading || cycles.loading,
    error: queue.error || cycles.error || "",
    actionError,
    clearActionError: () => setActionError(""),
    busyId,
    closeCycle,
    reload,
  }
}
