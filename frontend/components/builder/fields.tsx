"use client"

import { useT } from "@/hooks/useI18n"

const HEX = /^#[0-9a-fA-F]{6}$/

interface BaseProps { label: string }

export function ColourField({ label, value, onChange }: BaseProps & { value: string; onChange: (value: string) => void }) {
  const isOk = HEX.test(value)
  return (
    <div className="field-group">
      <label className="field-label">{label}</label>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <input type="color" aria-label={label} value={isOk ? value : "#ffffff"} onChange={event => onChange(event.target.value)}
          style={{ width: 40, height: 34, padding: 2, border: "1px solid var(--border)", borderRadius: 8, background: "none", cursor: "pointer" }} />
        <input className="field-input" aria-label={`${label} (#rrggbb)`} value={value} maxLength={7} spellCheck={false}
          onChange={event => onChange(event.target.value)} style={{ maxWidth: 120, fontFamily: "monospace" }} />
      </div>
    </div>
  )
}

export function TextField({ label, value, onChange, placeholder }: BaseProps & { value: string; onChange: (value: string) => void; placeholder?: string }) {
  return (
    <div className="field-group">
      <label className="field-label">{label}</label>
      <input className="field-input" value={value} placeholder={placeholder} onChange={event => onChange(event.target.value)} />
    </div>
  )
}

export function NumberField({ label, value, min, max, onChange }: BaseProps & { value: number; min: number; max: number; onChange: (value: number) => void }) {
  return (
    <div className="field-group">
      <label className="field-label">{label}: <strong>{value}</strong></label>
      <input type="range" aria-label={label} min={min} max={max} value={value} onChange={event => onChange(Number(event.target.value))} style={{ width: "100%" }} />
    </div>
  )
}

export function ToggleField({ label, value, onChange }: BaseProps & { value: boolean; onChange: (value: boolean) => void }) {
  return (
    <label style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 14, margin: "6px 0" }}>
      <input type="checkbox" checked={value} onChange={event => onChange(event.target.checked)} />
      {label}
    </label>
  )
}

export function ChoiceField<T extends string>({ label, value, choices, onChange }: BaseProps & { value: T; choices: { id: T; label: string }[]; onChange: (value: T) => void }) {
  return (
    <div className="field-group">
      <div className="field-label">{label}</div>
      <div role="radiogroup" aria-label={label} style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
        {choices.map(choice => (
          <button key={choice.id} type="button" role="radio" aria-checked={value === choice.id}
            className={value === choice.id ? "btn btn-filled btn-sm" : "btn btn-ghost btn-sm"} onClick={() => onChange(choice.id)}>
            {choice.label}
          </button>
        ))}
      </div>
    </div>
  )
}

/** Left, centre, right: used by almost every block. */
export function AlignField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const t = useT()
  return <ChoiceField label={t("Alignment")} value={value} onChange={onChange}
    choices={[{ id: "left", label: t("Left") }, { id: "center", label: t("Centre") }, { id: "right", label: t("Right") }]} />
}
