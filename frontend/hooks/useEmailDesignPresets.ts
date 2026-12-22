import { useCallback, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { useFetch } from "@/hooks/useFetch"
import type { EmailDesignPreset } from "@/types/emailDesign"

export interface PresetOutcome { isOk: boolean; message: string }

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

/** The saved email designs, and what can be done to one: make it the default for every mail, or delete it. */
export function useEmailDesignPresets(onDefaultChanged: () => void) {
  const list = useFetch<EmailDesignPreset[]>(API.settings.emailDesignPresets)
  const [busyId, setBusyId] = useState<string | null>(null)

  const run = useCallback(async (id: string, job: () => Promise<string>, failure: string): Promise<PresetOutcome> => {
    setBusyId(id)
    try {
      const message = await job()
      list.refetch()
      return { isOk: true, message }
    } catch (caught: unknown) {
      return { isOk: false, message: messageFrom(caught, failure) }
    } finally { setBusyId(null) }
  }, [list])

  const makeDefault = useCallback((id: string) => run(id, async () => {
    const { data } = await clientApi.post<{ message: string }>(API.settings.emailDesignPresetDefault(id), {})
    onDefaultChanged()
    return data.message
  }, "Could not make this the default design."), [run, onDefaultChanged])

  const remove = useCallback((id: string) => run(id, async () => {
    const { data } = await clientApi.delete<{ message: string }>(API.settings.emailDesignPreset(id))
    return data.message
  }, "Could not delete the design."), [run])

  return { presets: list.data ?? [], isLoading: list.loading, reload: list.refetch, busyId, makeDefault, remove }
}
