"use client"

import { useState } from "react"
import { useConfirm } from "@/components/DialogProvider"
import { useToast } from "@/components/ToastProvider"
import { useT } from "@/hooks/useI18n"
import { useEmailDesignPresets, type PresetOutcome } from "@/hooks/useEmailDesignPresets"
import type { EmailDesignPreset } from "@/types/emailDesign"
import EmailDesignImportModal from "./EmailDesignImportModal"

interface Props {
  /** Called after a design becomes the default, so the editor and its preview show the new live design. */
  onDefaultChanged: () => void
}

function Thumb({ url, label }: { url: string | null; label: string }) {
  if (!url) return <div style={{ height: 52, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 12, color: "var(--on-variant)", background: "var(--bg-low)" }}>{label}</div>
  // eslint-disable-next-line @next/next/no-img-element -- a stored branding picture served by the file store
  return <img src={url} alt={label} style={{ display: "block", width: "100%", height: 52, objectFit: "cover", objectPosition: "top" }} />
}

function PresetCard({ preset, isBusy, onDefault, onDelete }: { preset: EmailDesignPreset; isBusy: boolean; onDefault: () => void; onDelete: () => void }) {
  const t = useT()
  return (
    <div className="card" style={{ padding: 0, overflow: "hidden", minWidth: 0, outline: preset.is_default ? "2px solid var(--primary)" : "none" }}>
      <Thumb url={preset.banner_url} label={t("No banner")} />
      <div style={{ padding: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
          <strong style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{preset.name}</strong>
          {preset.is_default && <span className="badge badge-success"><i className="ti ti-circle-check" /> {t("In use")}</span>}
        </div>
        <div style={{ display: "flex", gap: 6, margin: "8px 0" }}>
          {[preset.accent_color, preset.hero_color].map(colour => <span key={colour} title={colour} style={{ width: 18, height: 18, borderRadius: 6, background: colour, border: "1px solid var(--outline-v)" }} />)}
        </div>
      </div>
      <Thumb url={preset.footer_url} label={t("No footer")} />
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, padding: 12, borderTop: "1px solid var(--outline-v)" }}>
        <button type="button" className="btn btn-filled btn-sm" style={{ whiteSpace: "nowrap" }} disabled={isBusy || preset.is_default} onClick={onDefault}>
          <i className="ti ti-check" /> {preset.is_default ? t("Default") : t("Use for all emails")}
        </button>
        <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: "auto", color: "var(--error)" }} disabled={isBusy || preset.is_default}
          aria-label={t("Delete")} title={preset.is_default ? t("Make another design the default first") : t("Delete")} onClick={onDelete}><i className="ti ti-trash" /></button>
      </div>
    </div>
  )
}

/** Saved email designs made from uploaded files. One of them can be made the default, which every outgoing email then uses. */
export default function EmailDesignLibrary({ onDefaultChanged }: Props) {
  const t = useT()
  const confirm = useConfirm()
  const { showToast } = useToast()
  const library = useEmailDesignPresets(onDefaultChanged)
  const [isImporting, setIsImporting] = useState(false)

  const report = (outcome: PresetOutcome) => showToast(t(outcome.message), outcome.isOk ? "success" : "error")

  return (
    <section style={{ marginBottom: 20 }} aria-label={t("Saved designs")}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
        <div>
          <div style={{ fontWeight: 700 }}>{t("Saved designs")}</div>
          <div style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Make a design from an image, PDF or Word file, then use it for every email.")}</div>
        </div>
        <button type="button" className="btn btn-outline btn-sm" onClick={() => setIsImporting(true)}><i className="ti ti-file-import" /> {t("Create from a file")}</button>
      </div>
      {library.presets.length === 0 && !library.isLoading && <div style={{ padding: 14, fontSize: 13, color: "var(--on-variant)", border: "1px dashed var(--outline-v)", borderRadius: 12 }}>{t("No saved designs yet.")}</div>}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(250px, 100%), 1fr))", gap: 12 }}>
        {library.presets.map(preset => (
          <PresetCard key={preset.id} preset={preset} isBusy={library.busyId === preset.id}
            onDefault={async () => report(await library.makeDefault(preset.id))}
            onDelete={async () => { if (await confirm(t("Delete this saved design?"))) report(await library.remove(preset.id)) }} />
        ))}
      </div>
      {isImporting && <EmailDesignImportModal onClose={() => setIsImporting(false)}
        onCreated={() => { setIsImporting(false); library.reload(); showToast(t("Design saved."), "success") }} />}
    </section>
  )
}
