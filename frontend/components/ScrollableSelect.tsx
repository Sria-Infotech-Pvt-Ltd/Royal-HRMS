"use client";

import { useEffect, useRef, useState } from "react";

export interface ScrollableSelectOption {
  value: string;
  label: string;
  /** Second, smaller line (e.g. "10 questions · pass 70%", or why the option can't be chosen). */
  sublabel?: string;
  /** Shown but not selectable. */
  disabled?: boolean;
  /** Heading the option is listed under (options of one group should be adjacent). */
  group?: string;
}

interface Props {
  value: string;
  onChange: (value: string) => void;
  options: ScrollableSelectOption[];
  placeholder: string;
  disabled?: boolean;
  hasError?: boolean;
  maxListHeight?: number;
  /** Adds a search box at the top of the open list (matches label and sublabel). */
  searchable?: boolean;
  searchPlaceholder?: string;
  /** The options are still loading. */
  loading?: boolean;
  /** Shown when there are no options at all. */
  emptyText?: string;
  /** Accessible name of the picker button. */
  ariaLabel?: string;
}

/** Options whose label or sublabel contains the query (case-insensitive); all of them for an empty query. */
export function filterSelectOptions(options: ScrollableSelectOption[], query: string): ScrollableSelectOption[] {
  const q = query.trim().toLowerCase();
  if (!q) return options;
  return options.filter(o => `${o.label} ${o.sublabel ?? ""}`.toLowerCase().includes(q));
}

// Presentation-only replacement for a plain <select> wherever its option
// list is long enough to dominate the page. A native <select>'s open popup
// can't be height-capped or made to scroll via CSS in any browser — this
// renders the same value/onChange contract as a styled button + absolutely
// positioned, height-capped, scrollable list instead, so callers don't
// change their state model or validation at all, only how the picker opens.
export default function ScrollableSelect({
  value, onChange, options, placeholder, disabled, hasError, maxListHeight = 280,
  searchable, searchPlaceholder = "Search…", loading, emptyText = "No options", ariaLabel,
}: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function onClickOutside(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onClickOutside);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onClickOutside);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const selected = options.find(o => o.value === value);
  const shown = searchable ? filterSelectOptions(options, query) : options;

  function choose(o: ScrollableSelectOption) {
    if (o.disabled) return;
    onChange(o.value);
    setOpen(false);
    setQuery("");
  }

  return (
    <div ref={rootRef} style={{ position: "relative" }}>
      <button
        type="button"
        className={`field-input${hasError ? " field-error" : ""}`}
        disabled={disabled}
        onClick={() => { setOpen(o => !o); setQuery(""); }}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel}
        style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          width: "100%", textAlign: "left",
          cursor: disabled ? "default" : "pointer",
          background: disabled ? "var(--bg-low)" : undefined,
        }}
      >
        <span style={{
          color: selected ? "var(--on-bg)" : "var(--on-variant)",
          overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
        }}>
          {selected ? selected.label : loading ? "Loading…" : placeholder}
        </span>
        <i className={`ti ti-chevron-${open ? "up" : "down"}`} style={{ fontSize: 14, flexShrink: 0, marginLeft: 8, color: "var(--on-variant)" }} />
      </button>

      {open && !disabled && (
        <div
          style={{
            position: "absolute", top: "calc(100% + 4px)", left: 0, right: 0, zIndex: 50,
            background: "var(--surface, #fff)", border: "1.5px solid var(--outline-v)", borderRadius: "var(--radius)",
            boxShadow: "0 4px 16px rgba(0,0,0,0.12)", overflow: "hidden",
          }}
        >
          {searchable && (
            <div style={{ padding: 8, borderBottom: "1px solid var(--outline-v)" }}>
              <input
                autoFocus
                className="field-input"
                style={{ height: 34, fontSize: 13 }}
                placeholder={searchPlaceholder}
                aria-label={searchPlaceholder}
                value={query}
                onChange={e => setQuery(e.target.value)}
                onKeyDown={e => {
                  if (e.key !== "Enter") return;
                  e.preventDefault();
                  const first = shown.find(o => !o.disabled);
                  if (first) choose(first);
                }}
              />
            </div>
          )}
          <div role="listbox" style={{ maxHeight: maxListHeight, overflowY: "auto" }}>
            {loading && options.length === 0 ? (
              <div style={{ padding: "10px 12px", fontSize: 13, color: "var(--on-variant)" }}>Loading…</div>
            ) : options.length === 0 ? (
              <div style={{ padding: "10px 12px", fontSize: 13, color: "var(--on-variant)" }}>{emptyText}</div>
            ) : shown.length === 0 ? (
              <div style={{ padding: "10px 12px", fontSize: 13, color: "var(--on-variant)" }}>
                No matches for &ldquo;{query.trim()}&rdquo;
              </div>
            ) : shown.map((o, i) => {
              const isSelected = o.value === value;
              const heading = o.group && o.group !== shown[i - 1]?.group ? o.group : null;
              return (
                <div key={o.value || `__empty_${i}`}>
                  {heading && (
                    <div style={{ padding: "8px 12px 4px", fontSize: 11, fontWeight: 600, letterSpacing: "0.04em",
                                  textTransform: "uppercase", color: "var(--on-variant)",
                                  borderTop: i > 0 ? "1px solid var(--outline-v)" : undefined }}>
                      {heading}
                    </div>
                  )}
                  <div
                    role="option"
                    aria-selected={isSelected}
                    aria-disabled={o.disabled || undefined}
                    onClick={() => choose(o)}
                    style={{
                      padding: "9px 12px", fontSize: 13, cursor: o.disabled ? "not-allowed" : "pointer",
                      background: isSelected ? "rgba(30,78,140,0.08)" : "transparent",
                      color: o.disabled ? "var(--on-variant)" : "var(--on-bg)", opacity: o.disabled ? 0.75 : 1,
                    }}
                    onMouseEnter={e => { if (!isSelected && !o.disabled) (e.currentTarget as HTMLDivElement).style.background = "var(--bg-low)"; }}
                    onMouseLeave={e => { if (!isSelected && !o.disabled) (e.currentTarget as HTMLDivElement).style.background = "transparent"; }}
                  >
                    {o.label}
                    {o.sublabel && (
                      <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 2 }}>{o.sublabel}</div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
