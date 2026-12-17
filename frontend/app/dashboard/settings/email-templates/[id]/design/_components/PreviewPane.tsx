"use client"

import { useT } from "@/hooks/useI18n"
import type { PreviewDevice } from "@/types/emailLayout"

interface Props {
  html: string
  error: string | null
  isLoading: boolean
  device: PreviewDevice
}

/** Shows the server-rendered email, exactly as it will be sent, in a sandboxed frame. */
export default function PreviewPane({ html, error, isLoading, device }: Props) {
  const t = useT()
  return (
    <div style={{ background: "var(--surface-v, #f1f2f6)", borderRadius: 12, padding: 12, minHeight: 480, display: "flex", justifyContent: "center", position: "relative" }}>
      {error ? <div role="alert" style={{ color: "var(--error)", fontSize: 13 }}>{error}</div> : (
        <iframe title={t("Email preview")} sandbox="" srcDoc={html}
          style={{ width: device === "phone" ? 390 : "100%", maxWidth: "100%", height: "calc(100vh - 190px)", minHeight: 480, border: "1px solid var(--outline-v)", borderRadius: device === "phone" ? 24 : 8, background: "#fff", opacity: isLoading ? 0.6 : 1, transition: "opacity .15s" }} />
      )}
    </div>
  )
}
