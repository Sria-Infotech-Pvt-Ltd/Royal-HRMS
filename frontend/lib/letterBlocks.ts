import type { LetterBlock, LetterBlockType, LetterProps } from "@/types/letter"

export const LETTER_BLOCK_META: { type: LetterBlockType; label: string; icon: string }[] = [
  { type: "meta", label: "Reference and date", icon: "ti-hash" },
  { type: "heading", label: "Heading", icon: "ti-heading" },
  { type: "paragraph", label: "Text", icon: "ti-align-left" },
  { type: "section", label: "Section", icon: "ti-section" },
  { type: "details", label: "Details card", icon: "ti-list-details" },
  { type: "table", label: "Table", icon: "ti-table" },
  { type: "salary_table", label: "Salary table", icon: "ti-report-money" },
  { type: "signature", label: "Signature", icon: "ti-signature" },
  { type: "acceptance", label: "Acceptance box", icon: "ti-checkbox" },
  { type: "divider", label: "Divider", icon: "ti-minus" },
  { type: "spacer", label: "Spacer", icon: "ti-arrow-autofit-height" },
  { type: "page_break", label: "New page", icon: "ti-file-plus" },
]

const DEFAULTS: Record<LetterBlockType, LetterProps> = {
  meta: { left: "Ref: {reference}", right: "{letter_date}" },
  heading: { text: "Heading", size: "md", align: "center", underline: true },
  paragraph: { html: "<p>Write here.</p>", align: "justify" },
  section: { title: "SECTION TITLE", html: "<p>Write here.</p>", align: "justify" },
  details: { rows: [{ label: "Name", value: "{employee_name}" }], label_width: 35 },
  table: { columns: 2, has_header: true, rows: [["Heading", "Heading"], ["", ""]] },
  salary_table: { title: "" },
  signature: { lines: ["Sincerely,", "For {company_name}", "Director"], align: "left", space_mm: 16 },
  acceptance: { html: "<p>I have read, understood and agree to the terms herein.</p>", show_name: true, show_date: true, show_signature: true },
  divider: { color: "#9ca3af", thickness: 1 },
  spacer: { height_mm: 8 },
  page_break: {},
}

export function newLetterBlockId(): string {
  return `b${Math.random().toString(36).slice(2, 9)}`
}

export function newLetterBlock(type: LetterBlockType): LetterBlock {
  return { id: newLetterBlockId(), type, props: structuredClone(DEFAULTS[type]) }
}

export function letterBlockLabel(type: LetterBlockType): string {
  return LETTER_BLOCK_META.find(item => item.type === type)?.label ?? type
}
