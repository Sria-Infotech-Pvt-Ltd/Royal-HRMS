/** The mail design an administrator can change (Settings > Email Design). */
export type LogoPosition = "left" | "center" | "right"
export type LogoSize = "small" | "medium" | "large"
export type HeaderStyle = "white" | "tinted" | "accent" | "dark"

export interface EmailDesign {
  accent_color: string
  hero_color: string
  show_title_band: boolean
  footer_note: string
  logo_position: LogoPosition
  logo_size: LogoSize
  header_style: HeaderStyle
  show_company_name: boolean
  show_header_divider: boolean
  /** The pictures on the live design (made from an uploaded file); they are changed by saved designs, not by the form. */
  banner_url: string | null
  footer_url: string | null
  updated_at: string | null
}

export type EmailDesignDraft = Omit<EmailDesign, "updated_at" | "banner_url" | "footer_url">

/** A saved design made from an uploaded image, PDF or Word file. */
export interface EmailDesignPreset {
  id: string
  name: string
  accent_color: string
  hero_color: string
  banner_url: string | null
  footer_url: string | null
  is_default: boolean
  created_at: string
}

/** What the import screen shows after a file is read: the page (image, PDF) or the file's pictures (Word), and its main colours. */
export interface EmailImportPreview {
  kind: "image" | "pdf" | "docx"
  colours: string[]
  image?: string
  pictures?: { index: number; image: string; width: number; height: number }[]
}

export interface EmailDesignPreviewResult {
  subject: string
  html: string
}
