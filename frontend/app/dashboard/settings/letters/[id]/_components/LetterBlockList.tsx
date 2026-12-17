"use client"

import { useT } from "@/hooks/useI18n"
import { LETTER_BLOCK_META, letterBlockLabel } from "@/lib/letterBlocks"
import type { LetterBlock, LetterBlockType } from "@/types/letter"

interface Props {
  blocks: LetterBlock[]
  selectedId: string
  onSelect: (id: string) => void
  onAdd: (type: LetterBlockType) => void
  onMove: (from: number, to: number) => void
  onDuplicate: (id: string) => void
  onRemove: (id: string) => void
}

function preview(block: LetterBlock): string {
  const raw = block.props.text ?? block.props.title ?? block.props.html ?? block.props.left ?? ""
  return String(raw).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 40)
}

/** The blocks that can be added, and the letter's blocks top to bottom (select, move, copy, delete). */
export default function LetterBlockList({ blocks, selectedId, onSelect, onAdd, onMove, onDuplicate, onRemove }: Props) {
  const t = useT()
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="field-label" style={{ marginBottom: 8 }}>{t("Add a block")}</div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6 }}>
        {LETTER_BLOCK_META.map(meta => (
          <button key={meta.type} type="button" className="btn btn-ghost btn-sm" onClick={() => onAdd(meta.type)} style={{ justifyContent: "flex-start", gap: 6 }}>
            <i className={`ti ${meta.icon}`} /> {t(meta.label)}
          </button>
        ))}
      </div>
      <div className="field-label" style={{ margin: "14px 0 6px" }}>{t("Letter structure")}</div>
      {blocks.map((block, index) => {
        const isSelected = block.id === selectedId
        return (
          <div key={block.id} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 4, padding: "5px 6px", marginBottom: 5, borderRadius: 8, border: `1px solid ${isSelected ? "var(--primary)" : "var(--outline-v)"}` }}>
            <button type="button" aria-pressed={isSelected} onClick={() => onSelect(block.id)}
              style={{ flex: "1 1 120px", minWidth: 0, background: "none", border: "none", cursor: "pointer", textAlign: "left", padding: 0, color: "inherit" }}>
              <span style={{ display: "block", fontSize: 13, fontWeight: 600 }}>{t(letterBlockLabel(block.type))}</span>
              <span style={{ display: "block", fontSize: 11, color: "var(--on-variant)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{preview(block)}</span>
            </button>
            <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Move up")} disabled={index === 0} onClick={() => onMove(index, index - 1)}><i className="ti ti-arrow-up" /></button>
            <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Move down")} disabled={index === blocks.length - 1} onClick={() => onMove(index, index + 1)}><i className="ti ti-arrow-down" /></button>
            <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Duplicate")} onClick={() => onDuplicate(block.id)}><i className="ti ti-copy" /></button>
            <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Delete")} onClick={() => onRemove(block.id)}><i className="ti ti-trash" /></button>
          </div>
        )
      })}
      {blocks.length === 0 && <div style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("No blocks yet. Add one above.")}</div>}
    </div>
  )
}
