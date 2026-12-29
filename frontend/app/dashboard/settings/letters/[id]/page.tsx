"use client"

import { useParams, useRouter } from "next/navigation"
import { useState } from "react"
import { useToast } from "@/components/ToastProvider"
import { useFetch } from "@/hooks/useFetch"
import { useT } from "@/hooks/useI18n"
import { useLetterEditor } from "@/hooks/useLetterEditor"
import { useLetterPreview } from "@/hooks/useLetterPreview"
import { API } from "@/lib/api/endpoints"
import type { PageDesign } from "@/types/letter"
import LetterBlockFields from "./_components/LetterBlockFields"
import LetterBlockList from "./_components/LetterBlockList"
import LetterHistoryModal from "./_components/LetterHistoryModal"
import LetterToolbar from "./_components/LetterToolbar"

export default function LetterEditorPage() {
  const t = useT()
  const router = useRouter()
  const { showToast } = useToast()
  const { id } = useParams<{ id: string }>()
  const editor = useLetterEditor(id)
  const letterDesigns = useFetch<PageDesign[]>(API.settings.letterPageDesigns)
  const certificateDesigns = useFetch<PageDesign[]>(`${API.settings.letterPageDesigns}?layout=certificate`)
  const [isHistoryOpen, setHistoryOpen] = useState(false)
  const preview = useLetterPreview(id, editor.data, editor.pageDesignId)

  async function save() {
    const outcome = await editor.save()
    showToast(outcome.isOk ? t("Letter saved.") : outcome.message || t("Could not save the letter."), outcome.isOk ? "success" : "error")
  }

  if (editor.isLoading) return <div style={{ padding: 24 }}>{t("Loading…")}</div>
  if (editor.loadError || !editor.data || !editor.letter) return <div role="alert" style={{ padding: 24 }}>{editor.loadError || t("Could not load the letter.")}</div>

  const variables = editor.letter.variables.map(item => item.key)
  const isCertificate = editor.letter.letter_type === "certificate"   // a certificate is drawn on certificate designs only, and goes back to its own list
  const designs = isCertificate ? certificateDesigns : letterDesigns
  return (
    <div className="builder-page" style={{ padding: 16 }}>
      <style>{`.letter-grid{display:grid;grid-template-columns:minmax(260px,300px) minmax(0,1fr) minmax(260px,320px);gap:14px;align-items:start}@media(max-width:1100px){.letter-grid{grid-template-columns:minmax(240px,300px) minmax(0,1fr)}.letter-grid>aside{grid-column:1 / -1;max-height:none!important}}@media(max-width:720px){.letter-grid{grid-template-columns:minmax(0,1fr)}.builder-page{padding:10px!important}.letter-grid input,.letter-grid select,.letter-grid textarea,.builder-page .builder-bar input,.builder-page .builder-bar select{font-size:16px}.builder-page .btn{min-height:40px}.builder-page .builder-bar>*{max-width:100%}.builder-page .builder-name{flex:1 1 100%!important;max-width:none!important}}`}</style>
      <LetterToolbar name={editor.name} isDirty={editor.isDirty} isBusy={editor.isBusy} isActive={editor.isActive} pageDesignId={editor.pageDesignId}
        designs={designs.data ?? []} designSource={{ kind: isCertificate ? "certificateDesign" : "pageDesign", list: designs }}
        onBack={() => router.push(isCertificate ? "/dashboard/settings/certificates" : "/dashboard/settings/letters")} onName={editor.setName}
        onActive={editor.setActive} onDesign={editor.setPageDesignId} onSave={save} onHistory={() => setHistoryOpen(true)} />
      <div className="letter-grid">
        <LetterBlockList blocks={editor.data.blocks} selectedId={editor.selectedId} onSelect={editor.setSelectedId} onAdd={type => editor.addBlock(type)}
          onMove={editor.moveBlock} onDuplicate={editor.duplicateBlock} onRemove={editor.removeBlock} />
        <div style={{ background: "var(--surface-v, #f1f2f6)", borderRadius: 12, padding: 12, minHeight: 480 }}>
          {preview.url && <a href={preview.url} target="_blank" rel="noreferrer" className="btn btn-ghost btn-sm" style={{ marginBottom: 8 }}><i className="ti ti-external-link" /> {t("Open the PDF in a new tab")}</a>}
          {preview.error ? <div role="alert" style={{ color: "var(--error)", fontSize: 13 }}>{preview.error}</div>
            : <iframe title={t("Letter preview")} src={preview.url ? `${preview.url}#toolbar=0` : undefined}
                style={{ width: "100%", height: "calc(100vh - 190px)", minHeight: 420, border: "1px solid var(--outline-v)", borderRadius: 8, background: "#fff", opacity: preview.isLoading ? 0.6 : 1 }} />}
        </div>
        <aside className="card" aria-label={t("Properties")} style={{ padding: 16, alignSelf: "start", maxHeight: "calc(100vh - 150px)", overflowY: "auto" }}>
          {editor.selectedBlock
            ? <LetterBlockFields block={editor.selectedBlock} variables={variables} onChange={patch => editor.updateProps(editor.selectedBlock?.id ?? "", patch)} />
            : <div style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Select a block to edit it.")}</div>}
        </aside>
      </div>
      {isHistoryOpen && <LetterHistoryModal letterId={id} hasUnsavedChanges={editor.isDirty} onRestored={editor.reload} onClose={() => setHistoryOpen(false)} />}
    </div>
  )
}
