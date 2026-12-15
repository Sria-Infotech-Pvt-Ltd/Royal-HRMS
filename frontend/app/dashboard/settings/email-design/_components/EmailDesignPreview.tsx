"use client"

import { useState } from "react"
import { useT } from "@/hooks/useI18n"

interface EmailDesignPreviewProps {
  html: string
  subject: string
  isLoading: boolean
}

const WIDTHS = { desktop: 700, phone: 390 } as const

/** The mail as it will look, drawn in a sandboxed frame (no scripts run), with a desktop / phone switch. */
export default function EmailDesignPreview({ html, subject, isLoading }: EmailDesignPreviewProps) {
  const t = useT()
  const [device, setDevice] = useState<keyof typeof WIDTHS>("desktop")
  return (
    <section className="card" aria-label={t("Preview")} style={{ padding: 0, overflow: "hidden" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, padding: "12px 16px", borderBottom: "1px solid var(--border)" }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 12, color: "var(--text-3)" }}>{t("Subject")}</div>
          <div style={{ fontSize: 14, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{subject || "…"}</div>
        </div>
        <div role="group" aria-label={t("Preview size")} style={{ display: "flex", gap: 6, flexShrink: 0 }}>
          <button type="button" className={`btn btn-sm ${device === "desktop" ? "btn-filled" : "btn-ghost"}`} aria-pressed={device === "desktop"} onClick={() => setDevice("desktop")}>
            <i className="ti ti-device-desktop" /> {t("Desktop")}
          </button>
          <button type="button" className={`btn btn-sm ${device === "phone" ? "btn-filled" : "btn-ghost"}`} aria-pressed={device === "phone"} onClick={() => setDevice("phone")}>
            <i className="ti ti-device-mobile" /> {t("Phone")}
          </button>
        </div>
      </div>
      <div style={{ background: "#eef0f7", padding: 12, opacity: isLoading ? 0.6 : 1, transition: "opacity 0.15s", overflowX: "auto" }}>
        <iframe
          title={t("Email preview")}
          sandbox=""
          srcDoc={html}
          style={{ display: "block", margin: "0 auto", width: WIDTHS[device], maxWidth: "100%", height: 720, border: 0, background: "#fff", borderRadius: 8 }}
        />
      </div>
    </section>
  )
}
