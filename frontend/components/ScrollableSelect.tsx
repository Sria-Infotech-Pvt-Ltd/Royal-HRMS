"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { createPortal } from "react-dom";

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

/** Where the open panel goes, in viewport (position: fixed) coordinates. */
export interface SelectPanelPlacement {
  /** Opens above the field instead of below it. */
  up: boolean;
  left: number;
  width: number;
  /** Set when opening downwards: the panel's top edge. */
  top?: number;
  /** Set when opening upwards: distance from the viewport's bottom edge to the panel's bottom edge. */
  bottom?: number;
  /** Height cap of the scrolling option list, so the whole panel fits on screen. */
  listMaxHeight: number;
}

const GAP = 4;          // between the field and the panel
const EDGE = 8;         // kept free at the viewport's edges
const SEARCH_H = 51;    // search row: 34px input + 2×8px padding + 1px border
const MIN_LIST_H = 96;  // never squeeze the list below ~2 options

/**
 * Collision detection for the panel: opens below the field when the panel fits there, otherwise
 * on whichever side has more room, and caps the list height to that room so the panel stays fully
 * inside the viewport (and never makes the page scroll). Same left edge and width as the field,
 * nudged back inside the viewport horizontally if needed.
 */
export function placeSelectPanel(
  field: { top: number; bottom: number; left: number; width: number },
  viewport: { width: number; height: number },
  maxListHeight: number,
  headerHeight: number,
): SelectPanelPlacement {
  const below = viewport.height - field.bottom - GAP - EDGE;
  const above = field.top - GAP - EDGE;
  const wanted = maxListHeight + headerHeight + 3; // + panel border
  const up = below < wanted && above > below;
  const room = up ? above : below;
  const listMaxHeight = Math.max(Math.min(MIN_LIST_H, maxListHeight), Math.min(maxListHeight, room - headerHeight - 3));
  const width = Math.min(field.width, viewport.width - EDGE * 2);
  const left = Math.max(EDGE, Math.min(field.left, viewport.width - EDGE - width));
  return up
    ? { up, left, width, bottom: viewport.height - field.top + GAP, listMaxHeight }
    : { up, left, width, top: field.bottom + GAP, listMaxHeight };
}

