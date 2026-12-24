"use client";

import { useEffect, useRef, useState } from "react";
import { useTheme } from "@/hooks/useTheme";
import { useT } from "@/hooks/useI18n";
import ThemeStyleChoices from "@/components/dashboard/ThemeStyleChoices";
import ThemeColourSection from "@/components/dashboard/ThemeColourSection";
import { MODE_LABELS, THEME_MODES } from "@/lib/theme";

const MODE_ICONS = { system: "ti-device-desktop", light: "ti-sun", dark: "ti-moon" } as const;
const SECTION_LABEL = { fontSize: 11, fontWeight: 700, letterSpacing: ".06em", textTransform: "uppercase", color: "var(--muted)", margin: "0 0 8px" } as const;

// The header button for choosing the colour theme: light / dark / match device, and an accent colour.
export default function ThemePicker() {
  const t = useT();
  const { theme, choose } = useTheme();
  const [isOpen, setIsOpen] = useState(false);
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isOpen) return undefined;
    const onPointer = (event: MouseEvent) => { if (!container.current?.contains(event.target as Node)) setIsOpen(false); };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") setIsOpen(false); };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onPointer); document.removeEventListener("keydown", onKey); };
  }, [isOpen]);

  return (
    <div ref={container} style={{ position: "relative" }}>
      <button type="button" className="iconbtn" title={t("Theme")} aria-label={t("Theme")} aria-haspopup="dialog" aria-expanded={isOpen} onClick={() => setIsOpen(open => !open)}>
        <i className="ti ti-palette" aria-hidden="true" style={{ fontSize: 16 }} />
      </button>
      {isOpen && (
        <div role="dialog" aria-label={t("Choose a theme")} style={{
          position: "absolute", right: 0, top: "calc(100% + 8px)", width: 348, maxWidth: "calc(100vw - 24px)", maxHeight: "min(80vh, 680px)", overflowY: "auto", padding: "0 16px 16px", zIndex: 60, background: "var(--surface)",
          border: "1px solid var(--line)", borderRadius: 18, boxShadow: "0 20px 56px rgba(20,16,40,.22)",
        }}>
          <header style={{ position: "sticky", top: 0, zIndex: 1, display: "flex", alignItems: "center", gap: 10, margin: "0 -16px 14px", padding: "14px 16px 12px", background: "var(--surface)", borderBottom: "1px solid var(--line)" }}>
            <span aria-hidden="true" style={{ width: 32, height: 32, borderRadius: 10, display: "grid", placeItems: "center", color: "#fff", background: "linear-gradient(135deg, var(--brand), color-mix(in srgb, var(--brand) 60%, #fff))" }}><i className="ti ti-palette" /></span>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontSize: 14.5, fontWeight: 800, color: "var(--ink)" }}>{t("Choose a theme")}</div>
              <div style={{ fontSize: 11.5, color: "var(--muted)" }}>{t("Appearance, look and colours")}</div>
            </div>
            <button type="button" aria-label={t("Close")} onClick={() => setIsOpen(false)} style={{ border: 0, background: "none", cursor: "pointer", color: "var(--muted)", fontSize: 16 }}><i className="ti ti-x" aria-hidden="true" /></button>
          </header>
          <p style={SECTION_LABEL}>{t("Appearance")}</p>
          <div role="group" aria-label={t("Appearance")} style={{ display: "flex", gap: 4, padding: 4, marginBottom: 16, borderRadius: 12, background: "var(--bg-low, rgba(0,0,0,.04))" }}>
            {THEME_MODES.map(mode => {
              const isSelected = theme.mode === mode;
              return (
                <button key={mode} type="button" aria-pressed={isSelected} onClick={() => choose({ mode })} style={{
                  flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 3, padding: "8px 4px", fontSize: 11.5, fontWeight: 700, borderRadius: 9, cursor: "pointer", lineHeight: 1.25, border: 0,
                  background: isSelected ? "var(--surface)" : "transparent", color: isSelected ? "var(--brand-ink)" : "var(--muted)",
                  boxShadow: isSelected ? "0 1px 4px rgba(16,24,40,.14), inset 0 0 0 1.5px var(--brand)" : "none",
                }}><i className={`ti ${MODE_ICONS[mode]}`} aria-hidden="true" style={{ fontSize: 16 }} />{t(MODE_LABELS[mode])}</button>
              );
            })}
          </div>
          <p style={SECTION_LABEL}>{t("Look")}</p>
          <div style={{ marginBottom: 16 }}>
            {/* The pure-black look only exists in dark, so choosing it also switches the page to dark. */}
            <ThemeStyleChoices selected={theme.style} onSelect={style => choose(style === "amoled" ? { style, mode: "dark" } : { style })} />
          </div>
          <p style={SECTION_LABEL}>{t("Colour")}</p>
          <ThemeColourSection />
        </div>
      )}
    </div>
  );
}
