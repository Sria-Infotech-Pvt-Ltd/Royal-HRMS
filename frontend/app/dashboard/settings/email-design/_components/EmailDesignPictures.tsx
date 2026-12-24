"use client"

import { useT } from "@/hooks/useI18n"

interface Props {
  bannerUrl: string | null
  footerUrl: string | null
  isBusy: boolean
  onRemove: (slot: "banner" | "footer") => void
}

/** The banner and footer pictures on the live design (they come from a saved design). Shown only when there are any. */
export default function EmailDesignPictures({ bannerUrl, footerUrl, isBusy, onRemove }: Props) {
  const t = useT()
  if (!bannerUrl && !footerUrl) return null
  const row = (slot: "banner" | "footer", url: string | null, label: string) => url && (
    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
      {/* eslint-disable-next-line @next/next/no-img-element -- a stored branding picture served by the file store */}
      <img src={url} alt={label} style={{ width: 120, height: 36, objectFit: "cover", objectPosition: "top", borderRadius: 6, border: "1px solid var(--outline-v)" }} />
      <span style={{ fontSize: 13, flex: 1 }}>{label}</span>
      <button type="button" className="btn btn-ghost btn-sm" disabled={isBusy} onClick={() => onRemove(slot)}><i className="ti ti-x" /> {t("Remove")}</button>
    </div>
  )
  return (
    <div style={{ display: "grid", gap: 8, padding: 12, marginBottom: 10, border: "1px solid var(--outline-v)", borderRadius: 12, background: "var(--bg-low)" }}>
      <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--on-variant)" }}>{t("Pictures in use")}</div>
      {row("banner", bannerUrl, t("Banner replaces the logo header"))}
      {row("footer", footerUrl, t("Footer replaces the footer text"))}
    </div>
  )
}