// Presentation-only replacement for a plain <select> wherever its option
// list is long enough to dominate the page. A native <select>'s open popup
// can't be height-capped or made to scroll via CSS in any browser — this
// renders the same value/onChange contract as a styled button + a
// height-capped, scrollable list instead, so callers don't change their
// state model or validation at all, only how the picker opens. The list is
// portalled to <body> with fixed positioning, so it is never clipped by a
// parent's overflow, and opens upwards when there is no room below.
export default function ScrollableSelect({
  value, onChange, options, placeholder, disabled, hasError, maxListHeight = 280,
  searchable, searchPlaceholder = "Search…", loading, emptyText = "No options", ariaLabel,
}: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(-1);
  const [place, setPlace] = useState<SelectPanelPlacement | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const baseId = useId();
  const optionId = (i: number) => `${baseId}-opt-${i}`;

  const selected = options.find(o => o.value === value);
  const shown = searchable ? filterSelectOptions(options, query) : options;
  const isOpen = open && !disabled;

  function measure() {
    const el = triggerRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const next = placeSelectPanel(
      { top: r.top, bottom: r.bottom, left: r.left, width: r.width },
      { width: window.innerWidth, height: window.innerHeight },
      maxListHeight, searchable ? SEARCH_H : 0,
    );
    setPlace(prev => prev && prev.up === next.up && prev.left === next.left && prev.width === next.width
      && prev.top === next.top && prev.bottom === next.bottom && prev.listMaxHeight === next.listMaxHeight ? prev : next);
  }

  function firstEnabled(list: ScrollableSelectOption[], from = 0, step = 1): number {
    for (let i = from; i >= 0 && i < list.length; i += step) if (!list[i].disabled) return i;
    return -1;
  }

  function openMenu() {
    measure();
    setQuery("");
    const sel = options.findIndex(o => o.value === value && !o.disabled);
    setActive(sel >= 0 ? sel : firstEnabled(options));
    setOpen(true);
  }

  function close(refocus = false) {
    setOpen(false);
    setQuery("");
    if (refocus) triggerRef.current?.focus();
  }

  function choose(o: ScrollableSelectOption) {
    if (o.disabled) return;
    onChange(o.value);
    close(true);
  }

  // While open: close on a click outside both the field and the (portalled) panel; keep the panel
  // attached to the field when anything scrolls or the window resizes.
  useEffect(() => {
    if (!isOpen) return;
    function onClickOutside(e: MouseEvent) {
      const t = e.target as Node;
      if (rootRef.current?.contains(t) || panelRef.current?.contains(t)) return;
      setOpen(false);
      setQuery("");
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") { setOpen(false); setQuery(""); }
    }
    function onMove(e: Event) {
      if (panelRef.current && e.target instanceof Node && panelRef.current.contains(e.target)) return; // the list's own scroll
      measure();
    }
    document.addEventListener("mousedown", onClickOutside);
    document.addEventListener("keydown", onKeyDown);
    window.addEventListener("scroll", onMove, true);
    window.addEventListener("resize", onMove);
    return () => {
      document.removeEventListener("mousedown", onClickOutside);
      document.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("scroll", onMove, true);
      window.removeEventListener("resize", onMove);
    };
    // measure reads only refs and props that re-run this effect via a re-render anyway
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  // Focus the search box (or the list) on open.
  useEffect(() => {
    if (!isOpen) return;
    (searchRef.current ?? listRef.current)?.focus({ preventScroll: true });
  }, [isOpen]);

  // Keep the keyboard-highlighted option in view.
  useEffect(() => {
    if (!isOpen || active < 0) return;
    const el = document.getElementById(optionId(active));
    if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "nearest" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, active]);

  function onPanelKeyDown(e: ReactKeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      const start = active < 0 ? (step === 1 ? 0 : shown.length - 1) : active + step;
      const next = firstEnabled(shown, start, step);
      if (next >= 0) setActive(next);
    } else if (e.key === "Home" || e.key === "End") {
      if (e.target === searchRef.current) return; // keep caret movement in the search box
      e.preventDefault();
      const next = e.key === "Home" ? firstEnabled(shown) : firstEnabled(shown, shown.length - 1, -1);
      if (next >= 0) setActive(next);
    } else if (e.key === "Enter") {
      e.preventDefault();
      const pick = shown[active] && !shown[active].disabled ? shown[active] : shown[firstEnabled(shown)];
      if (pick) choose(pick);
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close(true);
    } else if (e.key === "Tab") {
      close(false);
    }
  }

  const listMaxHeight = place?.listMaxHeight ?? maxListHeight;
  const emptyStyle = { padding: "10px 12px", fontSize: 13, color: "var(--on-variant)" } as const;

  const panel = isOpen && place ? (
    <div
      ref={panelRef}
      onKeyDown={onPanelKeyDown}
      style={{
        position: "fixed", zIndex: 1500,
        left: place.left, width: place.width, top: place.top, bottom: place.bottom,
        display: "flex", flexDirection: "column",
        background: "var(--surface, #fff)", border: "1.5px solid var(--outline-v)", borderRadius: "var(--radius)",
        boxShadow: place.up ? "0 -4px 16px rgba(0,0,0,0.12)" : "0 4px 16px rgba(0,0,0,0.12)",
        overflow: "hidden", boxSizing: "border-box",
      }}
    >
      {searchable && (
        <div style={{ padding: 8, borderBottom: "1px solid var(--outline-v)", flexShrink: 0 }}>
          <input
            ref={searchRef}
            className="field-input"
            style={{ height: 34, fontSize: 13 }}
            placeholder={searchPlaceholder}
            aria-label={searchPlaceholder}
            role="combobox"
            aria-expanded
            aria-controls={`${baseId}-list`}
            aria-autocomplete="list"
            aria-activedescendant={active >= 0 && shown[active] ? optionId(active) : undefined}
            value={query}
            onChange={e => {
              const q = e.target.value;
              setQuery(q);
              setActive(firstEnabled(filterSelectOptions(options, q)));
            }}
          />
        </div>
      )}
      <div
        ref={listRef}
        id={`${baseId}-list`}
        role="listbox"
        aria-label={ariaLabel}
        tabIndex={searchable ? undefined : -1}
        aria-activedescendant={!searchable && active >= 0 && shown[active] ? optionId(active) : undefined}
        style={{ maxHeight: listMaxHeight, overflowY: "auto", overscrollBehavior: "contain", outline: "none" }}
      >
        {loading && options.length === 0 ? (
          <div style={emptyStyle}>Loading…</div>
        ) : options.length === 0 ? (
          <div style={emptyStyle}>{emptyText}</div>
        ) : shown.length === 0 ? (
          <div style={emptyStyle}>No matches for &ldquo;{query.trim()}&rdquo;</div>
        ) : shown.map((o, i) => {
          const isSelected = o.value === value;
          const isActive = i === active;
          const heading = o.group && o.group !== shown[i - 1]?.group ? o.group : null;
          return (
            <div key={o.value || `__empty_${i}`} role="presentation">
              {heading && (
                <div role="presentation"
                     style={{ padding: "8px 12px 4px", fontSize: 11, fontWeight: 600, letterSpacing: "0.04em",
                              textTransform: "uppercase", color: "var(--on-variant)",
                              borderTop: i > 0 ? "1px solid var(--outline-v)" : undefined }}>
                  {heading}
                </div>
              )}
              <div
                id={optionId(i)}
                role="option"
                aria-selected={isSelected}
                aria-disabled={o.disabled || undefined}
                onClick={() => choose(o)}
                onMouseEnter={() => { if (!o.disabled) setActive(i); }}
                // Keep focus in the search box / list while clicking an option.
                onMouseDown={e => e.preventDefault()}
                style={{
                  display: "flex", alignItems: "flex-start", gap: 8,
                  padding: "9px 12px", fontSize: 13, cursor: o.disabled ? "not-allowed" : "pointer",
                  background: isSelected
                    ? (isActive ? "rgba(30,78,140,0.14)" : "rgba(30,78,140,0.08)")
                    : isActive ? "var(--bg-low)" : "transparent",
                  color: o.disabled ? "var(--on-variant)" : "var(--on-bg)", opacity: o.disabled ? 0.75 : 1,
                }}
              >
                <div style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>
                  <span style={{ fontWeight: isSelected ? 600 : undefined }}>{o.label}</span>
                  {o.sublabel && (
                    <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 2, fontWeight: 400 }}>{o.sublabel}</div>
                  )}
                </div>
                <i className="ti ti-check" aria-hidden="true"
                   style={{ fontSize: 15, flexShrink: 0, marginTop: 1, color: "var(--primary)",
                            visibility: isSelected ? "visible" : "hidden" }} />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  ) : null;

  return (
    <div ref={rootRef} style={{ position: "relative" }}>
      <button
        ref={triggerRef}
        type="button"
        className={`field-input${hasError ? " field-error" : ""}`}
        disabled={disabled}
        onClick={() => { if (isOpen) close(); else openMenu(); }}
        onKeyDown={e => {
          if (!isOpen && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); openMenu(); }
        }}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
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
        <i className={`ti ti-chevron-${isOpen ? "up" : "down"}`} style={{ fontSize: 14, flexShrink: 0, marginLeft: 8, color: "var(--on-variant)" }} />
      </button>

      {panel && typeof document !== "undefined" ? createPortal(panel, document.body) : null}
    </div>
  );
}
