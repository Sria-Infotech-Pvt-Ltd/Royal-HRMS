"use client"

import { useState } from "react"
import { useT } from "@/hooks/useI18n"
import { BLOCK_META, blockLabel } from "@/lib/emailLayoutBlocks"
import type { BlockType, LayoutBlock } from "@/types/emailLayout"

interface Props {
  blocks: LayoutBlock[]
  selectedId: string
  onSelect: (id: string) => void
  onMove: (from: number, to: number) => void
  onAdd: (type: BlockType, index: number) => void
  onDuplicate: (id: string) => void
  onRemove: (id: string) => void
}

const PALETTE_TYPE = "application/x-email-block"

function preview(block: LayoutBlock): string {
  const raw = block.props.text ?? block.props.label ?? block.props.html ?? block.props.left ?? ""
  return String(raw).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 40)
}

/** The structure of the email, top to bottom. Drag a row (or a block from the palette) to reorder; the arrows do the same with the keyboard. */
export default function BlockList({ blocks, selectedId, onSelect, onMove, onAdd, onDuplicate, onRemove }: Props) {
  const t = useT()
  const [overIndex, setOverIndex] = useState<number | null>(null)
  const [dragFrom, setDragFrom] = useState<number | null>(null)

  function drop(index: number, event: React.DragEvent) {
    event.preventDefault()
    const paletteType = event.dataTransfer.getData(PALETTE_TYPE)
    if (paletteType) onAdd(paletteType as BlockType, index)   // the type comes from our own palette; the server validates it on save
    else if (dragFrom !== null) onMove(dragFrom, dragFrom < index ? index - 1 : index)
    setOverIndex(null); setDragFrom(null)
  }

  const zone = (index: number) => (
    <div onDragOver={event => { event.preventDefault(); setOverIndex(index) }} onDragLeave={() => setOverIndex(null)} onDrop={event => drop(index, event)}
      style={{ height: overIndex === index ? 18 : 6, background: overIndex === index ? "var(--primary)" : "transparent", borderRadius: 4, transition: "height .1s" }} />
  )

  return (
    <section aria-label={t("Email structure")}>
      <div className="field-label" style={{ margin: "14px 0 6px" }}>{t("Email structure")}</div>
      <button type="button" className={selectedId === "settings" ? "btn btn-filled btn-sm" : "btn btn-ghost btn-sm"} onClick={() => onSelect("settings")} style={{ width: "100%", justifyContent: "flex-start", gap: 6 }}>
        <i className="ti ti-adjustments" /> {t("Whole email")}
      </button>
      {zone(0)}
      {blocks.map((block, index) => {
        const meta = BLOCK_META.find(item => item.type === block.type)
        const isSelected = block.id === selectedId
        return (
          <div key={block.id}>
            <div draggable onDragStart={() => setDragFrom(index)} onDragEnd={() => { setDragFrom(null); setOverIndex(null) }}
              style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6, padding: "6px 8px", border: `1px solid ${isSelected ? "var(--primary)" : "var(--outline-v)"}`, borderRadius: 8, background: isSelected ? "var(--primary-c, #eef2ff)" : "var(--surface)" }}>
              <button type="button" onClick={() => onSelect(block.id)} aria-label={`${t(blockLabel(block.type))} ${index + 1}`} aria-pressed={isSelected}
                style={{ flex: "1 1 120px", minWidth: 0, display: "flex", alignItems: "center", gap: 8, background: "none", border: "none", cursor: "pointer", textAlign: "left", padding: 0, color: "inherit" }}>
                <i className={`ti ${meta?.icon ?? "ti-square"}`} />
                <span style={{ minWidth: 0 }}>
                  <span style={{ display: "block", fontSize: 13, fontWeight: 600 }}>{t(blockLabel(block.type))}</span>
                  <span style={{ display: "block", fontSize: 11, color: "var(--on-variant)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{preview(block)}</span>
                </span>
              </button>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Move up")} title={t("Move up")} disabled={index === 0} onClick={() => onMove(index, index - 1)}><i className="ti ti-arrow-up" /></button>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Move down")} title={t("Move down")} disabled={index === blocks.length - 1} onClick={() => onMove(index, index + 1)}><i className="ti ti-arrow-down" /></button>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Duplicate")} title={t("Duplicate")} onClick={() => onDuplicate(block.id)}><i className="ti ti-copy" /></button>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Delete")} title={t("Delete")} onClick={() => onRemove(block.id)}><i className="ti ti-trash" /></button>
            </div>
            {zone(index + 1)}
          </div>
        )
      })}
      {blocks.length === 0 && <div style={{ fontSize: 12.5, color: "var(--on-variant)", padding: "10px 4px" }}>{t("No blocks yet. Add one above.")}</div>}
    </section>
  )
}
