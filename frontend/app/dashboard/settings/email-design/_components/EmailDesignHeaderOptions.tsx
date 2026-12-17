"use client"

import { useT } from "@/hooks/useI18n"
import type { EmailDesignDraft, HeaderStyle, LogoPosition, LogoSize } from "@/types/emailDesign"

interface Props {
  draft: EmailDesignDraft
  onChange: (patch: Partial<EmailDesignDraft>) => void
}

interface ChoiceRowProps<T extends string> {
  label: string
  value: T
  choices: { id: T; label: string }[]
  onPick: (value: T) => void
}

/** A row of mutually exclusive buttons, like a segmented control. */
function ChoiceRow<T extends string>({ label, value, choices, onPick }: ChoiceRowProps<T>) {
  return (
    <div className="field-group">
      <div className="field-label" id={`choice-${label}`}>{label}</div>
      <div role="radiogroup" aria-labelledby={`choice-${label}`} style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
        {choices.map(choice => (
          <button key={choice.id} type="button" role="radio" aria-checked={value === choice.id}
            className={value === choice.id ? "btn btn-filled btn-sm" : "btn btn-ghost btn-sm"} onClick={() => onPick(choice.id)}>
            {choice.label}
          </button>
        ))}
      </div>
    </div>
  )
}

/** The header controls of the mail design: where the logo sits, how big it is, the header colour, the company name and a divider line. */
export default function EmailDesignHeaderOptions({ draft, onChange }: Props) {
  const t = useT()
  const positions: { id: LogoPosition; label: string }[] = [{ id: "left", label: t("Left") }, { id: "center", label: t("Centre") }, { id: "right", label: t("Right") }]
  const sizes: { id: LogoSize; label: string }[] = [{ id: "small", label: t("Small") }, { id: "medium", label: t("Medium") }, { id: "large", label: t("Large") }]
  const styles: { id: HeaderStyle; label: string }[] = [
    { id: "white", label: t("White") }, { id: "tinted", label: t("Soft tint") }, { id: "accent", label: t("Accent colour") }, { id: "dark", label: t("Dark") },
  ]
  return (
    <>
      <ChoiceRow label={t("Logo position")} value={draft.logo_position} choices={positions} onPick={logo_position => onChange({ logo_position })} />
      <ChoiceRow label={t("Logo size")} value={draft.logo_size} choices={sizes} onPick={logo_size => onChange({ logo_size })} />
      <ChoiceRow label={t("Header style")} value={draft.header_style} choices={styles} onPick={header_style => onChange({ header_style })} />
      <label style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 14 }}>
        <input type="checkbox" checked={draft.show_company_name} onChange={event => onChange({ show_company_name: event.target.checked })} />
        {t("Show the company name next to the logo")}
      </label>
      <label style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 14, margin: "6px 0 10px" }}>
        <input type="checkbox" checked={draft.show_header_divider} onChange={event => onChange({ show_header_divider: event.target.checked })} />
        {t("Show a line under the header")}
      </label>
    </>
  )
}
