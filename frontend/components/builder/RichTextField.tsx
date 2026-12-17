"use client"

import { useEffect, useRef } from "react"
import { usePromptDialog } from "@/components/DialogProvider"
import { useT } from "@/hooks/useI18n"

interface Props {
  label: string
  value: string
  variables: string[]
  onChange: (html: string) => void
}

const TOOLS: { command: string; icon: string; label: string }[] = [
  { command: "bold", icon: "ti-bold", label: "Bold" },
  { command: "italic", icon: "ti-italic", label: "Italic" },
  { command: "underline", icon: "ti-underline", label: "Underline" },
  { command: "insertUnorderedList", icon: "ti-list", label: "Bulleted list" },
]

/** A small rich text box: bold, italic, underline, list, link, and a menu to drop a template variable at the cursor. The server keeps only safe tags. */
export default function RichTextField({ label, value, variables, onChange }: Props) {
  const t = useT()
  const box = useRef<HTMLDivElement>(null)
  const ask = usePromptDialog()

  // Show new content only when it differs from what is typed, so the cursor never jumps while typing.
  useEffect(() => {
    if (box.current && box.current.innerHTML !== value) box.current.innerHTML = value
  }, [value])

  function run(command: string, argument?: string) {
    box.current?.focus()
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
      <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginBottom: 6 }}>
        {TOOLS.map(tool => (
          <button key={tool.command} type="button" className="btn btn-ghost btn-sm" aria-label={t(tool.label)} title={t(tool.label)} onMouseDown={event => event.preventDefault()} onClick={() => run(tool.command)}>
            <i className={`ti ${tool.icon}`} />
          </button>
        ))}
        <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Link")} title={t("Link")} onMouseDown={event => event.preventDefault()} onClick={addLink}><i className="ti ti-link" /></button>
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
