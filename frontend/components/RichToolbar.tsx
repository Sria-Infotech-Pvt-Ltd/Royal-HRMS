"use client";

// The formatting bar of the template editors: font, size, headings, text and highlight colour (Standard / Custom panel), alignment,
// lists, indent, quote, link, line, table, picture, undo and redo. It only reports the command; the editor runs it on the selection.

import { useEffect, useRef, useState } from "react";
import { useT } from "@/hooks/useI18n";
import ColourPanel from "@/components/ColourPanel";

interface Props {
  onCommand: (command: string, argument?: string) => void;
  themeColours?: string[];
  /** Only the styles a letter or mail block keeps: no table, picture or line. */
  isBasic?: boolean;
}

const FONTS = ["Arial", "Georgia", "Verdana", "Tahoma", "Times New Roman", "Courier New"];
const SIZES: [string, string][] = [["1", "10"], ["2", "13"], ["3", "16"], ["4", "18"], ["5", "24"], ["6", "32"], ["7", "48"]];
const BLOCKS: [string, string][] = [["P", "Paragraph"], ["H1", "Heading 1"], ["H2", "Heading 2"], ["H3", "Heading 3"]];
const TABLE_HTML = "<table style=\"border-collapse:collapse;width:100%\"><tbody>" + "<tr><td style=\"border:1px solid #cbd5e1;padding:6px\">&nbsp;</td><td style=\"border:1px solid #cbd5e1;padding:6px\">&nbsp;</td><td style=\"border:1px solid #cbd5e1;padding:6px\">&nbsp;</td></tr>".repeat(3) + "</tbody></table><p></p>";

type Button = { command: string; icon: string; tip: string; argument?: string };
const GROUPS: Button[][] = [
  [{ command: "bold", icon: "ti-bold", tip: "Bold" }, { command: "italic", icon: "ti-italic", tip: "Italic" }, { command: "underline", icon: "ti-underline", tip: "Underline" }, { command: "strikeThrough", icon: "ti-strikethrough", tip: "Strikethrough" }, { command: "subscript", icon: "ti-subscript", tip: "Subscript" }, { command: "superscript", icon: "ti-superscript", tip: "Superscript" }],
  [{ command: "justifyLeft", icon: "ti-align-left", tip: "Align left" }, { command: "justifyCenter", icon: "ti-align-center", tip: "Align center" }, { command: "justifyRight", icon: "ti-align-right", tip: "Align right" }, { command: "justifyFull", icon: "ti-align-justified", tip: "Justify" }],
  [{ command: "insertUnorderedList", icon: "ti-list", tip: "Bullet list" }, { command: "insertOrderedList", icon: "ti-list-numbers", tip: "Numbered list" }, { command: "outdent", icon: "ti-indent-decrease", tip: "Decrease indent" }, { command: "indent", icon: "ti-indent-increase", tip: "Increase indent" }, { command: "formatBlock", argument: "BLOCKQUOTE", icon: "ti-quote", tip: "Quote" }],
  [{ command: "createLink", icon: "ti-link", tip: "Insert link" }, { command: "unlink", icon: "ti-unlink", tip: "Remove link" }, { command: "insertHorizontalRule", icon: "ti-minus", tip: "Horizontal line" }, { command: "insertTable", icon: "ti-table", tip: "Insert table" }, { command: "insertImage", icon: "ti-photo", tip: "Insert image" }],
  [{ command: "undo", icon: "ti-arrow-back-up", tip: "Undo" }, { command: "redo", icon: "ti-arrow-forward-up", tip: "Redo" }, { command: "removeFormat", icon: "ti-clear-formatting", tip: "Clear format" }],
];

const iconButton: React.CSSProperties = { width: 30, height: 30, display: "grid", placeItems: "center", background: "none", border: 0, borderRadius: 6, cursor: "pointer", color: "var(--on-variant)", fontSize: 16 };
const selectStyle: React.CSSProperties = { height: 30, border: "1px solid var(--outline-v)", borderRadius: 6, background: "var(--surface)", fontSize: 12.5, color: "var(--on-bg)", padding: "0 6px" };

