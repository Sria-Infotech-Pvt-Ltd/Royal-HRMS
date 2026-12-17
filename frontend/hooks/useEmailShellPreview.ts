import { useEffect, useRef, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { buildEmailPreview, type CompanyInfo } from "@/lib/emailPreview"

const DELAY_MS = 250

/**
 * The full mail (company header, saved Email Design, footer) around a template body, for the previews shown while someone picks a
 * template. It is drawn by the server, so it always matches what is really sent. Until the server answers, or if it cannot, the older
 * on-screen look is shown so the preview is never blank. A slower, older answer never replaces a newer one.
 */
export function useEmailShellPreview(body: string, company: CompanyInfo | null): string {
  const [served, setServed] = useState<{ body: string; html: string } | null>(null)
  const latest = useRef(0)

  useEffect(() => {
    if (!body) return
    const ticket = ++latest.current
    const timer = setTimeout(async () => {
      try {
        const response = await clientApi.post<{ data?: { html?: string } }>(API.settings.emailTemplateShellPreview, { body })
        const html = response.data?.data?.html
        if (ticket === latest.current && html) setServed({ body, html })
      } catch {
        // keep the on-screen fallback
      }
    }, DELAY_MS)
    return () => clearTimeout(timer)
  }, [body])

  if (!body) return ""
  return served && served.body === body ? served.html : buildEmailPreview(body, company)
}
