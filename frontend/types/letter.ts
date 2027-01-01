export type LetterBlockType = "meta" | "heading" | "paragraph" | "section" | "details" | "table" | "salary_table" | "signature" | "acceptance" | "divider" | "spacer" | "page_break"

export type LetterProps = Record<string, unknown>

export interface LetterBlock {
  id: string
  type: LetterBlockType
  props: LetterProps
}

export interface LetterData {
  blocks: LetterBlock[]
}

export interface LetterSummary {
  id: string
  code: string
  name: string
  letter_type: string
  letter_type_label: string
  is_active: boolean
  version: number
  page_design_id: string | null
  updated_at: string
}

export interface LetterVariable {
  key: string
  label: string
}

export interface LetterDetail extends LetterSummary {
  data: LetterData
  block_types: LetterBlockType[]
  variables: LetterVariable[]
}

export interface FooterColumn {
  title: string
  lines: string[]
}

export interface PageDesign {
  id: string
  name: string
  banner_url: string | null
  background_url: string | null
  banner_height_mm: number
  banner_first_page_only: boolean
  footer_url: string | null
  footer_columns: FooterColumn[]
  footer_bg: string
  footer_text: string
  footer_height_mm: number
  font: "sans" | "serif"
  font_size: number
  margin_side_mm: number
  show_page_number: boolean
  is_default: boolean
  /** "letter" for the PDF letters, "certificate" for certificates; each has its own list of designs. */
  layout: "letter" | "certificate"
  accent_color: string
  style: CertificateStyle
}

/** A box over the artwork that hides text already printed in it; x, y, w, h are fractions of the page from the top left. colour "" copies the artwork's colour around the box. */
export interface CoverArea {
  x: number
  y: number
  w: number
  h: number
  colour: string
}

export interface CertificateStyle {
  title_font: string
  script_font: string
  values_font: string
  frame: string
  show_seal: boolean
  show_values: boolean
  inset_top_mm: number
  inset_bottom_mm: number
  inset_side_mm: number
  covers: CoverArea[]
  /** Where the employee's name is printed when the design is the artwork plus the name only; null prints the certificate wording. */
  name_area: CoverArea | null
}

export interface LetterListPayload {
  results: LetterSummary[]
  count: number
}

export interface IssuableLetter {
  code: string
  name: string
  letter_type: string
}

export interface IssuedLetterRow {
  id: string
  name: string
  version: number
  issued_at: string
  issued_by: string
  emailed_to: string
  /** False for a letter that shows pay, when you may not see salaries. */
  can_open?: boolean
}

export interface EmployeeLettersPayload {
  available: IssuableLetter[]
  results: IssuedLetterRow[]
  count: number
}

export interface IssueOutcome {
  isOk: boolean
  message: string
}

export interface LetterVersionRow {
  number: number
  note: string
  created_at: string
  created_by: string
}

export interface LetterVersionsPayload {
  current: number
  versions: LetterVersionRow[]
}


/** The first page of an uploaded PDF, drawn as a picture so the banner and footer can be marked. */
export interface PdfPagePreview {
  image: string
  width: number
  height: number
  page_count: number
  colours: string[]
}
