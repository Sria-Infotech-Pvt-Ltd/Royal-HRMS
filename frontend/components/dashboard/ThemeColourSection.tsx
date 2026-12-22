"use client";

// The colour part of the theme menu, laid out like the Office colour menu: a "Standard" tab (the ready theme colours, then a grid of
// colours and shades for the main colour) and a "Custom" tab (your own main, background, card, text and header colours).

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useTheme } from "@/hooks/useTheme";
import { StandardColours } from "@/components/ColourPanel";
import CustomColourEditor from "@/components/dashboard/CustomColourEditor";
import { ACCENT_LABELS, THEME_ACCENTS } from "@/lib/theme";

export default function ThemeColourSection() {
  const t = useT();
  const { theme, choose } = useTheme();
  const [tab, setTab] = useState<"standard" | "custom">("standard");
  const tabButton = (id: "standard" | "custom", label: string) => (
    <button type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
      style={{ flex: 1, padding: "8px 4px", border: 0, borderRadius: 9, cursor: "pointer", fontSize: 13, fontWeight: tab === id ? 700 : 500, color: tab === id ? "var(--brand-ink)" : "var(--muted)", background: tab === id ? "var(--surface)" : "transparent", boxShadow: tab === id ? "0 1px 4px rgba(16,24,40,.14)" : "none" }}>
      {label}
    </button>
  );
  return (
    <div>
      <div role="tablist" style={{ display: "flex", gap: 4, padding: 4, marginBottom: 14, borderRadius: 12, background: "var(--bg-low, rgba(0,0,0,.04))" }}>
        {tabButton("standard", t("Standard"))}{tabButton("custom", t("Custom"))}
      </div>
      {tab === "standard" ? (
        <div>
          <div style={{ fontSize: 12.5, fontWeight: 700 }}>{t("Theme colours")}</div>
          <div style={{ fontSize: 11.5, color: "var(--muted)", margin: "2px 0 8px" }}>{t("Colours associated with the theme")}</div>
          <div role="group" aria-label={t("Colour")} style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 8, marginBottom: 14 }}>
            {THEME_ACCENTS.map(accent => {
              const isSelected = theme.accent === accent && !theme.custom.brand;
              return (
                <button key={accent} type="button" aria-pressed={isSelected} onClick={() => { const { brand: _unused, ...rest } = theme.custom; choose({ accent, custom: rest }); }}
                  style={{ display: "flex", alignItems: "center", gap: 9, padding: "8px 10px", borderRadius: 10, cursor: "pointer", textAlign: "left", fontSize: 12.5, fontWeight: 600, color: "var(--ink)", background: isSelected ? "var(--brand-tint)" : "var(--surface)", border: `1px solid ${isSelected ? "var(--brand)" : "var(--line)"}` }}>
                  <span aria-hidden="true" style={{ width: 20, height: 20, borderRadius: 5, background: ACCENT_LABELS[accent].swatch, flex: "none", boxShadow: "inset 0 0 0 1px rgba(0,0,0,.15)" }} />
                  <span style={{ flex: 1, minWidth: 0 }}>{t(ACCENT_LABELS[accent].label)}</span>
                  {isSelected && <i className="ti ti-check" aria-hidden="true" style={{ color: "var(--brand-ink)" }} />}
                </button>
              );
            })}
          </div>
          <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 8 }}>{t("Main colour")}</div>
          <StandardColours value={theme.custom.brand ?? ""} onPick={colour => choose({ custom: { ...theme.custom, brand: colour.toLowerCase() } })} />
        </div>
      ) : (
        <CustomColourEditor custom={theme.custom} onChange={custom => choose({ custom })} />
      )}
    </div>
  );
}
