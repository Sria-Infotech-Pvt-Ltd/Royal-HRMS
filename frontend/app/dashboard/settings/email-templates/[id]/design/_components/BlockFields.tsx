"use client"

import { useT } from "@/hooks/useI18n"
import type { BlockProps, LayoutBlock } from "@/types/emailLayout"
import { AlignField, ChoiceField, ColourField, NumberField, TextField, ToggleField } from "@/components/builder/fields"
import RichTextField from "@/components/builder/RichTextField"

interface Props {
  block: LayoutBlock
  variables: string[]
  onChange: (patch: BlockProps) => void
}

const str = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback)
const num = (value: unknown, fallback: number): number => (typeof value === "number" ? value : fallback)
const flag = (value: unknown, fallback = false): boolean => (typeof value === "boolean" ? value : fallback)

interface DetailRow { label: string; value: string }

function DetailRows({ rows, onChange }: { rows: DetailRow[]; onChange: (rows: DetailRow[]) => void }) {
  const t = useT()
  const set = (index: number, patch: Partial<DetailRow>) => onChange(rows.map((row, at) => (at === index ? { ...row, ...patch } : row)))
  return (
    <div className="field-group">
      <div className="field-label">{t("Rows")}</div>
      {rows.map((row, index) => (
        <div key={index} style={{ display: "flex", gap: 6, marginBottom: 6 }}>
          <input className="field-input" aria-label={t("Label")} value={row.label} onChange={event => set(index, { label: event.target.value })} />
          <input className="field-input" aria-label={t("Value")} value={row.value} onChange={event => set(index, { value: event.target.value })} />
          <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Delete")} onClick={() => onChange(rows.filter((_, at) => at !== index))}><i className="ti ti-trash" /></button>
        </div>
      ))}
      {rows.length < 20 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange([...rows, { label: "", value: "" }])}><i className="ti ti-plus" /> {t("Add row")}</button>}
    </div>
  )
}

