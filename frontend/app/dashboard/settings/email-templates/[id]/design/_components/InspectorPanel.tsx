"use client"

import { useT } from "@/hooks/useI18n"
import { blockLabel } from "@/lib/emailLayoutBlocks"
import type { BlockProps, LayoutBlock, LayoutSettings } from "@/types/emailLayout"
import BlockFields from "./BlockFields"
import { ColourField, NumberField, ToggleField } from "@/components/builder/fields"
import SettingsFields from "./SettingsFields"

interface Props {
  block: LayoutBlock | null
  settings: LayoutSettings
  variables: string[]
  onBlockChange: (id: string, patch: BlockProps) => void
  onSettingsChange: (patch: Partial<LayoutSettings>) => void
}

/** Spacing and background every block shares. */
function SpacingFields({ block, onChange }: { block: LayoutBlock; onChange: (patch: BlockProps) => void }) {
  const t = useT()
  const hasBackground = typeof block.props.bg === "string" && block.props.bg !== ""
  if (block.type === "spacer") return null
  return (
    <div style={{ borderTop: "1px solid var(--outline-v)", marginTop: 14, paddingTop: 10 }}>
      <div className="field-label">{t("Spacing and background")}</div>
      <NumberField label={t("Space above and below")} value={typeof block.props.pad_y === "number" ? block.props.pad_y : 12} min={0} max={80} onChange={pad_y => onChange({ pad_y })} />
      <NumberField label={t("Space at the sides")} value={typeof block.props.pad_x === "number" ? block.props.pad_x : 40} min={0} max={80} onChange={pad_x => onChange({ pad_x })} />
      <ToggleField label={t("Coloured background")} value={hasBackground} onChange={isOn => onChange({ bg: isOn ? "#f5f6ff" : "" })} />
      {hasBackground && <ColourField label={t("Background colour")} value={String(block.props.bg)} onChange={bg => onChange({ bg })} />}
    </div>
  )
}

/** The right-hand panel: the selected block's controls, or the whole-email settings when no block is selected. */
export default function InspectorPanel({ block, settings, variables, onBlockChange, onSettingsChange }: Props) {
  const t = useT()
  return (
    <aside className="card" aria-label={t("Properties")} style={{ padding: 16, alignSelf: "start", maxHeight: "calc(100vh - 150px)", overflowY: "auto" }}>
      <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 12 }}>{block ? t(blockLabel(block.type)) : t("Whole email")}</div>
      {block ? (
        <>
          <BlockFields block={block} variables={variables} onChange={patch => onBlockChange(block.id, patch)} />
          <SpacingFields block={block} onChange={patch => onBlockChange(block.id, patch)} />
        </>
      ) : <SettingsFields settings={settings} onChange={onSettingsChange} />}
    </aside>
  )
}