function ColourButton({ icon, tip, command, themeColours, allowNone, onCommand }: { icon: string; tip: string; command: string; themeColours?: string[]; allowNone?: boolean; onCommand: Props["onCommand"] }) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const [current, setCurrent] = useState("#000000");
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!isOpen) return;
    const close = (event: MouseEvent) => { if (box.current && !box.current.contains(event.target as Node)) setIsOpen(false); };   // a DOM event target is always a Node
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [isOpen]);
  const pick = (colour: string) => { setCurrent(colour); onCommand(command, colour); setIsOpen(false); };
  return (
    <span ref={box} style={{ position: "relative" }}>
      <button type="button" title={t(tip)} aria-label={t(tip)} aria-expanded={isOpen} onMouseDown={event => event.preventDefault()} onClick={() => setIsOpen(open => !open)} style={{ ...iconButton, position: "relative" }}>
        <i className={`ti ${icon}`} />
        <span style={{ position: "absolute", left: 7, right: 7, bottom: 3, height: 3, borderRadius: 2, background: current }} />
      </button>
      {isOpen && <div style={{ position: "absolute", zIndex: 40, top: 34, left: 0 }}><ColourPanel value={current} themeColours={themeColours} allowNone={allowNone} onPick={pick} onNone={() => pick("transparent")} /></div>}
    </span>
  );
}

const ADVANCED_ONLY = new Set(["insertHorizontalRule", "insertTable", "insertImage"]);

export default function RichToolbar({ onCommand, themeColours, isBasic = false }: Props) {
  const t = useT();
  const divider = <span aria-hidden="true" style={{ width: 1, height: 18, background: "var(--outline-v)", margin: "0 4px" }} />;
  return (
    <div role="toolbar" aria-label={t("Formatting")} style={{ display: "flex", alignItems: "center", gap: 2, flexWrap: "wrap", padding: "6px 8px", border: "1.5px solid var(--outline-v)", borderBottom: "none", borderRadius: "var(--radius) var(--radius) 0 0", background: "var(--bg-low)" }}>
      <select aria-label={t("Paragraph style")} defaultValue="P" style={selectStyle} onChange={event => onCommand("formatBlock", event.target.value)}>
        {BLOCKS.map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
      </select>
      <select aria-label={t("Font")} defaultValue="" style={{ ...selectStyle, maxWidth: 120 }} onChange={event => { if (event.target.value) onCommand("fontName", event.target.value); }}>
        <option value="">{t("Font")}</option>
        {FONTS.map(font => <option key={font} value={font}>{font}</option>)}
      </select>
      <select aria-label={t("Font size")} defaultValue="" style={{ ...selectStyle, width: 64 }} onChange={event => { if (event.target.value) onCommand("fontSize", event.target.value); }}>
        <option value="">{t("Size")}</option>
        {SIZES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
      {divider}
      <ColourButton icon="ti-letter-a" tip="Text colour" command="foreColor" themeColours={themeColours} onCommand={onCommand} />
      <ColourButton icon="ti-highlight" tip="Highlight colour" command="hiliteColor" themeColours={themeColours} allowNone onCommand={onCommand} />
      {GROUPS.map((group, index) => (isBasic && group.every(button => ADVANCED_ONLY.has(button.command))) ? null : (
        <span key={index} style={{ display: "contents" }}>
          {divider}
          {group.filter(button => !(isBasic && ADVANCED_ONLY.has(button.command))).map(button => (
            <button key={button.command + (button.argument ?? "")} type="button" title={t(button.tip)} aria-label={t(button.tip)} onMouseDown={event => { event.preventDefault(); onCommand(button.command === "insertTable" ? "insertHTML" : button.command, button.command === "insertTable" ? TABLE_HTML : button.argument); }}
              style={iconButton} onMouseEnter={event => (event.currentTarget.style.background = "var(--bg-mid)")} onMouseLeave={event => (event.currentTarget.style.background = "none")}>
              <i className={`ti ${button.icon}`} />
            </button>
          ))}
        </span>
      ))}
    </div>
  );
}
