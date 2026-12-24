"use client"

import { useConfirm } from "@/components/DialogProvider"
import { useToast } from "@/components/ToastProvider"
import { useT } from "@/hooks/useI18n"
import { useLetterList, usePageDesigns } from "@/hooks/useLetterLists"
import type { ActionOutcome } from "@/hooks/useLetterLists"
import { useState } from "react"
import CertificateDesignCard from "./CertificateDesignCard"
import PageDesignCard from "./PageDesignCard"
import LetterPreviewModal from "./LetterPreviewModal"
import CertificateFromFileModal from "./CertificateFromFileModal"
import PdfCropModal from "./PdfCropModal"

interface Props { layout?: "letter" | "certificate" }

/** Page designs: the banner, footer band, margins and font that many letters share; with layout="certificate", the certificate designs. */
export default function PageDesignsPanel({ layout = "letter" }: Props) {
  const isCertificate = layout === "certificate"
  const t = useT()
  const confirm = useConfirm()
  const { showToast } = useToast()
  const designs = usePageDesigns(layout)
  const DesignCard = isCertificate ? CertificateDesignCard : PageDesignCard
  const [isImporting, setIsImporting] = useState(false)
  const sampleLetter = useLetterList(layout).letters.find(letter => letter.is_active)
  const [previewing, setPreviewing] = useState<{ id: string; name: string } | null>(null)

  const report = (outcome: ActionOutcome, done: string) => showToast(outcome.isOk ? done : outcome.message, outcome.isOk ? "success" : "error")

  if (designs.isLoading) return <div style={{ padding: 16 }}>{t("Loading…")}</div>
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
        <div style={{ fontSize: 13, color: "var(--on-variant)" }}>{isCertificate ? t("Create as many certificate designs as you like: choose the fonts, colours and frame, then pick one for each certificate.") : t("Set the look of the page once and use it for many letters. Use {company_name}, {company_address} and {company_website} in the footer.")}</div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-outline btn-sm" onClick={() => setIsImporting(true)}><i className="ti ti-file-import" /> {isCertificate ? t("Create from a PDF or image") : t("Create from a PDF")}</button>
          <button type="button" className="btn btn-filled btn-sm" onClick={async () => report(await designs.create(), t("Page design created."))}><i className="ti ti-plus" /> {isCertificate ? t("New certificate design") : t("New page design")}</button>
        </div>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(320px, 100%), 1fr))", gap: 12 }}>
        {designs.designs.map(design => (
          <DesignCard key={`${design.id}-${design.banner_url}-${design.footer_url}-${design.background_url}-${design.is_default}`} design={design}
            onSave={async value => report(await designs.save(value), t("Page design saved."))}
            onPreview={sampleLetter ? (id => setPreviewing({ id, name: designs.designs.find(item => item.id === id)?.name ?? "" })) : undefined}
            onUseForAll={async id => { if (await confirm(isCertificate ? t("Use this design for every certificate? Certificates that use another design will be moved to it.") : t("Use this page design for every letter? Letters that use another design will be moved to it."))) report(await designs.useForAll(id), t("All letters now use this page design.")) }}
            onDelete={async id => { if (await confirm(t("Delete this page design?"))) report(await designs.remove(id), t("Page design deleted.")) }}
            onUpload={async (id, slot, file) => report(await designs.uploadImage(id, slot, file), t("Image saved."))}
            onRemoveImage={async (id, slot) => report(await designs.removeImage(id, slot), t("Image removed."))} />
        ))}
      </div>
      {previewing && sampleLetter && <LetterPreviewModal title={previewing.name} letterId={sampleLetter.id} pageDesignId={previewing.id} onClose={() => setPreviewing(null)} />}
      {isImporting && isCertificate && <CertificateFromFileModal onClose={() => setIsImporting(false)} onCreated={() => { setIsImporting(false); designs.reload(); showToast(t("Certificate design created."), "success") }} />}
      {isImporting && !isCertificate && <PdfCropModal onClose={() => setIsImporting(false)} onCreated={() => { setIsImporting(false); designs.reload(); showToast(t("Page design created from the PDF."), "success") }} />}
    </div>
  )
}
