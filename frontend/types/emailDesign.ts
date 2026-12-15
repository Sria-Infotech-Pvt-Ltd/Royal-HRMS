/** The mail design an administrator can change (Settings > Email Design). */
export interface EmailDesign {
  accent_color: string
  hero_color: string
  show_title_band: boolean
  footer_note: string
  updated_at: string | null
}

export type EmailDesignDraft = Omit<EmailDesign, "updated_at">

export interface EmailDesignPreviewResult {
  subject: string
  html: string
}
