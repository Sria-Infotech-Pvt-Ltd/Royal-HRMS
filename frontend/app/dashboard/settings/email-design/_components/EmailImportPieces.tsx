"use client"

import { useT } from "@/hooks/useI18n"
import type { EmailImportPreview } from "@/types/emailDesign"

const SHADE = "rgba(37, 99, 235, 0.28)"
const MAX_SHARE_PERCENT = 40

interface Props {
  preview: EmailImportPreview
  bannerShare: number
  footerShare: number
  bannerPicture: number | null
  footerPicture: number | null
  onBannerShare: (percent: number) => void
  onFooterShare: (percent: number) => void
  onBannerPicture: (index: number | null) => void
  onFooterPicture: (index: number | null) => void
}

/** Where the banner and footer come from: marked on the page of an image or PDF, or picked from the pictures inside a Word file. */
export default function EmailImportPieces(props: Props) {
  const t = useT()
  const { preview } = props
  const slider = (label: string, value: number, change: (next: number) => void) => (
    <label style={{ display: "block", fontSize: 13, marginBottom: 10 }}>
      {label}: <strong>{value > 0 ? `${value}%` : t("None")}</strong>
      <input type="range" min={0} max={MAX_SHARE_PERCENT} value={value} onChange={event => change(Number(event.target.value))} style={{ width: "100%" }} />
    </label>
  )

  if (preview.kind === "docx") {
    const choose = (label: string, picked: number | null, change: (index: number | null) => void) => (
      <div style={{ marginBottom: 12 }}>
        <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6 }}>{label}</div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(120px, 1fr))", gap: 8 }}>
          {(preview.pictures ?? []).map(picture => (
            <button key={picture.index} type="button" aria-pressed={picked === picture.index} onClick={() => change(picked === picture.index ? null : picture.index)}
              style={{ padding: 4, background: "var(--surface)", borderRadius: 8, cursor: "pointer", border: picked === picture.index ? "2px solid var(--primary)" : "1px solid var(--outline-v)" }}>
              {/* eslint-disable-next-line @next/next/no-img-element -- a data-URL picture taken from the uploaded Word file, not a site image */}
              <img src={picture.image} alt={t("Picture {number}", { number: picture.index + 1 })} style={{ display: "block", width: "100%", height: 64, objectFit: "contain" }} />
            </button>
          ))}
        </div>
      </div>
    )
    return <div>{choose(t("Banner (top of every email)"), props.bannerPicture, props.onBannerPicture)}{choose(t("Footer (bottom of every email)"), props.footerPicture, props.onFooterPicture)}</div>
  }

  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(240px, 100%), 1fr))", gap: 16, alignItems: "start" }}>
      <div style={{ position: "relative", maxWidth: 360, border: "1px solid var(--outline-v)", borderRadius: 8, overflow: "hidden" }}>
        {/* eslint-disable-next-line @next/next/no-img-element -- a data-URL picture of the uploaded file, not a site image */}
        <img src={preview.image} alt={t("The uploaded design")} style={{ display: "block", width: "100%" }} />
        <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: `${props.bannerShare}%`, background: SHADE }} />
        <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: `${props.footerShare}%`, background: SHADE }} />
      </div>
      <div>
        <p style={{ fontSize: 13, color: "var(--on-variant)", marginTop: 0 }}>{t("The shaded top part becomes the banner of every email, and the shaded bottom part the footer. Set a part to None to leave it out.")}</p>
        {slider(t("Banner height"), props.bannerShare, props.onBannerShare)}
        {slider(t("Footer height"), props.footerShare, props.onFooterShare)}
      </div>
    </div>
  )
}
