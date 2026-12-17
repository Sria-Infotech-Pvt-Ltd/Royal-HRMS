/** The email builder: a template's own design, made of blocks. Mirrors backend apps/accounts/email_blocks.py. */
export type BlockType = "header" | "heading" | "text" | "image" | "button" | "details" | "divider" | "spacer" | "columns" | "callout" | "footer"

export type BlockProps = Record<string, unknown>

export interface LayoutBlock {
  id: string
  type: BlockType
  props: BlockProps
}

export interface LayoutSettings {
  width: number
  font: "sans" | "serif" | "mono"
  radius: number
  accent: string
  page_bg: string
  content_bg: string
  text_color: string
  dark_page_bg: string
  dark_content_bg: string
  dark_text_color: string
}

export interface LayoutDesign {
  settings: LayoutSettings
  blocks: LayoutBlock[]
}

export interface LayoutPayload {
  template_id: number
  template_name: string
  variables: string[]
  has_layout: boolean
  is_active: boolean
  version: number
  data: LayoutDesign
}

export interface LayoutOutcome {
  isOk: boolean
  message: string
}

export type PreviewMode = "light" | "dark"
export type PreviewDevice = "desktop" | "phone"
