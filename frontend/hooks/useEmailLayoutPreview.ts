import { useEffect, useRef, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import type { LayoutDesign, PreviewMode } from "@/types/emailLayout"

const DELAY_MS = 350

/** The design as a real mail would be drawn (by the server, so it matches what is delivered), refreshed shortly after each change. */
export function useEmailLayoutPreview(templateId: number, design: LayoutDesign | null, mode: PreviewMode) {
  const [html, setHtml] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setLoading] = useState(false)
  const latest = useRef(0)

  useEffect(() => {
    if (!design) return
    const ticket = ++latest.current
    const timer = setTimeout(async () => {
      setLoading(true)
      try {
        const response = await clientApi.post<{ data: { html: string } }>(API.settings.emailLayoutPreview, { template_id: templateId, data: design, mode })
        if (ticket === latest.current) { setHtml(response.data.data.html); setError(null) }
      } catch (caught) {
        const message = (caught as { response?: { data?: { message?: string } } })?.response?.data?.message
        if (ticket === latest.current) setError(message ?? "The preview could not be drawn.")
      } finally {
        if (ticket === latest.current) setLoading(false)
      }
    }, DELAY_MS)
    return () => clearTimeout(timer)
  }, [templateId, design, mode])

  return { html, error, isLoading }
}
