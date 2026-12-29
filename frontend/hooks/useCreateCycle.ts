import { useCallback, useState } from "react"
import { useFetch } from "@/hooks/useFetch"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { tr } from "@/lib/i18n/tr"
import { EMPTY_CYCLE_FORM, cyclePayload, type CycleForm } from "@/lib/appraisalCycleForm"
import { apiMessage } from "@/lib/performanceHub"
import type { ApiCycle, PaginatedResponse, ReviewTemplate } from "@/types/performanceHub"

/** The New review cycle form: its values, the active templates to choose from, and saving the cycle as a draft. */
export function useCreateCycle() {
  const [form, setForm] = useState<CycleForm>(EMPTY_CYCLE_FORM)
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState("")
  const templates = useFetch<PaginatedResponse<ReviewTemplate>>(`${API.performance.templates}?page_size=100`)

  const update = useCallback((patch: Partial<CycleForm>) => setForm(previous => ({ ...previous, ...patch })), [])

  /** The saved draft, or null when the server refused it (its reason is in `error`). */
  const save = useCallback(async (): Promise<ApiCycle | null> => {
    setIsSaving(true)
    setError("")
    try {
      const response = await clientApi.post<{ data: ApiCycle }>(API.performance.cycles, cyclePayload(form))
      return response.data.data
    } catch (failure: unknown) {
      setError(apiMessage(failure, tr("Failed to create review cycle.")))
      return null
    } finally {
      setIsSaving(false)
    }
  }, [form])

  return {
    form, update, save, isSaving, error,
    templateList: templates,
    templates: (templates.data?.results ?? []).filter(template => template.is_active),
  }
}
