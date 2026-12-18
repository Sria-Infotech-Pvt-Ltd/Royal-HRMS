"use client"

import { useState } from "react"
import Modal from "@/components/Modal"
import { useT } from "@/hooks/useI18n"
import { usePdfImport } from "@/hooks/usePdfImport"

interface PdfCropModalProps {
  onClose: () => void
  onCreated: () => void
}

const SHADE = "rgba(37, 99, 235, 0.28)"

/** Pick a PDF you like, mark its banner (top) and footer (bottom), and make a page design from them. */
export default function PdfCropModal({ onClose, onCreated }: PdfCropModalProps) {
  const t = useT()
  const pdf = usePdfImport()
  const [name, setName] = useState("")
  const [banner, setBanner] = useState(15)
  const [footer, setFooter] = useState(12)
  const [footerBg, setFooterBg] = useState("")

  const submit = async () => {
    if (await pdf.create(name.trim() || t("Page design from PDF"), { banner: banner / 100, footer: footer / 100 }, footerBg)) onCreated()
  }
  const slider = (label: string, value: number, change: (next: number) => void) => (
    <label style={{ display: "block", fontSize: 13, marginBottom: 8 }}>
      {label}: {value > 0 ? `${value}%` : t("None")}
      <input type="range" min={0} max={40} value={value} onChange={event => change(Number(event.target.value))} style={{ width: "100%" }} />
    </label>
  )

  return (
    <Modal title={t("Create a page design from a PDF")} onClose={onClose} closeDisabled={pdf.isBusy} scrollBody
      footer={<>
        <button type="button" className="btn btn-outline btn-sm" onClick={onClose} disabled={pdf.isBusy}>{t("Cancel")}</button>
        <button type="button" className="btn btn-filled btn-sm" onClick={submit} disabled={pdf.isBusy || !pdf.preview || (banner === 0 && footer === 0)}>{t("Create page design")}</button>
      </>}>
      <p style={{ fontSize: 13, color: "var(--on-variant)", marginTop: 0 }}>{t("Upload a letter you like. Only the first page is used. Mark the banner at the top and the footer at the bottom; they are cut out sharply and saved as a new page design.")}</p>
      <input type="file" accept="application/pdf" aria-label={t("Choose a PDF")} disabled={pdf.isBusy}
        onChange={event => { const picked = event.target.files?.[0]; if (picked) void pdf.choose(picked) }} />
      {pdf.error && <div role="alert" style={{ color: "var(--error)", fontSize: 13, marginTop: 8 }}>{t(pdf.error)}</div>}
      {pdf.preview && (
        <div style={{ marginTop: 12, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(260px, 100%), 1fr))", gap: 16 }}>
          <div style={{ position: "relative", maxWidth: 380, border: "1px solid var(--outline-variant)" }}>
            {/* eslint-disable-next-line @next/next/no-img-element -- a data-URL picture of the uploaded PDF, not a site image */}
            <img src={pdf.preview.image} alt={t("First page of the PDF")} style={{ display: "block", width: "100%" }} />
            <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: `${banner}%`, background: SHADE }} />
            <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: `${footer}%`, background: SHADE }} />
          </div>
          <div>
            <label style={{ display: "block", fontSize: 13, marginBottom: 8 }}>{t("Name")}
              <input className="input" value={name} maxLength={120} onChange={event => setName(event.target.value)} style={{ width: "100%" }} />
            </label>
            {slider(t("Banner height"), banner, setBanner)}
            {slider(t("Footer height"), footer, setFooter)}
            {pdf.preview.colours.length > 0 && (
              <div>
                <div style={{ fontSize: 13, marginBottom: 4 }}>{t("Colours found in the PDF (click one for the footer colour)")}</div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {pdf.preview.colours.map(colour => (
                    <button key={colour} type="button" aria-label={colour} title={colour} onClick={() => setFooterBg(colour)}
                      style={{ width: 28, height: 28, borderRadius: 6, background: colour, cursor: "pointer", border: footerBg === colour ? "3px solid var(--on-surface)" : "1px solid var(--outline-variant)" }} />
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </Modal>
  )
}
