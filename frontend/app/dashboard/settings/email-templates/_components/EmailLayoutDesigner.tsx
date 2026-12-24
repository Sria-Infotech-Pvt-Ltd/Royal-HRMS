"use client"

import { useState } from "react"
import { useToast } from "@/components/ToastProvider"
import { useEmailLayoutEditor, SETTINGS_ID } from "@/hooks/useEmailLayoutEditor"
import { useEmailLayoutPreview } from "@/hooks/useEmailLayoutPreview"
import { useT } from "@/hooks/useI18n"
import type { PreviewDevice, PreviewMode } from "@/types/emailLayout"
import BlockList from "../[id]/design/_components/BlockList"
import BlockPalette from "../[id]/design/_components/BlockPalette"
import BuilderToolbar from "../[id]/design/_components/BuilderToolbar"
import InspectorPanel from "../[id]/design/_components/InspectorPanel"
import PreviewPane from "../[id]/design/_components/PreviewPane"

interface Props {
  templateId: number
  onBack: () => void
}

/** The block designer for one template's email layout: blocks, settings, live preview. Used inside the template editor and by the design page. */
export default function EmailLayoutDesigner({ templateId, onBack }: Props) {
  const t = useT()
  const { showToast } = useToast()
  const editor = useEmailLayoutEditor(templateId)
  const [mode, setMode] = useState<PreviewMode>("light")
  const [device, setDevice] = useState<PreviewDevice>("desktop")
  const preview = useEmailLayoutPreview(templateId, editor.design, mode)

  async function save() {
    const outcome = await editor.save()
    showToast(outcome.isOk ? t("Design saved.") : outcome.message || t("Could not save the design."), outcome.isOk ? "success" : "error")
  }

  if (editor.isLoading) return <div style={{ padding: 24 }}>{t("Loading…")}</div>
  if (editor.loadError || !editor.design || !editor.payload) return <div role="alert" style={{ padding: 24 }}>{editor.loadError || t("Could not load the design.")}</div>

  const { design, payload } = editor
  return (
    <div className="builder-page" style={{ padding: 16 }}>
      <style>{`.email-builder-grid{display:grid;grid-template-columns:minmax(260px,300px) minmax(0,1fr) minmax(260px,320px);gap:14px;align-items:start}@media(max-width:1100px){.email-builder-grid{grid-template-columns:minmax(240px,300px) minmax(0,1fr)}.email-builder-grid>aside{grid-column:1 / -1;max-height:none!important}}@media(max-width:720px){.email-builder-grid{grid-template-columns:minmax(0,1fr)}.builder-page{padding:10px!important}.email-builder-grid input,.email-builder-grid select,.email-builder-grid textarea,.builder-page .builder-bar input,.builder-page .builder-bar select{font-size:16px}.builder-page .btn{min-height:40px}.builder-page .builder-bar>*{max-width:100%}.builder-page .builder-name{flex:1 1 100%!important;max-width:none!important}}`}</style>
      <BuilderToolbar templateName={payload.template_name} isDirty={editor.isDirty} isBusy={editor.isBusy} isActive={editor.isActive}
        canUndo={editor.canUndo} canRedo={editor.canRedo} mode={mode} device={device}
        onBack={onBack} onUndo={editor.undo} onRedo={editor.redo}
        onMode={setMode} onDevice={setDevice} onActive={editor.setActive} onSave={save} />
      <div className="email-builder-grid">
        <div className="card" style={{ padding: 14 }}>
          <BlockPalette onAdd={type => editor.addBlock(type)} />
          <BlockList blocks={design.blocks} selectedId={editor.selectedId} onSelect={editor.setSelectedId} onMove={editor.moveBlock}
            onAdd={(type, index) => editor.addBlock(type, index)} onDuplicate={editor.duplicateBlock} onRemove={editor.removeBlock} />
        </div>
        <PreviewPane html={preview.html} error={preview.error} isLoading={preview.isLoading} device={device} />
        <InspectorPanel block={editor.selectedId === SETTINGS_ID ? null : editor.selectedBlock} settings={design.settings} variables={payload.variables}
          onBlockChange={editor.updateProps} onSettingsChange={editor.updateSettings} />
      </div>
    </div>
  )
}
