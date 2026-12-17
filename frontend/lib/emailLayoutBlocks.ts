import type { BlockProps, BlockType, LayoutBlock, LayoutSettings } from "@/types/emailLayout"

export interface BlockMeta {
  type: BlockType
  label: string
  icon: string
}

/** The blocks HR can add, in the order they appear in the palette. Labels are looked up with t() where they are shown. */
export const BLOCK_META: BlockMeta[] = [
  { type: "header", label: "Logo header", icon: "ti-photo" },
  { type: "heading", label: "Heading", icon: "ti-heading" },
  { type: "text", label: "Text", icon: "ti-align-left" },
  { type: "image", label: "Image", icon: "ti-photo-edit" },
  { type: "button", label: "Button", icon: "ti-click" },
  { type: "details", label: "Details card", icon: "ti-list-details" },
  { type: "columns", label: "Two columns", icon: "ti-columns" },
  { type: "callout", label: "Callout", icon: "ti-info-square" },
  { type: "divider", label: "Divider", icon: "ti-minus" },
  { type: "spacer", label: "Spacer", icon: "ti-arrows-vertical" },
  { type: "footer", label: "Footer", icon: "ti-layout-bottombar" },
]

export const DEFAULT_SETTINGS: LayoutSettings = {
  width: 600, font: "sans", radius: 16, accent: "#4f46e5",
  page_bg: "#eef0f7", content_bg: "#ffffff", text_color: "#1f2937",
  dark_page_bg: "#0f172a", dark_content_bg: "#1e293b", dark_text_color: "#e5e7eb",
}

const DEFAULT_PROPS: Record<BlockType, BlockProps> = {
  header: { logo_position: "left", logo_size: "medium", show_name: false },
  heading: { text: "Your heading", size: "lg", align: "left" },
  text: { html: "<p>Write your message here. Use {employee_name} style variables.</p>", size: 15, align: "left" },
  image: { url: "https://", alt: "", width: 100, align: "center", radius: 0 },
  button: { label: "Click here", url: "https://", align: "center", radius: 10, full_width: false },
  details: { rows: [{ label: "Label", value: "Value" }] },
  divider: { color: "#e5e7eb", thickness: 1 },
  spacer: { height: 24 },
  columns: { ratio: "50-50", left: "<p>Left column</p>", right: "<p>Right column</p>", size: 14 },
  callout: { text: "A short note", tone: "info" },
  footer: { show_address: true, show_website: true, note: "", align: "left" },
}

let counter = 0

export function newBlockId(): string {
  counter += 1
  return `b${Date.now().toString(36)}${counter}`
}

export function newBlock(type: BlockType): LayoutBlock {
  return { id: newBlockId(), type, props: structuredClone(DEFAULT_PROPS[type]) }
}

export function blockLabel(type: BlockType): string {
  return BLOCK_META.find(meta => meta.type === type)?.label ?? type
}
