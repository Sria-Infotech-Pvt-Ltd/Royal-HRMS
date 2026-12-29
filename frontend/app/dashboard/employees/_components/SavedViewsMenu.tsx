"use client";

// The "Views" button above the directory table: apply, save, rename, delete a view, or make it the one the page opens with.

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { DirectoryViewsState } from "@/hooks/useDirectoryViews";
import { useT } from "@/hooks/useI18n";
import type { SavedDirectoryView } from "@/types/employeeDirectory";

const SCREEN_MARGIN = 12;

interface Props { state: DirectoryViewsState }

export default function SavedViewsMenu({ state }: Props) {
  const t = useT();
  const { views, active, isChanged, isSaving } = state;
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  // The panel (.panel) clips what overflows it, so the menu is drawn on the page body at the button's place.
  const [place, setPlace] = useState<{ top: number; right: number } | null>(null);

  useEffect(() => {
    if (!place) return;
    function onPress(event: MouseEvent) {
      const target = event.target as Node;   // a mouse event's target is always a node of the document
      if (!buttonRef.current?.contains(target) && !panelRef.current?.contains(target)) setPlace(null);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      setPlace(null);
      buttonRef.current?.focus();
    }
    const close = () => setPlace(null);
    document.addEventListener("mousedown", onPress);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("mousedown", onPress);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", close);
    };
  }, [place]);

  function toggle() {
    const box = buttonRef.current?.getBoundingClientRect();
    setPlace(place || !box ? null : { top: box.bottom + 6, right: Math.max(SCREEN_MARGIN, window.innerWidth - box.right) });
  }

  /** Every choice closes the menu first, so a dialog it opens is not covered. */
  function choose(action: () => void) {
    setPlace(null);
    action();
  }

  const row = (view: SavedDirectoryView) => (
    <li key={view.id}>
      <button type="button" className="dir-view-name" aria-current={active?.id === view.id} onClick={() => choose(() => state.apply(view))}>
        <i className={`ti ${active?.id === view.id ? "ti-check" : ""}`} aria-hidden="true" /> <span>{view.name}</span>
        {view.is_default && <small className="chip brand">{t("Default")}</small>}
      </button>
      <button type="button" className="xbtn" disabled={isSaving} aria-pressed={view.is_default} title={t("Open the directory with {name}", { name: view.name })} aria-label={t("Open the directory with {name}", { name: view.name })} onClick={() => state.toggleDefault(view)}>
        <i className="ti ti-star" style={view.is_default ? { color: "var(--brand)" } : undefined} />
      </button>
      <button type="button" className="xbtn" disabled={isSaving} title={t("Rename {name}", { name: view.name })} aria-label={t("Rename {name}", { name: view.name })} onClick={() => choose(() => state.rename(view))}><i className="ti ti-pencil" /></button>
      <button type="button" className="xbtn" disabled={isSaving} title={t("Delete {name}", { name: view.name })} aria-label={t("Delete {name}", { name: view.name })} onClick={() => choose(() => state.remove(view))}><i className="ti ti-trash" /></button>
    </li>
  );

  return (
    <>
      <button ref={buttonRef} className="rvbtn" type="button" aria-haspopup="dialog" aria-expanded={place !== null} onClick={toggle} suppressHydrationWarning>
        <i className="ti ti-bookmark" aria-hidden="true" />
        <span className="dir-view-current">{active ? active.name : t("Views")}</span>
        {isChanged && <span className="hint">({t("changed")})</span>}
        <i className="ti ti-chevron-down" aria-hidden="true" />
      </button>
      {place && createPortal(
        <div ref={panelRef} className="dir-views" role="dialog" aria-label={t("Views")} style={{ top: place.top, right: place.right }}>
          <ul>
            <li>
              <button type="button" className="dir-view-name" aria-current={active === null} onClick={() => choose(() => state.apply(null))}>
                <i className={`ti ${active === null ? "ti-check" : ""}`} aria-hidden="true" /> <span>{t("Standard view")}</span>
              </button>
            </li>
            {views.map(row)}
          </ul>
          <div className="dir-views-foot">
            {active && isChanged && (
              <button type="button" className="rvbtn" disabled={isSaving} onClick={() => choose(() => state.saveChanges(active))}>
                <i className="ti ti-device-floppy" aria-hidden="true" /> <span className="dir-view-current">{t("Save changes to {name}", { name: active.name })}</span>
              </button>
            )}
            <button type="button" className="rvbtn pri" disabled={isSaving} onClick={() => choose(state.saveAs)}>
              <i className="ti ti-plus" aria-hidden="true" /> {t("Save as new view")}
            </button>
            <p className="hint">{t("Only you can see your views. A view keeps the columns, filters and sorting, not the search text.")}</p>
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
