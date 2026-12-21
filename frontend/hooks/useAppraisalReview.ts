import { useCallback, useState } from "react"
import { useFetch } from "@/hooks/useFetch"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { tr } from "@/lib/i18n/tr"
import { apiMessage } from "@/lib/performanceHub"
import type { AppraisalReview } from "@/types/appraisal"

type Method = "post" | "patch" | "delete"

/**
 * One appraisal, as the signed-in user may see it, and a single way to take a step on it. Every step reloads the appraisal,
 * so its status, allowed actions and history always come from the server; a refused step keeps the server's reason.
 */
export function useAppraisalReview(id: string | null) {
  const review = useFetch<AppraisalReview>(id ? API.performance.reviewDetail(id) : null)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const { refetch } = review

  /** Send one request; true when the server accepted it. `key` names the step so only its button shows progress. */
  const send = useCallback(async (key: string, method: Method, url: string, body?: object): Promise<boolean> => {
    setBusy(key)
    setError("")
    try {
      if (method === "delete") await clientApi.delete(url)
      else await clientApi[method](url, body ?? {})
      refetch()
      return true
    } catch (failure: unknown) {
      setError(apiMessage(failure, tr("This step could not be completed. Please try again.")))
      return false
    } finally {
      setBusy("")
    }
  }, [refetch])

  return {
    review: review.data,
    isLoading: review.loading && !review.data,
    loadError: review.error ?? "",
    busy,
    error,
    clearError: () => setError(""),
    send,
    reload: refetch,
  }
}

export type AppraisalReviewState = ReturnType<typeof useAppraisalReview>
