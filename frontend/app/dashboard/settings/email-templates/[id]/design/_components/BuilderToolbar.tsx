"use client"

import { useT } from "@/hooks/useI18n"
import type { PreviewDevice, PreviewMode } from "@/types/emailLayout"

interface Props {
  templateName: string
  isDirty: boolean
  isBusy: boolean
  isActive: boolean
  canUndo: boolean
  canRedo: boolean
  mode: PreviewMode
  device: PreviewDevice
  onBack: () => void
  onUndo: () => void
  onRedo: () => void
  onMode: (mode: PreviewMode) => void
  onDevice: (device: PreviewDevice) => void
  onActive: (isActive: boolean) => void
  onSave: () => void
}

function Segment<T extends string>({ value, options, onChange, label }: { value: T; options: { id: T; icon: string; label: string }[]; onChange: (value: T) => void; label: string }) {
  return (
    <div role="group" aria-label={label} style={{ display: "inline-flex", border: "1px solid var(--outline-v)", borderRadius: 8, overflow: "hidden" }}>
      {options.map(option => (
        <button key={option.id} type="button" title={option.label} aria-label={option.label} aria-pressed={value === option.id}
          className={value === option.id ? "btn btn-filled btn-sm" : "btn btn-ghost btn-sm"} style={{ borderRadius: 0 }} onClick={() => onChange(option.id)}>
          <i className={`ti ${option.icon}`} />
        </button>
      ))}
    </div>
  )
}

/** Top bar of the builder: navigation, undo/redo, preview switches, the on/off switch and Save. */
export default function BuilderToolbar(props: Props) {
  const t = useT()
  return (
    <div className="builder-bar" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10, marginBottom: 14 }}>
      <button type="button" className="btn btn-ghost btn-sm" onClick={props.onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
      <div className="builder-name" style={{ fontWeight: 700, fontSize: 15, minWidth: 0 }}>{props.templateName}{props.isDirty ? " •" : ""}</div>
      <div style={{ flex: 1 }} />
      <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Undo")} title={t("Undo")} disabled={!props.canUndo} onClick={props.onUndo}><i className="ti ti-arrow-back-up" /></button>
      <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Redo")} title={t("Redo")} disabled={!props.canRedo} onClick={props.onRedo}><i className="ti ti-arrow-forward-up" /></button>
      <Segment label={t("Colour mode")} value={props.mode} onChange={props.onMode}
        options={[{ id: "light", icon: "ti-sun", label: t("Light") }, { id: "dark", icon: "ti-moon", label: t("Dark") }]} />
      <Segment label={t("Device")} value={props.device} onChange={props.onDevice}
        options={[{ id: "desktop", icon: "ti-device-desktop", label: t("Desktop") }, { id: "phone", icon: "ti-device-mobile", label: t("Phone") }]} />
      <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
        <input type="checkbox" checked={props.isActive} onChange={event => props.onActive(event.target.checked)} /> {t("Use this design")}
      </label>
      <button type="button" className="btn btn-filled btn-sm" disabled={props.isBusy || !props.isDirty} onClick={props.onSave}>
        <i className="ti ti-device-floppy" /> {props.isBusy ? t("Saving…") : t("Save")}
      </button>
    </div>
  )
}