/** The editing controls of one block, by type. Every change is reported as a patch of that block's settings. */
export default function BlockFields({ block, variables, onChange }: Props) {
  const t = useT()
  const p = block.props
  switch (block.type) {
    case "header": return (<>
      <ChoiceField label={t("Logo position")} value={str(p.logo_position, "left")} onChange={logo_position => onChange({ logo_position })}
        choices={[{ id: "left", label: t("Left") }, { id: "center", label: t("Centre") }, { id: "right", label: t("Right") }]} />
      <ChoiceField label={t("Logo size")} value={str(p.logo_size, "medium")} onChange={logo_size => onChange({ logo_size })}
        choices={[{ id: "small", label: t("Small") }, { id: "medium", label: t("Medium") }, { id: "large", label: t("Large") }]} />
      <ToggleField label={t("Show the company name next to the logo")} value={flag(p.show_name)} onChange={show_name => onChange({ show_name })} />
    </>)
    case "heading": return (<>
      <TextField label={t("Heading")} value={str(p.text)} onChange={text => onChange({ text })} />
      <ChoiceField label={t("Size")} value={str(p.size, "lg")} onChange={size => onChange({ size })}
        choices={[{ id: "sm", label: "S" }, { id: "md", label: "M" }, { id: "lg", label: "L" }, { id: "xl", label: "XL" }]} />
      <AlignField value={str(p.align, "left")} onChange={align => onChange({ align })} />
      <ColourField label={t("Text colour")} value={str(p.color, "#1f2937")} onChange={color => onChange({ color })} />
    </>)
    case "text": return (<>
      <RichTextField label={t("Text")} value={str(p.html)} variables={variables} onChange={html => onChange({ html })} />
      <NumberField label={t("Text size")} value={num(p.size, 15)} min={12} max={22} onChange={size => onChange({ size })} />
      <AlignField value={str(p.align, "left")} onChange={align => onChange({ align })} />
    </>)
    case "image": return (<>
      <TextField label={t("Image address (https://…)")} value={str(p.url)} placeholder="https://" onChange={url => onChange({ url })} />
      <TextField label={t("Description (for screen readers)")} value={str(p.alt)} onChange={alt => onChange({ alt })} />
      <TextField label={t("Link when clicked (optional)")} value={str(p.link)} onChange={link => onChange({ link })} />
      <NumberField label={t("Width (%)")} value={num(p.width, 100)} min={10} max={100} onChange={width => onChange({ width })} />
      <NumberField label={t("Rounded corners")} value={num(p.radius, 0)} min={0} max={40} onChange={radius => onChange({ radius })} />
      <AlignField value={str(p.align, "center")} onChange={align => onChange({ align })} />
    </>)
    case "button": return (<>
      <TextField label={t("Button text")} value={str(p.label)} onChange={label => onChange({ label })} />
      <TextField label={t("Link address (https://…)")} value={str(p.url)} placeholder="https://" onChange={url => onChange({ url })} />
      <ColourField label={t("Button colour")} value={str(p.bg, "#4f46e5")} onChange={bg => onChange({ bg })} />
      <ColourField label={t("Text colour")} value={str(p.color, "#ffffff")} onChange={color => onChange({ color })} />
      <NumberField label={t("Rounded corners")} value={num(p.radius, 10)} min={0} max={40} onChange={radius => onChange({ radius })} />
      <ToggleField label={t("Full width")} value={flag(p.full_width)} onChange={full_width => onChange({ full_width })} />
      {!flag(p.full_width) && <AlignField value={str(p.align, "center")} onChange={align => onChange({ align })} />}
    </>)
    case "details": return (<>
      <DetailRows rows={Array.isArray(p.rows) ? (p.rows as DetailRow[]) : []} onChange={rows => onChange({ rows })} />
      <ColourField label={t("Card colour")} value={str(p.tint, "#f5f6ff")} onChange={tint => onChange({ tint })} />
    </>)
    case "columns": return (<>
      <ChoiceField label={t("Column widths")} value={str(p.ratio, "50-50")} onChange={ratio => onChange({ ratio })}
        choices={[{ id: "50-50", label: "50 / 50" }, { id: "33-67", label: "33 / 67" }, { id: "67-33", label: "67 / 33" }]} />
      <RichTextField label={t("Left column")} value={str(p.left)} variables={variables} onChange={left => onChange({ left })} />
      <RichTextField label={t("Right column")} value={str(p.right)} variables={variables} onChange={right => onChange({ right })} />
    </>)
    case "callout": return (<>
      <TextField label={t("Text")} value={str(p.text)} onChange={text => onChange({ text })} />
      <ChoiceField label={t("Tone")} value={str(p.tone, "info")} onChange={tone => onChange({ tone })}
        choices={[{ id: "info", label: t("Info") }, { id: "success", label: t("Success") }, { id: "warning", label: t("Warning") }]} />
    </>)
    case "divider": return (<>
      <ColourField label={t("Line colour")} value={str(p.color, "#e5e7eb")} onChange={color => onChange({ color })} />
      <NumberField label={t("Thickness")} value={num(p.thickness, 1)} min={1} max={8} onChange={thickness => onChange({ thickness })} />
    </>)
    case "spacer": return <NumberField label={t("Height")} value={num(p.height, 24)} min={4} max={120} onChange={height => onChange({ height })} />
    case "footer": return (<>
      <ToggleField label={t("Show the company address")} value={flag(p.show_address, true)} onChange={show_address => onChange({ show_address })} />
      <ToggleField label={t("Show the website")} value={flag(p.show_website, true)} onChange={show_website => onChange({ show_website })} />
      <TextField label={t("Footer note")} value={str(p.note)} onChange={note => onChange({ note })} />
      <AlignField value={str(p.align, "left")} onChange={align => onChange({ align })} />
    </>)
  }
}
