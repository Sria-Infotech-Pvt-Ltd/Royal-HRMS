"use client";

// The Custom tab of the colour panel: drag in the colour square for shade, the rainbow bar for hue, or type a #hex code. A pipette picks
// a colour from the screen where the browser allows it, and "Currently used" lists the colours picked lately.

import { useRef, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { hexToHsv, hsvToHex, type Hsv } from "@/lib/colourMath";

const HEX = /^#[0-9a-fA-F]{6}$/;
const RECENT_KEY = "aira_recent_colours";
const RECENT_MAX = 8;

interface EyeDropperApi { open: () => Promise<{ sRGBHex: string }> }

export function readRecentColours(): string[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(RECENT_KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((entry): entry is string => typeof entry === "string" && HEX.test(entry)).slice(0, RECENT_MAX) : [];
  } catch {
    return [];
  }
}

export function rememberColour(colour: string) {
  try {
    const next = [colour.toLowerCase(), ...readRecentColours().filter(entry => entry !== colour.toLowerCase())].slice(0, RECENT_MAX);
    window.localStorage.setItem(RECENT_KEY, JSON.stringify(next));
  } catch {
    // Blocked storage: the list of recent colours is only a convenience.
  }
}

function useDrag(onMove: (x: number, y: number) => void) {
  const box = useRef<HTMLDivElement>(null);
  const place = (event: React.PointerEvent) => {
    const rect = box.current?.getBoundingClientRect();
    if (!rect) return;
    onMove(Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)), Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)));
  };
  return {
    ref: box,
    onPointerDown: (event: React.PointerEvent<HTMLDivElement>) => { event.currentTarget.setPointerCapture(event.pointerId); place(event); },
    onPointerMove: (event: React.PointerEvent<HTMLDivElement>) => { if (event.currentTarget.hasPointerCapture(event.pointerId)) place(event); },
  };
}

interface Props { value: string; onChange: (colour: string) => void; onApply: (colour: string) => void }

export default function ColourCustomPicker({ value, onChange, onApply }: Props) {
  const t = useT();
  const [hsv, setHsv] = useState<Hsv>(() => hexToHsv(HEX.test(value) ? value : "#4f46e5"));
  const [text, setText] = useState(HEX.test(value) ? value.slice(1) : "4f46e5");
  const [recent] = useState<string[]>(() => (typeof window === "undefined" ? [] : readRecentColours()));
  const hex = hsvToHex(hsv);
  const hasEyeDropper = typeof window !== "undefined" && "EyeDropper" in window;

  const update = (next: Hsv) => { setHsv(next); const nextHex = hsvToHex(next); setText(nextHex.slice(1)); onChange(nextHex); };
  const setFromHex = (colour: string) => { setHsv(hexToHsv(colour)); setText(colour.slice(1)); onChange(colour); };
  const square = useDrag((x, y) => update({ ...hsv, s: x, v: 1 - y }));
  const bar = useDrag((_x, y) => update({ ...hsv, h: y * 360 }));

  async function pipette() {
    const Dropper = (window as unknown as { EyeDropper: new () => EyeDropperApi }).EyeDropper;   // only offered after the "EyeDropper" in window check above
    try { setFromHex((await new Dropper().open()).sRGBHex.toLowerCase()); } catch { /* cancelled */ }
  }

  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div style={{ display: "flex", gap: 10 }}>
        <div {...square} role="slider" aria-label={t("Shade")} aria-valuenow={Math.round(hsv.s * 100)} aria-valuetext={hex} tabIndex={0}
          style={{ position: "relative", flex: 1, height: 130, borderRadius: 8, cursor: "crosshair", touchAction: "none", background: `linear-gradient(to top, #000, transparent), linear-gradient(to right, #fff, hsl(${hsv.h}, 100%, 50%))` }}>
          <span style={{ position: "absolute", left: `${hsv.s * 100}%`, top: `${(1 - hsv.v) * 100}%`, width: 14, height: 14, marginLeft: -7, marginTop: -7, borderRadius: "50%", border: "2px solid #fff", boxShadow: "0 0 0 1px rgba(0,0,0,.4)", background: hex }} />
        </div>
        <div {...bar} role="slider" aria-label={t("Hue")} aria-valuenow={Math.round(hsv.h)} aria-valuemin={0} aria-valuemax={360} tabIndex={0}
          style={{ position: "relative", width: 20, height: 130, borderRadius: 10, cursor: "pointer", touchAction: "none", background: "linear-gradient(to bottom, #f00, #ff0, #0f0, #0ff, #00f, #f0f, #f00)" }}>
          <span style={{ position: "absolute", left: -2, right: -2, top: `${(hsv.h / 360) * 100}%`, height: 14, marginTop: -7, borderRadius: 7, border: "2px solid #fff", boxShadow: "0 0 0 1px rgba(0,0,0,.4)", background: `hsl(${hsv.h}, 100%, 50%)` }} />
        </div>
      </div>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <span aria-hidden="true" style={{ width: 36, height: 34, borderRadius: 8, flex: "none", background: hex, border: "1px solid var(--outline-v)" }} />
        <label style={{ flex: 1, display: "flex", alignItems: "center", gap: 6, height: 34, padding: "0 10px", borderRadius: 8, border: "1.5px solid var(--primary)", background: "var(--surface)" }}>
          <span aria-hidden="true" style={{ color: "var(--on-variant)" }}>#</span>
          <input aria-label={t("Colour code (#rrggbb)")} value={text} maxLength={6} spellCheck={false} style={{ flex: 1, minWidth: 0, border: 0, outline: 0, background: "transparent", fontFamily: "monospace", fontSize: 13, textTransform: "uppercase" }}
            onChange={event => { const next = event.target.value.replace(/[^0-9a-fA-F]/g, ""); setText(next); if (next.length === 6) setFromHex(`#${next.toLowerCase()}`); }} />
          {hasEyeDropper && <button type="button" aria-label={t("Pick from screen")} title={t("Pick from screen")} onClick={() => { void pipette(); }} style={{ border: 0, background: "none", cursor: "pointer", color: "var(--on-variant)" }}><i className="ti ti-color-picker" aria-hidden="true" /></button>}
        </label>
        <button type="button" className="btn btn-filled btn-sm" disabled={text.length !== 6} onMouseDown={event => event.preventDefault()} onClick={() => { rememberColour(hex); onApply(hex); }}>{t("Apply")}</button>
      </div>
      {text.length !== 6 && <div style={{ fontSize: 12, color: "var(--error)" }}>{t("Use a colour like #4f46e5 (a # and six hex digits).")}</div>}
      {recent.length > 0 && (
        <div>
          <div style={{ fontSize: 12, color: "var(--on-variant)", marginBottom: 6 }}>{t("Currently used")}</div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {recent.map(colour => <button key={colour} type="button" aria-label={colour} title={colour} onClick={() => setFromHex(colour)} style={{ width: 26, height: 26, borderRadius: 6, cursor: "pointer", background: colour, border: "1px solid rgba(0,0,0,.18)" }} />)}
          </div>
        </div>
      )}
    </div>
  );
}
