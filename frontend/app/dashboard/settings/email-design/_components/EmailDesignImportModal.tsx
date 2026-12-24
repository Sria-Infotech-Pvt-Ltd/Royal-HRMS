"use client"

import { useState } from "react"
import Modal from "@/components/Modal"
import ColourPanel from "@/components/ColourPanel"
import { useT } from "@/hooks/useI18n"
import { useEmailDesignImport } from "@/hooks/useEmailDesignImport"
import EmailImportPieces from "./EmailImportPieces"

interface Props {
  onClose: () => void
  onCreated: () => void
}

const ACCEPT = "image/png,image/jpeg,application/pdf,.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
const DEFAULT_BANNER_PERCENT = 15
const DEFAULT_FOOTER_PERCENT = 10

function Swatches({ label, colours, value, onPick }: { label: string; colours: string[]; value: string; onPick: (colour: string) => void }) {
  const t = useT()
  const [isOpen, setIsOpen] = useState(false)
  return (
    <div style={{ marginBottom: 12 }}>
      <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6 }}>{label}</div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        {colours.map(colour => (
          <button key={colour} type="button" aria-label={colour} title={colour} onClick={() => onPick(colour)}
            style={{ width: 30, height: 30, borderRadius: 8, background: colour, cursor: "pointer", border: value === colour ? "3px solid var(--on-surface)" : "1px solid var(--outline-v)" }} />
        ))}
        <span style={{ position: "relative" }}>
          <button type="button" aria-label={`${label}: ${t("Choose a colour")}`} aria-expanded={isOpen} title={t("Custom")} onClick={() => setIsOpen(open => !open)}
            style={{ width: 34, height: 30, borderRadius: 8, cursor: "pointer", border: "1px solid var(--outline-v)", background: "conic-gradient(#e53935, #fbc02d, #7cb342, #2e86de, #8e1b2a, #e53935)" }} />
          {isOpen && <div style={{ position: "absolute", zIndex: 30, top: 36, left: 0 }}><ColourPanel value={value} onPick={colour => { onPick(colour); setIsOpen(false) }} /></div>}
        </span>
      </div>
    </div>
  )
}

/** Pick an image, PDF or Word file you like, mark its banner and footer, choose its colours, and save it as an email design. */
export default function EmailDesignImportModal({ onClose, onCreated }: Props) {
  const t = useT()
  const upload = useEmailDesignImport()
  const [name, setName] = useState("")
  const [accent, setAccent] = useState("")
  const [hero, setHero] = useState("")
  const [bannerShare, setBannerShare] = useState(DEFAULT_BANNER_PERCENT)
  const [footerShare, setFooterShare] = useState(DEFAULT_FOOTER_PERCENT)
  const [bannerPicture, setBannerPicture] = useState<number | null>(null)
  const [footerPicture, setFooterPicture] = useState<number | null>(null)
  const { preview } = upload
  const hasPiece = preview?.kind === "docx" ? bannerPicture !== null || footerPicture !== null : bannerShare > 0 || footerShare > 0

  async function pick(file: File) {
    await upload.choose(file)
    setName(current => current || file.name.replace(/\.[^.]+$/, "").slice(0, 100))
  }

  const submit = async () => {
    const chosenAccent = accent || preview?.colours[0] || "#4f46e5"
    const isCreated = await upload.create({
      name: name.trim(), accent: chosenAccent, hero: hero || "", bannerShare: bannerShare / 100, footerShare: footerShare / 100, bannerPicture, footerPicture,
    })
    if (isCreated) onCreated()
  }

  return (
    <Modal title={<><i className="ti ti-file-import" /> {t("Create an email design from a file")}</>} onClose={onClose} closeDisabled={upload.isBusy} size="lg" maxWidth={820} scrollBody
      footer={<>
        <button type="button" className="btn btn-ghost" onClick={onClose} disabled={upload.isBusy}>{t("Cancel")}</button>
        <button type="button" className="btn btn-filled" onClick={submit} disabled={upload.isBusy || !preview || !hasPiece || !name.trim()}>
          <i className="ti ti-device-floppy" /> {upload.isBusy ? t("Working…") : t("Save design")}
        </button>
      </>}>
      <p style={{ fontSize: 13, color: "var(--on-variant)", marginTop: 0 }}>{t("Upload a PNG or JPEG picture, a PDF (first page) or a Word file with the look you want. The banner and footer are cut out sharply and the brand colours are found for you.")}</p>
      <input type="file" accept={ACCEPT} aria-label={t("Choose a file")} disabled={upload.isBusy} onChange={event => { const picked = event.target.files?.[0]; if (picked) void pick(picked) }} />
      {upload.error && <div role="alert" style={{ color: "var(--error)", fontSize: 13, marginTop: 8 }}>{t(upload.error)}</div>}
      {preview && (
        <div style={{ marginTop: 16, display: "grid", gap: 16 }}>
          <EmailImportPieces preview={preview} bannerShare={bannerShare} footerShare={footerShare} bannerPicture={bannerPicture} footerPicture={footerPicture}
            onBannerShare={setBannerShare} onFooterShare={setFooterShare} onBannerPicture={setBannerPicture} onFooterPicture={setFooterPicture} />
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(240px, 100%), 1fr))", gap: 16 }}>
            <label style={{ display: "block", fontSize: 13, fontWeight: 600 }}>{t("Name")}
              <input className="field-input" value={name} maxLength={100} onChange={event => setName(event.target.value)} style={{ width: "100%", marginTop: 6, fontWeight: 400 }} />
            </label>
            <div>
              <Swatches label={t("Accent colour (buttons and links)")} colours={preview.colours} value={accent || preview.colours[0] || ""} onPick={setAccent} />
              <Swatches label={t("Title band colour")} colours={preview.colours} value={hero} onPick={setHero} />
            </div>
          </div>
        </div>
      )}
    </Modal>
  )
}
