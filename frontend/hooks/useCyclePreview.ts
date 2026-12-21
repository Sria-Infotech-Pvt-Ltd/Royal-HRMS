import { useCallback, useState } from "react"
import { useFetch } from "@/hooks/useFetch"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { tr } from "@/lib/i18n/tr"
import { apiMessage } from "@/lib/performanceHub"
import type { CyclePreview } from "@/types/performanceHub"

/** Who a cycle would include (worked out by the server from its eligibility rules), and launching it: one appraisal per
 *  eligible employee. Launching an active cycle again only adds employees who became eligible since. */
export function useCyclePreview(cycleId: string) {
  const preview = useFetch<CyclePreview>(API.performance.cyclePreview(cycleId))
  const [isLaunching, setIsLaunching] = useState(false)
  const [error, setError] = useState("")

  /** The number of appraisals added, or null when the launch was refused (the reason is in `error`). */
  const launch = useCallback(async (): Promise<number | null> => {
    setIsLaunching(true)
    setError("")
    try {
      const response = await clientApi.post<{ data: { added?: number } }>(API.performance.cycleLaunch(cycleId))
      return response.data.data?.added ?? 0
    } catch (failure: unknown) {
      setError(apiMessage(failure, tr("The cycle could not be launched.")))
      return null
    } finally {
      setIsLaunching(false)
    }
  }, [cycleId])

  return { data: preview.data, isLoading: preview.loading, loadError: preview.error ?? "", isLaunching, error, launch }
}
