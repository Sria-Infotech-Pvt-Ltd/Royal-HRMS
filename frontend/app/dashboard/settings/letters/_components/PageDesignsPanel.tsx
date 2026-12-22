"use client"

import { useConfirm } from "@/components/DialogProvider"
import { useToast } from "@/components/ToastProvider"
import { useT } from "@/hooks/useI18n"
import { useLetterList, usePageDesigns } from "@/hooks/useLetterLists"
import type { ActionOutcome } from "@/hooks/useLetterLists"
import { useState } from "react"
import PageDesignCard from "./PageDesignCard"
import LetterPreviewModal from "./LetterPreviewModal"
import PdfCropModal from "./PdfCropModal"

/** Page designs: the banner, footer band, margins and font that many letters share. */
export default function PageDesignsPanel() {
  const t = useT()
  const confirm = useConfirm()
  const { showToast } = useToast()
  const designs = usePageDesigns()
  const [isImporting, setIsImporting] = useState(false)
  const sampleLetter = useLetterList().letters.find(letter => letter.is_active)
  const [previewing, setPreviewing] = useState<{ id: string; name: string } | null>(null)

  const report = (outcome: ActionOutcome, done: string) => showToast(outcome.isOk ? done : outcome.message, outcome.isOk ? "success" : "error")

  if (designs.isLoading) return <div style={{ padding: 16 }}>{t("Loading…")}</div>
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
        <div style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Set the look of the page once and use it for many letters. Use {company_name}, {company_address} and {company_website} in the footer.")}</div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-outline btn-sm" onClick={() => setIsImporting(true)}><i className="ti ti-file-import" /> {t("Create from a PDF")}</button>
          <button type="button" className="btn btn-filled btn-sm" onClick={async () => report(await designs.create(), t("Page design created."))}><i className="ti ti-plus" /> {t("New page design")}</button>
        </div>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(320px, 100%), 1fr))", gap: 12 }}>
        {designs.designs.map(design => (
          <PageDesignCard key={`${design.id}-${design.banner_url}-${design.footer_url}-${design.is_default}`} design={design}
            onSave={async value => report(await designs.save(value), t("Page design saved."))}
            onPreview={sampleLetter ? (id => setPreviewing({ id, name: designs.designs.find(item => item.id === id)?.name ?? "" })) : undefined}
            onUseForAll={async id => { if (await confirm(t("Use this page design for every letter? Letters that use another design will be moved to it."))) report(await designs.useForAll(id), t("All letters now use this page design.")) }}
            onDelete={async id => { if (await confirm(t("Delete this page design?"))) report(await designs.remove(id), t("Page design deleted.")) }}
            onUpload={async (id, slot, file) => report(await designs.uploadImage(id, slot, file), t("Image saved."))}
            onRemoveImage={async (id, slot) => report(await designs.removeImage(id, slot), t("Image removed."))} />
        ))}
      </div>
      {previewing && sampleLetter && <LetterPreviewModal title={previewing.name} letterId={sampleLetter.id} pageDesignId={previewing.id} onClose={() => setPreviewing(null)} />}
      {isImporting && <PdfCropModal onClose={() => setIsImporting(false)} onCreated={() => { setIsImporting(false); designs.reload(); showToast(t("Page design created from the PDF."), "success") }} />}
    </div>
  )
}
