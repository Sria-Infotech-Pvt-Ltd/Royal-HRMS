"use client";

import { useState } from "react";
import ColourCustomPicker from "@/components/ColourCustomPicker";
import { useT } from "@/hooks/useI18n";
import { CUSTOM_COLOUR_KEYS, CUSTOM_COLOUR_LABELS, wasAdjusted, type CustomColourKey, type CustomColours } from "@/lib/themeColors";

interface CustomColourEditorProps {
  custom: CustomColours;
  onChange: (custom: CustomColours) => void;
}

function without(custom: CustomColours, key: CustomColourKey): CustomColours {
  const rest: CustomColours = { ...custom };
  delete rest[key];
  return rest;
}

// What each colour box shows when the person has not picked one: the colour the theme already uses.
const THEME_VARIABLE: Record<CustomColourKey, string> = {
  brand: "--brand", background: "--ground", card: "--surface", text: "--ink", header: "--surface",
};

function shownColour(key: CustomColourKey, custom: CustomColours): string {
  const picked = custom[key];
  if (picked) return picked;
  const computed = getComputedStyle(document.documentElement).getPropertyValue(THEME_VARIABLE[key]).trim();
  return /^#[0-9a-f]{6}$/i.test(computed) ? computed : "#7c3aed";
}

// Pickers for the person's own colours. Text colours are kept readable automatically (see lib/themeColors.ts).
export default function CustomColourEditor({ custom, onChange }: CustomColourEditorProps) {
  const t = useT();
  const hasAny = Object.keys(custom).length > 0;
  const [openKey, setOpenKey] = useState<CustomColourKey | null>(null);
  return (
    <div>
      <div style={{ display: "grid", gap: 6 }}>
        {CUSTOM_COLOUR_KEYS.map(key => (
          <div key={key}>
            <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 12.5, fontWeight: 600, color: "var(--ink)" }}>
              <span style={{ flex: 1 }}>{t(CUSTOM_COLOUR_LABELS[key])}</span>
              <button type="button" aria-label={t(CUSTOM_COLOUR_LABELS[key])} aria-expanded={openKey === key} onClick={() => setOpenKey(openKey === key ? null : key)}
                style={{ display: "flex", alignItems: "center", gap: 8, width: 132, height: 34, padding: "0 10px", borderRadius: 10, cursor: "pointer", fontSize: 12.5, fontFamily: "monospace", color: "var(--ink)", background: "var(--surface)", border: `1.5px solid ${openKey === key ? "var(--brand)" : "var(--line)"}` }}>
                <span aria-hidden="true" style={{ width: 16, height: 16, borderRadius: "50%", background: shownColour(key, custom), boxShadow: "inset 0 0 0 1px rgba(0,0,0,.2)" }} />
                {shownColour(key, custom).toUpperCase()}
              </button>
              {custom[key] && (
                <button type="button" aria-label={`${t("Reset")}: ${t(CUSTOM_COLOUR_LABELS[key])}`} onClick={() => onChange(without(custom, key))} style={{ border: 0, background: "none", color: "var(--muted)", cursor: "pointer", fontSize: 12 }}>
                  <i className="ti ti-x" aria-hidden="true" />
                </button>
              )}
            </div>
            {openKey === key && (
              <div style={{ margin: "8px 0 6px", padding: 12, borderRadius: 12, border: "1px solid var(--line)", background: "var(--surface)", boxShadow: "0 8px 24px rgba(16,24,40,.12)" }}>
                <ColourCustomPicker value={shownColour(key, custom)} onChange={() => undefined} onApply={colour => { onChange({ ...custom, [key]: colour.toLowerCase() }); setOpenKey(null); }} />
              </div>
            )}
          </div>
        ))}
      </div>
      {wasAdjusted(custom) && (
        <p role="status" style={{ margin: "8px 0 0", fontSize: 11, color: "var(--muted)", lineHeight: 1.4 }}>
          {t("Some colours were adjusted a little so the text stays easy to read.")}
        </p>
      )}
      {hasAny && (
        <button type="button" onClick={() => onChange({})} style={{
          marginTop: 10, width: "100%", padding: "7px 10px", borderRadius: 9, border: "1px solid var(--line)", background: "var(--surface)",
          color: "var(--ink-2)", fontSize: 12, fontWeight: 600, cursor: "pointer",
        }}>{t("Reset to the theme colours")}</button>
      )}
    </div>
  );
}
