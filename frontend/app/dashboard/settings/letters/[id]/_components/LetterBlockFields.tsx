"use client"

import { AlignField, ChoiceField, ColourField, NumberField, TextField, ToggleField } from "@/components/builder/fields"
import RichTextField from "@/components/builder/RichTextField"
import { useT } from "@/hooks/useI18n"
import type { LetterBlock, LetterProps } from "@/types/letter"

interface Props {
  block: LetterBlock
  variables: string[]
  onChange: (patch: LetterProps) => void
}

const str = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback)
const num = (value: unknown, fallback: number): number => (typeof value === "number" ? value : fallback)
const flag = (value: unknown, fallback = false): boolean => (typeof value === "boolean" ? value : fallback)
const list = <T,>(value: unknown): T[] => (Array.isArray(value) ? (value as T[]) : [])   // props come from the server as plain JSON; each use below reads only known keys

interface Pair { label: string; value: string }

function PairRows({ rows, onChange }: { rows: Pair[]; onChange: (rows: Pair[]) => void }) {
  const t = useT()
  const set = (index: number, patch: Partial<Pair>) => onChange(rows.map((row, at) => (at === index ? { ...row, ...patch } : row)))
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
      {rows.length < 40 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange([...rows, { label: "", value: "" }])}><i className="ti ti-plus" /> {t("Add row")}</button>}
    </div>
  )
}

function GridRows({ rows, columns, onChange }: { rows: string[][]; columns: number; onChange: (rows: string[][]) => void }) {
  const t = useT()
  const set = (r: number, c: number, text: string) => onChange(rows.map((row, at) => (at === r ? Object.assign([...row], { [c]: text }) : row)))
  return (
    <div className="field-group" style={{ overflowX: "auto" }}>
      {rows.map((row, r) => (
        <div key={r} style={{ display: "flex", gap: 4, marginBottom: 4 }}>
          {Array.from({ length: columns }, (_, c) => (
            <input key={c} className="field-input" style={{ minWidth: 70 }} aria-label={`${r + 1}.${c + 1}`} value={row[c] ?? ""} onChange={event => set(r, c, event.target.value)} />
          ))}
          <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Delete")} onClick={() => onChange(rows.filter((_, at) => at !== r))}><i className="ti ti-trash" /></button>
        </div>
      ))}
      {rows.length < 40 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange([...rows, Array(columns).fill("")])}><i className="ti ti-plus" /> {t("Add row")}</button>}
    </div>
  )
}

/** The editing controls of one letter block, by type. Each change is reported as a patch of that block's settings. */
export default function LetterBlockFields({ block, variables, onChange }: Props) {
  const t = useT()
  const p = block.props
  switch (block.type) {
    case "meta":
      return (<>
        <TextField label={t("Left side")} value={str(p.left)} onChange={left => onChange({ left })} />
        <TextField label={t("Right side")} value={str(p.right)} onChange={right => onChange({ right })} />
      </>)
    case "heading":
      return (<>
        <TextField label={t("Heading")} value={str(p.text)} onChange={text => onChange({ text })} />
        <ChoiceField label={t("Text size")} value={str(p.size, "md")} onChange={size => onChange({ size })}
          choices={[{ id: "sm", label: t("Small") }, { id: "md", label: t("Medium") }, { id: "lg", label: t("Large") }, { id: "xl", label: t("Extra large") }]} />
        <ChoiceField label={t("Look")} value={str(p.style, "plain")} onChange={style => onChange({ style })}
          choices={[{ id: "plain", label: t("Plain") }, { id: "display", label: t("Large capitals (certificate)") }, { id: "script", label: t("Flowing script (certificate)") }]} />
        <AlignField value={str(p.align, "center")} onChange={align => onChange({ align })} />
        <ToggleField label={t("Underline")} value={flag(p.underline, true)} onChange={underline => onChange({ underline })} />
      </>)
    case "paragraph":
      return (<>
        <RichTextField label={t("Text")} value={str(p.html)} variables={variables} onChange={html => onChange({ html })} />
        <AlignField value={str(p.align, "justify")} onChange={align => onChange({ align })} />
      </>)
    case "section":
      return (<>
        <TextField label={t("Section title")} value={str(p.title)} onChange={title => onChange({ title })} />
        <RichTextField label={t("Text")} value={str(p.html)} variables={variables} onChange={html => onChange({ html })} />
      </>)
    case "details":
      return (<>
        <PairRows rows={list<Pair>(p.rows)} onChange={rows => onChange({ rows })} />
        <NumberField label={t("Label width (%)")} value={num(p.label_width, 35)} min={20} max={60} onChange={label_width => onChange({ label_width })} />
      </>)
    case "table":
      return (<>
        <NumberField label={t("Columns")} value={num(p.columns, 2)} min={1} max={5} onChange={columns => onChange({ columns })} />
        <ToggleField label={t("First row is a heading")} value={flag(p.has_header, true)} onChange={has_header => onChange({ has_header })} />
        <GridRows rows={list<string[]>(p.rows)} columns={num(p.columns, 2)} onChange={rows => onChange({ rows })} />
      </>)
    case "salary_table":
      return <TextField label={t("Title (optional)")} value={str(p.title)} onChange={title => onChange({ title })} />
    case "signature":
      return (<>
        <div className="field-label">{t("Lines (the first sits above the signing space)")}</div>
        <textarea className="field-input" rows={4} aria-label={t("Lines")} value={list<string>(p.lines).join("\n")}
          onChange={event => onChange({ lines: event.target.value.split("\n").slice(0, 6) })} />
        <NumberField label={t("Signing space (mm)")} value={num(p.space_mm, 16)} min={6} max={40} onChange={space_mm => onChange({ space_mm })} />
        <AlignField value={str(p.align, "left")} onChange={align => onChange({ align })} />
      </>)
    case "acceptance":
      return (<>
        <RichTextField label={t("Text")} value={str(p.html)} variables={variables} onChange={html => onChange({ html })} />
        <ToggleField label={t("Name line")} value={flag(p.show_name, true)} onChange={show_name => onChange({ show_name })} />
        <ToggleField label={t("Date line")} value={flag(p.show_date, true)} onChange={show_date => onChange({ show_date })} />
        <ToggleField label={t("Signature line")} value={flag(p.show_signature, true)} onChange={show_signature => onChange({ show_signature })} />
      </>)
    case "divider":
      return (<>
        <ColourField label={t("Line colour")} value={str(p.color, "#9ca3af")} onChange={color => onChange({ color })} />
        <NumberField label={t("Thickness")} value={num(p.thickness, 1)} min={1} max={4} onChange={thickness => onChange({ thickness })} />
      </>)
    case "spacer":
      return <NumberField label={t("Height (mm)")} value={num(p.height_mm, 8)} min={2} max={80} onChange={height_mm => onChange({ height_mm })} />
    default:
      return <div style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("The text after this block starts on a new page.")}</div>
  }
}
