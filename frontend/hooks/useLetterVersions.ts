import { useCallback } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { useFetch } from "@/hooks/useFetch"
import type { IssueOutcome, LetterData, LetterVersionsPayload } from "@/types/letter"

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

/** The saved versions of one letter: list them, open an old one as a PDF, or bring one back as the newest version. */
export function useLetterVersions(letterId: string) {
  const list = useFetch<LetterVersionsPayload>(API.settings.letterVersions(letterId))

  const view = useCallback(async (number: number): Promise<IssueOutcome> => {
    try {
      const version = await clientApi.get<{ data: { data: LetterData } }>(`${API.settings.letterVersions(letterId)}${number}/`)
      const pdf = await clientApi.post<Blob>(API.settings.letterPreview, { template_id: letterId, data: version.data.data.data }, { responseType: "blob" })
      const url = URL.createObjectURL(pdf.data)
      window.open(url, "_blank", "noopener")
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
      return { isOk: true, message: "" }
    } catch (error) {
      return { isOk: false, message: messageFrom(error, "That version could not be opened.") }
    }
  }, [letterId])

  const restore = useCallback(async (number: number): Promise<IssueOutcome> => {
    try {
      await clientApi.post(API.settings.letterRestore(letterId, number))
      list.refetch()
      return { isOk: true, message: "" }
    } catch (error) {
      return { isOk: false, message: messageFrom(error, "That version could not be restored.") }
    }
  }, [letterId, list])

  return { payload: list.data, isLoading: list.loading, error: list.error, view, restore }
}
