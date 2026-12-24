import { useEffect, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"

/** One letter drawn as the real PDF by the server (made-up values, never a real person's details), optionally on a chosen page design.
 *  Returns a browser address for an iframe, and frees it when the preview closes. */
export function useLetterPdfPreview(letterId: string, pageDesignId?: string) {
  const [url, setUrl] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setLoading] = useState(true)

  useEffect(() => {
    let isCurrent = true
    let address = ""
    setLoading(true); setError(null); setUrl("")
    clientApi.post<Blob>(API.settings.letterPreview, { template_id: letterId, page_design_id: pageDesignId ?? "" }, { responseType: "blob" })
      .then(response => {
        if (!isCurrent) return
        address = URL.createObjectURL(response.data)
        setUrl(address)
      })
      .catch(() => { if (isCurrent) setError("The preview could not be drawn. Open the letter to check it for a mistake.") })
      .finally(() => { if (isCurrent) setLoading(false) })
    return () => { isCurrent = false; if (address) URL.revokeObjectURL(address) }
  }, [letterId, pageDesignId])

  return { url, error, isLoading }
}
