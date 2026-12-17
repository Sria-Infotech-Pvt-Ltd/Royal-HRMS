import { useEffect, useRef, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import type { LetterData } from "@/types/letter"

const DELAY_MS = 600

/** The letter as the real PDF (drawn by the server with made-up values), refreshed shortly after each change. Returns a browser address for an iframe. */
export function useLetterPreview(letterId: string, data: LetterData | null, pageDesignId: string | null) {
  const [url, setUrl] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setLoading] = useState(false)
  const latest = useRef(0)
  const current = useRef("")

  useEffect(() => {
    if (!data) return
    const ticket = ++latest.current
    const timer = setTimeout(async () => {
      setLoading(true)
      try {
        const response = await clientApi.post<Blob>(API.settings.letterPreview, { template_id: letterId, data, page_design_id: pageDesignId ?? "" }, { responseType: "blob" })
        if (ticket !== latest.current) return
        const next = URL.createObjectURL(response.data)
        if (current.current) URL.revokeObjectURL(current.current)
        current.current = next
        setUrl(next); setError(null)
      } catch {
        if (ticket === latest.current) setError("The preview could not be drawn. Check the letter for a mistake and try again.")
      } finally {
        if (ticket === latest.current) setLoading(false)
      }
    }, DELAY_MS)
    return () => clearTimeout(timer)
  }, [letterId, data, pageDesignId])

  useEffect(() => () => { if (current.current) URL.revokeObjectURL(current.current) }, [])

  return { url, error, isLoading }
}
