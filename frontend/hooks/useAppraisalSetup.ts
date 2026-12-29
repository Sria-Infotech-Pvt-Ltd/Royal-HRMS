import { useCallback, useState } from "react"
import { useFetch } from "@/hooks/useFetch"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { tr } from "@/lib/i18n/tr"
import { apiMessage } from "@/lib/performanceHub"
import type { PaginatedResponse, RatingScale, ReviewTemplate } from "@/types/performanceHub"

/** HR's appraisal configuration: the rating scales (ratings, categories, score and suggested increment ranges) and the
 *  review templates (sections and their weightage, which employees each applies to). The server validates every save. */
export function useAppraisalSetup(isEnabled: boolean) {
  const scales = useFetch<PaginatedResponse<RatingScale>>(isEnabled ? `${API.performance.ratingScales}?page_size=100` : null)
  const templates = useFetch<PaginatedResponse<ReviewTemplate>>(isEnabled ? `${API.performance.templates}?page_size=100` : null)
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState("")
  const { refetch: refetchScales } = scales
  const { refetch: refetchTemplates } = templates

  const save = useCallback(async (kind: "scale" | "template", id: string | null, body: object): Promise<boolean> => {
    setIsSaving(true)
    setError("")
    try {
      if (kind === "scale") {
        await (id ? clientApi.patch(API.performance.ratingScaleDetail(id), body) : clientApi.post(API.performance.ratingScales, body))
        refetchScales()
      } else {
        await (id ? clientApi.patch(API.performance.templateDetail(id), body) : clientApi.post(API.performance.templates, body))
        refetchTemplates()
      }
      return true
    } catch (failure: unknown) {
      setError(apiMessage(failure, tr("The settings could not be saved.")))
      return false
    } finally {
      setIsSaving(false)
    }
  }, [refetchScales, refetchTemplates])

  return {
    scales: scales.data?.results ?? [],
    scaleList: scales,
    templates: templates.data?.results ?? [],
    isLoading: scales.loading || templates.loading,
    loadError: scales.error || templates.error || "",
    isSaving, error, clearError: () => setError(""), save,
  }
}

export type AppraisalSetupState = ReturnType<typeof useAppraisalSetup>
