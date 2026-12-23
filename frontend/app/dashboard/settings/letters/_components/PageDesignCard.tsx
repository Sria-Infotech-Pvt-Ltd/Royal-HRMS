"use client"

import { useState } from "react"
import { ChoiceField, ColourField, NumberField, TextField, ToggleField } from "@/components/builder/fields"
import { useT } from "@/hooks/useI18n"
import type { FooterColumn, PageDesign } from "@/types/letter"

export interface PageDesignCardProps {
  design: PageDesign
  onSave: (design: PageDesign) => void
  /** Absent when there is no active letter to draw the design on. */
  onPreview?: (id: string) => void
  onUseForAll: (id: string) => void
  onDelete: (id: string) => void
  onUpload: (id: string, slot: "banner" | "footer" | "background", file: File) => void
  onRemoveImage: (id: string, slot: "banner" | "footer" | "background") => void
}

function ImageSlot({ label, url, onPick, onRemove }: { label: string; url: string | null; onPick: (file: File) => void; onRemove: () => void }) {
  const t = useT()
  return (
    <div className="field-group">
      <div className="field-label">{label}</div>
      {url && <img src={url} alt={label} style={{ maxWidth: "100%", maxHeight: 70, display: "block", marginBottom: 6, border: "1px solid var(--outline-v)" }} />}
      <input type="file" accept="image/png,image/jpeg" aria-label={label} onChange={event => { const file = event.target.files?.[0]; if (file) onPick(file); event.target.value = "" }} />
      {url && <button type="button" className="btn btn-ghost btn-sm" onClick={onRemove}>{t("Remove image")}</button>}
    </div>
  )
}

/** One page design: banner and footer images, the footer's text columns, colours, margins, font. Edit, then Save. */
export default function PageDesignCard({ design, onSave, onPreview, onUseForAll, onDelete, onUpload, onRemoveImage }: PageDesignCardProps) {
  const t = useT()
  const [draft, setDraft] = useState(design)
  const set = (patch: Partial<PageDesign>) => setDraft(current => ({ ...current, ...patch }))
  const setColumn = (index: number, patch: Partial<FooterColumn>) => set({ footer_columns: draft.footer_columns.map((column, at) => (at === index ? { ...column, ...patch } : column)) })

  return (
    <div className="card" style={{ padding: 18, minWidth: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 12 }}>
        <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.06em", textTransform: "uppercase", color: "var(--on-variant)" }}>{t("Page design")}</span>
        {design.is_default
          ? <span className="badge badge-success"><i className="ti ti-circle-check" /> {t("Default for new letters")}</span>
          : <span className="badge badge-neutral">{t("Not the default")}</span>}
      </div>
      <TextField label={t("Name")} value={draft.name} onChange={name => set({ name })} />
      <ImageSlot label={t("Banner image (top of every page)")} url={design.banner_url} onPick={file => onUpload(design.id, "banner", file)} onRemove={() => onRemoveImage(design.id, "banner")} />
      <NumberField label={t("Banner height (mm)")} value={draft.banner_height_mm} min={10} max={60} onChange={banner_height_mm => set({ banner_height_mm })} />
      <ToggleField label={t("Banner on the first page only")} value={draft.banner_first_page_only} onChange={banner_first_page_only => set({ banner_first_page_only })} />
      <ImageSlot label={t("Footer image (replaces the footer text)")} url={design.footer_url} onPick={file => onUpload(design.id, "footer", file)} onRemove={() => onRemoveImage(design.id, "footer")} />
      <div className="field-label">{t("Footer columns")}</div>
      {draft.footer_columns.map((column, index) => (
        <div key={index} style={{ border: "1px solid var(--outline-v)", borderRadius: 8, padding: 8, marginBottom: 8 }}>
          <TextField label={t("Title")} value={column.title} onChange={title => setColumn(index, { title })} />
          <textarea className="field-input" rows={3} aria-label={t("Lines")} value={column.lines.join("\n")} onChange={event => setColumn(index, { lines: event.target.value.split("\n").slice(0, 4) })} />
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => set({ footer_columns: draft.footer_columns.filter((_, at) => at !== index) })}><i className="ti ti-trash" /> {t("Delete")}</button>
        </div>
      ))}
      {draft.footer_columns.length < 4 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => set({ footer_columns: [...draft.footer_columns, { title: "", lines: [""] }] })}><i className="ti ti-plus" /> {t("Add column")}</button>}
      <ColourField label={t("Footer colour")} value={draft.footer_bg} onChange={footer_bg => set({ footer_bg })} />
      <ColourField label={t("Footer text colour")} value={draft.footer_text} onChange={footer_text => set({ footer_text })} />
      <NumberField label={t("Footer height (mm)")} value={draft.footer_height_mm} min={10} max={50} onChange={footer_height_mm => set({ footer_height_mm })} />
      <ChoiceField label={t("Font")} value={draft.font} onChange={font => set({ font })} choices={[{ id: "serif", label: t("Classic") }, { id: "sans", label: t("Modern") }]} />
      <NumberField label={t("Text size")} value={draft.font_size} min={9} max={14} onChange={font_size => set({ font_size })} />
      <NumberField label={t("Side margin (mm)")} value={draft.margin_side_mm} min={12} max={40} onChange={margin_side_mm => set({ margin_side_mm })} />
      <ToggleField label={t("Show page numbers")} value={draft.show_page_number} onChange={show_page_number => set({ show_page_number })} />
      <ToggleField label={t("Use for new letters")} value={draft.is_default} onChange={is_default => set({ is_default })} />
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--outline-v)" }}>
        <button type="button" className="btn btn-filled btn-sm" style={{ whiteSpace: "nowrap" }} onClick={() => onSave(draft)}><i className="ti ti-device-floppy" /> {t("Save")}</button>
        {onPreview && <button type="button" className="btn btn-outline btn-sm" style={{ whiteSpace: "nowrap" }} onClick={() => onPreview(design.id)}><i className="ti ti-eye" /> {t("Preview")}</button>}
        <button type="button" className="btn btn-outline btn-sm" style={{ whiteSpace: "nowrap" }} onClick={() => onUseForAll(design.id)}><i className="ti ti-files" /> {t("Use for all letters")}</button>
        <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: "auto", color: "var(--error)" }} aria-label={t("Delete")} title={t("Delete")} onClick={() => onDelete(design.id)}><i className="ti ti-trash" /></button>
      </div>
    </div>
  )
}
