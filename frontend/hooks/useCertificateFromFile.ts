import { useCallback, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"

/** Makes a certificate design from an uploaded PDF, PNG or JPEG: the file becomes the full-page artwork. */
export function useCertificateFromFile() {
  const [isBusy, setIsBusy] = useState(false)
  const [error, setError] = useState("")

  const create = useCallback(async (file: File, name: string): Promise<boolean> => {
    setIsBusy(true); setError("")
    try {
      const form = new FormData()
      form.append("file", file); form.append("name", name)
      await clientApi.post(API.settings.letterCertificateFromFile, form)
      return true
    } catch (caught) {
      setError((caught as { response?: { data?: { message?: string } } })?.response?.data?.message ?? "Could not create the certificate design.")
      return false
    } finally { setIsBusy(false) }
  }, [])

  return { isBusy, error, create }
}
