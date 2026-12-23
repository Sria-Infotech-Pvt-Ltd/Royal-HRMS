"use client"

import { useState } from "react"
import { NumberField } from "@/components/builder/fields"
import type { CertificateStyle, PageDesign } from "@/types/letter"
import CoverAreasModal from "./CoverAreasModal"
import type { PageDesignCardProps } from "./PageDesignCard"

interface BackgroundArtworkProps extends Pick<PageDesignCardProps, "onUpload" | "onRemoveImage"> {
  design: PageDesign
  draft: PageDesign
  t: (text: string, values?: Record<string, string | number>) => string
  setStyle: (patch: Partial<CertificateStyle>) => void
}

/** A certificate's own artwork: a landscape picture or PDF that fills the whole page; the wording is printed inside the chosen margins. */
export default function BackgroundArtwork({ design, draft, t, setStyle, onUpload, onRemoveImage }: BackgroundArtworkProps) {
  const [isCovering, setIsCovering] = useState(false)
  return (
    <div className="field-group">
      <div className="field-label">{t("Your own certificate artwork (fills the whole page)")}</div>
      <div style={{ fontSize: 12, color: "var(--on-variant)", marginBottom: 6 }}>{t("Upload a landscape certificate as a PDF, PNG or JPEG. It replaces the drawn frame, seal and values row, and the wording is printed on top.")}</div>
      {design.background_url && (
        // eslint-disable-next-line @next/next/no-img-element -- an uploaded design picture served from storage, not a site image
        <img src={design.background_url} alt={t("Your own certificate artwork (fills the whole page)")} style={{ width: "100%", display: "block", marginBottom: 6, border: "1px solid var(--outline-v)" }} />
      )}
      <input type="file" accept="image/png,image/jpeg,application/pdf" aria-label={t("Your own certificate artwork (fills the whole page)")}
        onChange={event => { const file = event.target.files?.[0]; if (file) onUpload(design.id, "background", file); event.target.value = "" }} />
      {design.background_url && (
        <>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onRemoveImage(design.id, "background")}>{t("Remove artwork")}</button>
          <button type="button" className="btn btn-outline btn-sm" onClick={() => setIsCovering(true)}><i className="ti ti-eraser" /> {t("Cover old text")}{draft.style.covers.length > 0 ? ` (${draft.style.covers.length})` : ""}</button>
          <NumberField label={t("Wording distance from the top (mm)")} value={draft.style.inset_top_mm} min={10} max={90} onChange={inset_top_mm => setStyle({ inset_top_mm })} />
          <NumberField label={t("Wording distance from the bottom (mm)")} value={draft.style.inset_bottom_mm} min={10} max={90} onChange={inset_bottom_mm => setStyle({ inset_bottom_mm })} />
          <NumberField label={t("Wording distance from each side (mm)")} value={draft.style.inset_side_mm} min={10} max={90} onChange={inset_side_mm => setStyle({ inset_side_mm })} />
        </>
      )}
      {isCovering && design.background_url && <CoverAreasModal imageUrl={design.background_url} covers={draft.style.covers} onClose={() => setIsCovering(false)} onApply={covers => { setStyle({ covers }); setIsCovering(false) }} />}
    </div>
  )
}
