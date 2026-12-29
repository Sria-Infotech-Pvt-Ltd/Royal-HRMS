"use client"

import MasterDataHint, { type MasterSource } from "@/components/masterData/MasterDataHint"
import { useT } from "@/hooks/useI18n"
import type { PageDesign } from "@/types/letter"

interface Props {
  name: string
  isDirty: boolean
  isBusy: boolean
  isActive: boolean
  pageDesignId: string | null
  designs: PageDesign[]
  /** Where the designs come from, for the "(+) Add" when there is none. */
  designSource: MasterSource
  onBack: () => void
  onName: (name: string) => void
  onActive: (isActive: boolean) => void
  onDesign: (id: string | null) => void
  onSave: () => void
  onHistory: () => void
}

/** Top bar of the letter editor: back, the letter's name, its page design, the on/off switch and Save. */
export default function LetterToolbar(props: Props) {
  const t = useT()
  return (
    <div className="builder-bar" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10, marginBottom: 14 }}>
      <button type="button" className="btn btn-ghost btn-sm" onClick={props.onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
      <input aria-label={t("Letter name")} value={props.name} onChange={event => props.onName(event.target.value)} className="field-input builder-name" style={{ maxWidth: 280, fontWeight: 700 }} />
      <div style={{ flex: 1 }} />
      <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
        {t("Page design")}
        <select className="field-input" value={props.pageDesignId ?? ""} onChange={event => props.onDesign(event.target.value || null)}>
          <option value="">{t("Default")}</option>
          {props.designs.map(design => <option key={design.id} value={design.id}>{design.name}</option>)}
        </select>
      </label>
      <MasterDataHint {...props.designSource} count={props.designs.length} />
      <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
        <input type="checkbox" checked={props.isActive} onChange={event => props.onActive(event.target.checked)} /> {t("In use")}
      </label>
      <button type="button" className="btn btn-ghost btn-sm" onClick={props.onHistory}><i className="ti ti-history" /> {t("History")}</button>
      <button type="button" className="btn btn-filled btn-sm" disabled={props.isBusy || !props.isDirty} onClick={props.onSave}>
        <i className="ti ti-device-floppy" /> {props.isBusy ? t("Saving…") : t("Save")}
      </button>
    </div>
  )
}
