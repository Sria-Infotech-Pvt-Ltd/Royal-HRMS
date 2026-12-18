import { useCallback, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import type { PdfPagePreview } from "@/types/letter"

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

export interface PdfAreas {
  /** Share of the page height (0 to 0.5) taken by the banner at the top; 0 means no banner. */
  banner: number
  /** Share of the page height (0 to 0.5) taken by the footer at the bottom; 0 means no footer. */
  footer: number
}

/** Draws a PDF's first page, then makes a page design from its banner and footer. */
export function usePdfImport() {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<PdfPagePreview | null>(null)
  const [isBusy, setIsBusy] = useState(false)
  const [error, setError] = useState("")

  const choose = useCallback(async (picked: File) => {
    setIsBusy(true); setError("")
    try {
      const form = new FormData()
      form.append("file", picked)
      const response = await clientApi.post(API.settings.letterPdfPreview, form)
      setFile(picked); setPreview(response.data.data as PdfPagePreview)
    } catch (caught) {
      setError(messageFrom(caught, "Could not read the PDF."))
    } finally { setIsBusy(false) }
  }, [])

  const create = useCallback(async (name: string, areas: PdfAreas, footerBg: string): Promise<boolean> => {
    if (!file) return false
    setIsBusy(true); setError("")
    try {
      const form = new FormData()
      form.append("file", file); form.append("name", name); form.append("footer_bg", footerBg)
      if (areas.banner > 0) form.append("banner", JSON.stringify({ x: 0, y: 0, w: 1, h: areas.banner }))
      if (areas.footer > 0) form.append("footer", JSON.stringify({ x: 0, y: 1 - areas.footer, w: 1, h: areas.footer }))
      await clientApi.post(API.settings.letterPageDesignFromPdf, form)
      return true
    } catch (caught) {
      setError(messageFrom(caught, "Could not create the page design."))
      return false
    } finally { setIsBusy(false) }
  }, [file])

  return { preview, isBusy, error, choose, create }
}
