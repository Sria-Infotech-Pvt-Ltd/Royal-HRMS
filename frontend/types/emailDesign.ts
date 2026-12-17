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
  updated_at: string | null
}

export type EmailDesignDraft = Omit<EmailDesign, "updated_at">

export interface EmailDesignPreviewResult {
  subject: string
  html: string
}
