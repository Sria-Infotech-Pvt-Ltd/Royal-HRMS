"use client";

// A labelled colour setting: a swatch plus the #hex code. Clicking opens the Standard / Custom colour panel.

import { useEffect, useRef, useState } from "react";
import { useT } from "@/hooks/useI18n";
import ColourPanel, { HEX_COLOUR } from "@/components/ColourPanel";

interface Props { label: string; hint?: string; value: string; onChange: (value: string) => void; themeColours?: string[] }

export default function ColourField({ label, hint, value, onChange, themeColours }: Props) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const isOk = HEX_COLOUR.test(value);

  useEffect(() => {
    if (!isOpen) return;
    const close = (event: MouseEvent) => { if (box.current && !box.current.contains(event.target as Node)) setIsOpen(false); };   // a DOM event target is always a Node
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [isOpen]);

  return (
    <div className="field-group" ref={box} style={{ position: "relative" }}>
      <label className="field-label">{label}</label>
      <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
        <button type="button" aria-label={`${label}: ${t("Choose a colour")}`} aria-expanded={isOpen} onClick={() => setIsOpen(open => !open)}
          style={{ width: 44, height: 38, borderRadius: 8, cursor: "pointer", border: "1px solid var(--border)", background: isOk ? value : "#000000", boxShadow: "inset 0 0 0 3px #fff" }} />
        <input className="field-input" aria-label={`${label} (#rrggbb)`} value={value} maxLength={7} spellCheck={false} onChange={event => onChange(event.target.value)} style={{ maxWidth: 140, fontFamily: "monospace" }} />
      </div>
      {(hint || !isOk) && <div style={{ fontSize: 12, color: isOk ? "var(--text-3)" : "var(--error)", marginTop: 4 }}>{isOk ? hint : t("Use a colour like #4f46e5 (a # and six hex digits).")}</div>}
      {isOpen && <div style={{ position: "absolute", zIndex: 30, top: 70, left: 0 }}><ColourPanel value={value} themeColours={themeColours} onPick={colour => { onChange(colour); setIsOpen(false); }} /></div>}
    </div>
  );
}
