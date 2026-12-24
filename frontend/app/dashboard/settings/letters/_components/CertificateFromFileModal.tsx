"use client"

import { useState } from "react"
import Modal from "@/components/Modal"
import { useCertificateFromFile } from "@/hooks/useCertificateFromFile"
import { useT } from "@/hooks/useI18n"

interface CertificateFromFileModalProps {
  onClose: () => void
  onCreated: () => void
}

/** Pick a certificate you like (PDF, PNG or JPEG) and make a certificate design from it in one step. */
export default function CertificateFromFileModal({ onClose, onCreated }: CertificateFromFileModalProps) {
  const t = useT()
  const upload = useCertificateFromFile()
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState("")

  const submit = async () => {
    if (file && await upload.create(file, name.trim() || t("Certificate design from file"))) onCreated()
  }

  return (
    <Modal title={t("Create a certificate design from a file")} onClose={onClose} closeDisabled={upload.isBusy}
      footer={<>
        <button type="button" className="btn btn-outline btn-sm" onClick={onClose} disabled={upload.isBusy}>{t("Cancel")}</button>
        <button type="button" className="btn btn-filled btn-sm" onClick={submit} disabled={upload.isBusy || !file}>{t("Create certificate design")}</button>
      </>}>
      <p style={{ fontSize: 13, color: "var(--on-variant)", marginTop: 0 }}>{t("Upload a landscape certificate you like, as a PDF, PNG or JPEG (5 MB or smaller). It becomes the full page of the new design and the wording is printed on top. Use a blank certificate, as any text already in the file stays in the picture.")}</p>
      <input type="file" accept="application/pdf,image/png,image/jpeg" aria-label={t("Choose a PDF or image")} disabled={upload.isBusy}
        onChange={event => setFile(event.target.files?.[0] ?? null)} />
      <label style={{ display: "block", fontSize: 13, margin: "12px 0 4px" }}>{t("Name")}
        <input className="input" value={name} maxLength={100} onChange={event => setName(event.target.value)} style={{ width: "100%" }} />
      </label>
      {upload.error && <div role="alert" style={{ color: "var(--error)", fontSize: 13, marginTop: 8 }}>{t(upload.error)}</div>}
    </Modal>
  )
}
