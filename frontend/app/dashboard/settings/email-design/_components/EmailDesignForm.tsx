"use client"

import { useT } from "@/hooks/useI18n"
import { FOOTER_NOTE_MAX, type TemplateOption } from "@/hooks/useEmailDesign"
import type { EmailDesignDraft } from "@/types/emailDesign"
import EmailDesignHeaderOptions from "./EmailDesignHeaderOptions"

interface EmailDesignFormProps {
  draft: EmailDesignDraft
  templateOptions: TemplateOption[]
  templateId: number | null
  isBusy: boolean
  isChanged: boolean
  isValid: boolean
  hasSavedDesign: boolean
  onChange: (patch: Partial<EmailDesignDraft>) => void
  onTemplate: (templateId: number | null) => void
  onSave: () => void
  onReset: () => void
  onSendTest: () => void
}

const HEX_COLOR = /^#[0-9a-fA-F]{6}$/

interface ColourFieldProps { label: string; hint: string; value: string; onChange: (value: string) => void }

function ColourField({ label, hint, value, onChange }: ColourFieldProps) {
  const t = useT()
  const isOk = HEX_COLOR.test(value)
  return (
    <div className="field-group">
      <label className="field-label">{label}</label>
      <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
        <input type="color" aria-label={label} value={isOk ? value : "#000000"} onChange={event => onChange(event.target.value)}
          style={{ width: 44, height: 38, padding: 2, border: "1px solid var(--border)", borderRadius: 8, background: "none", cursor: "pointer" }} />
        <input className="field-input" aria-label={`${label} (#rrggbb)`} value={value} maxLength={7} spellCheck={false} onChange={event => onChange(event.target.value)} style={{ maxWidth: 140, fontFamily: "monospace" }} />
      </div>
      <div style={{ fontSize: 12, color: isOk ? "var(--text-3)" : "var(--error)", marginTop: 4 }}>{isOk ? hint : t("Use a colour like #4f46e5 (a # and six hex digits).")}</div>
    </div>
  )
}

/** The controls of the mail design: two colours, the title band switch, the footer note, which template to preview with, and the actions. */
export default function EmailDesignForm(props: EmailDesignFormProps) {
  const t = useT()
  const { draft, onChange } = props
  return (
    <section className="card" aria-label={t("Design")} style={{ padding: 20, display: "grid", gap: 6, alignContent: "start" }}>
      <EmailDesignHeaderOptions draft={draft} onChange={onChange} />
      <ColourField label={t("Accent colour")} hint={t("Buttons, links and highlights.")} value={draft.accent_color} onChange={value => onChange({ accent_color: value })} />
      <ColourField label={t("Title band colour")} hint={t("The dark start colour of the title band.")} value={draft.hero_color} onChange={value => onChange({ hero_color: value })} />
      <label style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 14, margin: "6px 0 10px" }}>
        <input type="checkbox" checked={draft.show_title_band} onChange={event => onChange({ show_title_band: event.target.checked })} />
        {t("Show the title band")}
      </label>
      <div className="field-group">
        <label className="field-label" htmlFor="email-design-footer">{t("Footer note")}</label>
        <textarea id="email-design-footer" className="field-input" rows={3} maxLength={FOOTER_NOTE_MAX} value={draft.footer_note} placeholder={t("Leave empty to use the standard confidentiality line.")}
          onChange={event => onChange({ footer_note: event.target.value })} />
        <div style={{ fontSize: 12, color: "var(--text-3)", textAlign: "right" }}>{draft.footer_note.length}/{FOOTER_NOTE_MAX}</div>
      </div>
      <div className="field-group">
        <label className="field-label" htmlFor="email-design-template">{t("Preview with")}</label>
        <select id="email-design-template" className="field-input field-select" value={props.templateId ?? ""} onChange={event => props.onTemplate(event.target.value ? Number(event.target.value) : null)}>
          <option value="">{t("Sample welcome email")}</option>
          {props.templateOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 6 }}>
        <button type="button" className="btn btn-filled" disabled={props.isBusy || !props.isValid || !props.isChanged} onClick={props.onSave}>
          <i className="ti ti-device-floppy" /> {t("Save design")}
        </button>
        <button type="button" className="btn btn-ghost" disabled={props.isBusy || !props.isValid} onClick={props.onSendTest}>
          <i className="ti ti-send" /> {t("Send test email to me")}
        </button>
        <button type="button" className="btn btn-ghost" disabled={props.isBusy || (!props.hasSavedDesign && !props.isChanged)} onClick={props.onReset}>
          <i className="ti ti-restore" /> {t("Reset to default")}
        </button>
      </div>
    </section>
  )
}
