"use client"

import { useT } from "@/hooks/useI18n"
import { BLOCK_META } from "@/lib/emailLayoutBlocks"
import type { BlockType } from "@/types/emailLayout"

interface Props {
  onAdd: (type: BlockType) => void
}

/** The blocks that can be added. Click one to add it at the end, or drag it into the list to place it. */
export default function BlockPalette({ onAdd }: Props) {
  const t = useT()
  return (
    <section aria-label={t("Add a block")}>
      <div className="field-label" style={{ marginBottom: 8 }}>{t("Add a block")}</div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6 }}>
        {BLOCK_META.map(meta => (
          <button key={meta.type} type="button" className="btn btn-ghost btn-sm" draggable
            onDragStart={event => { event.dataTransfer.setData("application/x-email-block", meta.type); event.dataTransfer.effectAllowed = "copy" }}
            onClick={() => onAdd(meta.type)} style={{ justifyContent: "flex-start", gap: 6 }}>
            <i className={`ti ${meta.icon}`} /> {t(meta.label)}
          </button>
        ))}
      </div>
    </section>
  )
}
