"use client"

import { useEffect, useRef } from "react"
import { usePromptDialog } from "@/components/DialogProvider"
import { useT } from "@/hooks/useI18n"
import RichToolbar from "@/components/RichToolbar"
import { useFetch } from "@/hooks/useFetch"
import { API } from "@/lib/api/endpoints"
import type { EmailDesign } from "@/types/emailDesign"

interface Props {
  label: string
  value: string
  variables: string[]
  onChange: (html: string) => void
}

/** A small rich text box: bold, italic, underline, list, link, and a menu to drop a template variable at the cursor. The server keeps only safe tags. */
export default function RichTextField({ label, value, variables, onChange }: Props) {
  const t = useT()
  const box = useRef<HTMLDivElement>(null)
  const ask = usePromptDialog()
  // The company's mail colours, shown as "Theme colours" in the colour panel (empty if the design cannot be read).
  const design = useFetch<EmailDesign>(API.settings.emailDesign)
  const themeColours = design.data ? [design.data.accent_color, design.data.hero_color] : []

  // Show new content only when it differs from what is typed, so the cursor never jumps while typing.
  useEffect(() => {
    if (box.current && box.current.innerHTML !== value) box.current.innerHTML = value
  }, [value])

  function run(command: string, argument?: string) {
    box.current?.focus()
    document.execCommand("styleWithCSS", false, "true")   // colours and sizes as inline styles, which the server keeps
    document.execCommand(command, false, argument)
    if (box.current) onChange(box.current.innerHTML)
  }

  async function addLink() {
    // The dialog takes the focus, so the selected words are remembered and selected again before the link is made.
    const selection = window.getSelection()
    const range = selection && selection.rangeCount > 0 ? selection.getRangeAt(0).cloneRange() : null
    const url = await ask({ title: t("Link"), inputLabel: t("Link address (https://…)"), initialValue: "https://" })
    if (!url) return
    if (range) { selection?.removeAllRanges(); selection?.addRange(range) }
    run("createLink", url)
  }

  return (
    <div className="field-group">
      <div className="field-label">{label}</div>
      <RichToolbar isBasic themeColours={themeColours} onCommand={(command, argument) => { if (command === "createLink") void addLink(); else run(command, argument) }} />
      <div style={{ display: "flex", flexWrap: "wrap", gap: 4, margin: "6px 0" }}>
        {variables.length > 0 && (
          <select className="field-input field-select" aria-label={t("Insert variable")} value="" style={{ width: "auto", minWidth: 130 }}
            onChange={event => { if (event.target.value) run("insertText", `{${event.target.value}}`) }}>
            <option value="">{t("Insert variable")}</option>
            {variables.map(name => <option key={name} value={name.replace(/[{}]/g, "")}>{`{${name.replace(/[{}]/g, "")}}`}</option>)}
          </select>
        )}
      </div>
      <div ref={box} contentEditable suppressContentEditableWarning role="textbox" aria-multiline="true" aria-label={label}
        onInput={event => onChange((event.currentTarget as HTMLDivElement).innerHTML)}
        style={{ minHeight: 90, padding: 10, border: "1px solid var(--border)", borderRadius: 8, fontSize: 14, lineHeight: 1.6, background: "var(--surface)" }} />
    </div>
  )
}
