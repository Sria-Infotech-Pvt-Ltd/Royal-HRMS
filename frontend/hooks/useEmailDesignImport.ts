import { useCallback, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import type { EmailImportPreview } from "@/types/emailDesign"

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

export interface ImportChoice {
  name: string
  accent: string
  hero: string
  /** Image or PDF: the share (0 to 0.4) of the page height taken by the banner at the top and the footer at the bottom; 0 means none. */
  bannerShare: number
  footerShare: number
  /** Word file: the number of the picture to use, or null for none. */
  bannerPicture: number | null
  footerPicture: number | null
}

/** Reads an image, PDF or Word file for the import screen, then makes a saved email design from the pieces the person marked. */
export function useEmailDesignImport() {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<EmailImportPreview | null>(null)
  const [isBusy, setIsBusy] = useState(false)
  const [error, setError] = useState("")

  const choose = useCallback(async (picked: File) => {
    setIsBusy(true); setError("")
    try {
      const form = new FormData()
      form.append("file", picked)
      const response = await clientApi.post<{ data: EmailImportPreview }>(API.settings.emailDesignImportPreview, form)
      setFile(picked); setPreview(response.data.data)
    } catch (caught) {
      setFile(null); setPreview(null)
      setError(messageFrom(caught, "Could not read the file."))
    } finally { setIsBusy(false) }
  }, [])

  const create = useCallback(async (choice: ImportChoice): Promise<boolean> => {
    if (!file || !preview) return false
    setIsBusy(true); setError("")
    try {
      const form = new FormData()
      form.append("file", file); form.append("name", choice.name); form.append("accent", choice.accent); form.append("hero", choice.hero)
      if (preview.kind === "docx") {
        if (choice.bannerPicture !== null) form.append("banner_picture", String(choice.bannerPicture))
        if (choice.footerPicture !== null) form.append("footer_picture", String(choice.footerPicture))
      } else {
        if (choice.bannerShare > 0) form.append("banner", JSON.stringify({ x: 0, y: 0, w: 1, h: choice.bannerShare }))
        if (choice.footerShare > 0) form.append("footer", JSON.stringify({ x: 0, y: 1 - choice.footerShare, w: 1, h: choice.footerShare }))
      }
      await clientApi.post(API.settings.emailDesignImport, form)
      return true
    } catch (caught) {
      setError(messageFrom(caught, "Could not save the design."))
      return false
    } finally { setIsBusy(false) }
  }, [file, preview])

  return { preview, isBusy, error, choose, create }
}
