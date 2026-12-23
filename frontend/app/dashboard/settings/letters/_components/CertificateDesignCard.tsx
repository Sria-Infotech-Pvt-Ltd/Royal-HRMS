"use client"

import { useState } from "react"
import { ChoiceField, ColourField, NumberField, TextField, ToggleField } from "@/components/builder/fields"
import { useT } from "@/hooks/useI18n"
import type { CertificateStyle, FooterColumn } from "@/types/letter"
import BackgroundArtwork from "./BackgroundArtwork"
import type { PageDesignCardProps } from "./PageDesignCard"

const FRAMES = ["Gold", "Silver", "Royal blue", "Emerald", "Burgundy"] as const
const FRAME_IDS = ["gold", "silver", "royal", "emerald", "burgundy"]
const TITLE_FONTS = [["playfair", "Playfair Display"], ["cormorant", "Cormorant Garamond"], ["cinzel", "Cinzel"], ["times", "Times"]]
const SCRIPT_FONTS = [["great_vibes", "Great Vibes"], ["allura", "Allura"], ["parisienne", "Parisienne"], ["italic", "Times Italic"]]
const VALUES_FONTS = [["josefin", "Josefin Sans"], ["montserrat", "Montserrat"], ["times", "Times"]]
const MAX_VALUES = 6

const choices = (pairs: string[][]) => pairs.map(([id, label]) => ({ id, label }))

/** One certificate design: its fonts, accent colour, frame and seal, the logo and the row of company values. Edit, then Save. */
export default function CertificateDesignCard({ design, onSave, onPreview, onUseForAll, onDelete, onUpload, onRemoveImage }: PageDesignCardProps) {
  const t = useT()
  const [draft, setDraft] = useState(design)
  const set = (patch: Partial<typeof design>) => setDraft(current => ({ ...current, ...patch }))
  const setStyle = (patch: Partial<CertificateStyle>) => set({ style: { ...draft.style, ...patch } })
  const values = draft.footer_columns
  const setValue = (index: number, title: string) => set({ footer_columns: values.map((column: FooterColumn, at) => (at === index ? { ...column, title } : column)) })

  return (
    <div className="card" style={{ padding: 18, minWidth: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 12 }}>
        <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.06em", textTransform: "uppercase", color: "var(--on-variant)" }}>{t("Certificate design")}</span>
        {design.is_default ? <span className="badge badge-success"><i className="ti ti-circle-check" /> {t("Default for new certificates")}</span> : <span className="badge badge-neutral">{t("Not the default")}</span>}
      </div>
      <TextField label={t("Name")} value={draft.name} onChange={name => set({ name })} />
      <ColourField label={t("Accent colour (title and name)")} value={draft.accent_color} onChange={accent_color => set({ accent_color })} />
      <BackgroundArtwork design={design} draft={draft} t={t} setStyle={setStyle} onApplyCovers={covers => { const next = { ...draft, style: { ...draft.style, covers } }; setDraft(next); onSave(next) }} onApplyName={name_area => { const next = { ...draft, style: { ...draft.style, name_area } }; setDraft(next); onSave(next) }} onUpload={onUpload} onRemoveImage={onRemoveImage} />
      <ChoiceField label={t("Frame and seal colour")} value={draft.style.frame} onChange={frame => setStyle({ frame })} choices={FRAME_IDS.map((id, at) => ({ id, label: t(FRAMES[at]) }))} />
      <ChoiceField label={t("Title font")} value={draft.style.title_font} onChange={title_font => setStyle({ title_font })} choices={choices(TITLE_FONTS)} />
      <ChoiceField label={t("Name font")} value={draft.style.script_font} onChange={script_font => setStyle({ script_font })} choices={choices(SCRIPT_FONTS)} />
      <ChoiceField label={t("Values font")} value={draft.style.values_font} onChange={values_font => setStyle({ values_font })} choices={choices(VALUES_FONTS)} />
      <ToggleField label={t("Show the seal")} value={draft.style.show_seal} onChange={show_seal => setStyle({ show_seal })} />
      <div className="field-group">
        <div className="field-label">{t("Logo (top left)")}</div>
        {design.banner_url && <img src={design.banner_url} alt={t("Logo (top left)")} style={{ maxWidth: "100%", maxHeight: 60, display: "block", marginBottom: 6 }} />}
        <input type="file" accept="image/png,image/jpeg" aria-label={t("Logo (top left)")} onChange={event => { const file = event.target.files?.[0]; if (file) onUpload(design.id, "banner", file); event.target.value = "" }} />
        {design.banner_url && <button type="button" className="btn btn-ghost btn-sm" onClick={() => onRemoveImage(design.id, "banner")}>{t("Remove image")}</button>}
      </div>
      <ToggleField label={t("Show the company values row")} value={draft.style.show_values} onChange={show_values => setStyle({ show_values })} />
      <div className="field-label">{t("Company values (one per box, shown along the bottom)")}</div>
      {values.map((column, index) => (
        <div key={index} style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 6 }}>
          <input className="field-input" aria-label={t("Value {number}", { number: index + 1 })} value={column.title} onChange={event => setValue(index, event.target.value)} />
          <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Delete")} onClick={() => set({ footer_columns: values.filter((_, at) => at !== index) })}><i className="ti ti-trash" /></button>
        </div>
      ))}
      {values.length < MAX_VALUES && <button type="button" className="btn btn-ghost btn-sm" onClick={() => set({ footer_columns: [...values, { title: "", lines: [] }] })}><i className="ti ti-plus" /> {t("Add a value")}</button>}
      <ToggleField label={t("Use for new certificates")} value={draft.is_default} onChange={is_default => set({ is_default })} />
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--outline-v)" }}>
        <button type="button" className="btn btn-filled btn-sm" style={{ whiteSpace: "nowrap" }} onClick={() => onSave(draft)}><i className="ti ti-device-floppy" /> {t("Save")}</button>
        {onPreview && <button type="button" className="btn btn-outline btn-sm" style={{ whiteSpace: "nowrap" }} onClick={() => onPreview(design.id)}><i className="ti ti-eye" /> {t("Preview")}</button>}
        <button type="button" className="btn btn-outline btn-sm" style={{ whiteSpace: "nowrap" }} onClick={() => onUseForAll(design.id)}><i className="ti ti-files" /> {t("Use for all certificates")}</button>
        <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: "auto", color: "var(--error)" }} aria-label={t("Delete")} title={t("Delete")} onClick={() => onDelete(design.id)}><i className="ti ti-trash" /></button>
      </div>
    </div>
  )
}
