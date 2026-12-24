"use client";

// A colour chooser with two tabs, like the Office colour menu: "Standard" (a grid of ready colours and their shades, plus the
// company's theme colours) and "Custom" (any colour by picker or #hex). It only returns a colour; the caller decides what to colour.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import ColourCustomPicker from "@/components/ColourCustomPicker";

export const HEX_COLOUR = /^#[0-9a-fA-F]{6}$/;

// Base colours across the top row, then lighter tints and darker shades of each, so a whole family is one column.
const BASE_COLOURS = ["#ffffff", "#000000", "#1f3a8a", "#b8c7e8", "#2e86de", "#7cb342", "#fbc02d", "#ef7d2d", "#e53935", "#8e1b2a"];
const SHADE_ROWS: string[][] = [
  ["#f2f2f2", "#7f7f7f", "#d9d9f2", "#eef2fb", "#deebf9", "#ecf4e2", "#fef5d9", "#fde8d8", "#fbdcdc", "#f3d1d6"],
  ["#d9d9d9", "#595959", "#b4b4e6", "#d3ddf3", "#b9d5f2", "#d9e9c5", "#fceab2", "#fbd1b1", "#f6b9b8", "#e6a3ad"],
  ["#bfbfbf", "#404040", "#6f6fcb", "#a7b9e1", "#6fb0ee", "#b6d58f", "#f9d869", "#f6ab6f", "#ee8483", "#d2707f"],
  ["#a6a6a6", "#262626", "#2f2f8f", "#6d86c4", "#1f6fc0", "#7aa83f", "#d19f10", "#d1631a", "#c22b28", "#862232"],
  ["#7f7f7f", "#0d0d0d", "#1b1b5e", "#2d4a8f", "#0f4a8a", "#4a6f21", "#8c6a06", "#8c4210", "#8a1c1a", "#5a1521"],
];

interface Props {
  value: string;
  onPick: (colour: string) => void;
  /** Colours from the company's own design (accent, title band), shown under "Theme colours". */
  themeColours?: string[];
  /** Offer a "No colour" choice (for highlighting). */
  allowNone?: boolean;
  onNone?: () => void;
}

function Swatch({ colour, isActive, onPick }: { colour: string; isActive: boolean; onPick: (colour: string) => void }) {
  return (
    <button type="button" title={colour} aria-label={colour} onMouseDown={event => event.preventDefault()} onClick={() => onPick(colour)}
      style={{ width: "100%", aspectRatio: "1", borderRadius: 4, cursor: "pointer", background: colour, padding: 0, border: isActive ? "2px solid var(--primary)" : "1px solid rgba(0,0,0,.18)", outline: isActive ? "2px solid #fff" : "none", outlineOffset: -4 }} />
  );
}

/** The Standard tab on its own: ready colours and their shades, then the company's theme colours. Used by the colour panel and the theme menu. */
export function StandardColours({ value, onPick, themeColours = [] }: { value: string; onPick: (colour: string) => void; themeColours?: string[] }) {
  const t = useT();
  const current = value.toLowerCase();
  const grid = (colours: string[]) => (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(10, minmax(0, 1fr))", gap: 5 }}>
      {colours.map((colour, index) => <Swatch key={`${colour}-${index}`} colour={colour} isActive={colour === current} onPick={onPick} />)}
    </div>
  );
  return (
        <div style={{ display: "grid", gap: 6 }}>
          {grid(BASE_COLOURS)}
          <div style={{ height: 4 }} />
          {SHADE_ROWS.map((row, index) => <div key={index}>{grid(row)}</div>)}
          {themeColours.length > 0 && (
            <div style={{ marginTop: 10 }}>
              <div style={{ fontSize: 12.5, fontWeight: 700 }}>{t("Theme colours")}</div>
              <div style={{ fontSize: 11.5, color: "var(--on-variant)", margin: "2px 0 8px" }}>{t("Colours associated with the theme")}</div>
              <div style={{ display: "flex", gap: 6 }}>{themeColours.map((colour, index) => <Swatch key={`${colour}-${index}`} colour={colour} isActive={colour.toLowerCase() === current} onPick={onPick} />)}</div>
            </div>
          )}
        </div>
  );
}

export default function ColourPanel({ value, onPick, themeColours = [], allowNone = false, onNone }: Props) {
  const t = useT();
  const [tab, setTab] = useState<"standard" | "custom">("standard");
  const tabButton = (id: "standard" | "custom", label: string) => (
    <button type="button" role="tab" aria-selected={tab === id} onMouseDown={event => event.preventDefault()} onClick={() => setTab(id)}
      style={{ padding: "8px 2px", marginRight: 16, border: 0, background: "none", cursor: "pointer", fontSize: 13.5, fontWeight: tab === id ? 700 : 500, color: tab === id ? "var(--on-bg)" : "var(--on-variant)", borderBottom: tab === id ? "2px solid var(--primary)" : "2px solid transparent" }}>
      {label}
    </button>
  );
  return (
    <div role="dialog" aria-label={t("Choose a colour")} style={{ width: "min(288px, 100%)", boxSizing: "border-box", padding: 14, borderRadius: 12, background: "var(--surface)", border: "1px solid var(--outline-v)", boxShadow: "0 12px 32px rgba(16,24,40,.18)" }}>
      <div role="tablist" style={{ display: "flex", marginBottom: 12, borderBottom: "1px solid var(--outline-v)" }}>
        {tabButton("standard", t("Standard"))}{tabButton("custom", t("Custom"))}
      </div>
      {tab === "standard" ? (
        <StandardColours value={value} onPick={onPick} themeColours={themeColours} />
      ) : (
        <ColourCustomPicker value={value} onChange={() => undefined} onApply={onPick} />
      )}
      {allowNone && <button type="button" className="btn btn-ghost btn-sm" style={{ marginTop: 12 }} onMouseDown={event => event.preventDefault()} onClick={onNone}>{t("No colour")}</button>}
    </div>
  );
}
