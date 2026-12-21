"use client";

// The left navigation rail: one icon-and-label button per section (Home, Me, Inbox, Team, Org, ...; see lib/navRail.ts).
// A section with one page opens it directly; a section with several opens a fly-out listing them (on hover with a mouse, on
// click from the keyboard or a touch screen), using the same open-menu state as the profile menu. The fly-out is placed next to
// its button and kept inside the window; from the keyboard it takes focus, the arrow keys, Home and End move through it, and
// Escape closes it and returns focus to the button. Shown from tablet width up; on a phone the top bar's "Menu" button is used.

import { useEffect, useLayoutEffect, useRef, type KeyboardEvent } from "react";
import { MENU_ATTRIBUTE, type OpenMenu } from "@/hooks/useOpenMenu";
import { useT } from "@/hooks/useI18n";
import type { NavItem } from "@/lib/navConfig";
import { activeRailGroupId, type RailGroup } from "@/lib/navRail";
import { PRODUCT } from "@/lib/brand";
import NavMenuItems from "@/components/dashboard/NavMenuItems";

interface Props {
  groups: RailGroup[];
  activeNavId: string | undefined;
  menu: OpenMenu;
  onNavigate: (path: string) => void;
  /** Where the logo leads (lib/navRail.railLogoPath): the person's home screen. */
  logoPath: string;
}

const MENU_KEY_PREFIX = "rail-";
const WINDOW_MARGIN_PX = 8;

/** Moves focus through the fly-out's rows with the arrow keys, Home and End. */
function moveFocus(panel: HTMLElement, key: string): boolean {
  const rows = Array.from(panel.querySelectorAll<HTMLElement>('[role="menuitem"]'));
  if (rows.length === 0) return false;
  const current = rows.findIndex(row => row === document.activeElement);
  const next = { ArrowDown: current + 1, ArrowUp: current - 1, Home: 0, End: rows.length - 1 }[key];
  if (next === undefined) return false;
  rows[(next + rows.length) % rows.length].focus();
  return true;
}

export default function NavRail({ groups, activeNavId, menu, onNavigate, logoPath }: Props) {
  const t = useT();
  const activeGroupId = activeRailGroupId(groups, activeNavId);
  const triggers = useRef(new Map<string, HTMLButtonElement>());
  const panelRef = useRef<HTMLDivElement>(null);
  const openedFromKeyboard = useRef(false);
  const openGroupId = menu.openKey?.startsWith(MENU_KEY_PREFIX) ? menu.openKey.slice(MENU_KEY_PREFIX.length) : null;

  // Line the fly-out up with its button, inside the window; from the keyboard, focus its first row.
  useLayoutEffect(() => {
    const panel = panelRef.current;
    const trigger = openGroupId ? triggers.current.get(openGroupId) : undefined;
    if (!panel || !trigger) return;
    const top = trigger.getBoundingClientRect().top;
    const maxTop = window.innerHeight - panel.offsetHeight - WINDOW_MARGIN_PX;
    panel.style.top = `${Math.max(WINDOW_MARGIN_PX, Math.min(top, maxTop))}px`;
    if (openedFromKeyboard.current) panel.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    openedFromKeyboard.current = false;   // used once: a later hover-open must not pull focus
  }, [openGroupId]);

  // The fly-out's position was measured for the window's old size: close it when the window is resized.
  const { close } = menu;
  useEffect(() => {
    if (!openGroupId) return;
    window.addEventListener("resize", close);
    return () => window.removeEventListener("resize", close);
  }, [openGroupId, close]);

  function select(item: NavItem) {
    menu.close();
    onNavigate(item.path);
  }

  function onPanelKeyDown(event: KeyboardEvent<HTMLDivElement>, groupId: string) {
    if (event.key === "Escape") {
      menu.close();
      triggers.current.get(groupId)?.focus();
    } else if (moveFocus(event.currentTarget, event.key)) {
      event.preventDefault();
    }
  }

  return (
    <aside className="navrail" aria-label={t("Main")}>
      <button type="button" className="navrail-logo" onClick={() => onNavigate(logoPath)} aria-label={PRODUCT.name}>
        {/* eslint-disable-next-line @next/next/no-img-element -- a small static mark from /public, no optimisation needed */}
        <img src={PRODUCT.logo} alt="" width={30} height={30} />
      </button>
      <nav className="navrail-list">
        {groups.map(group => {
          const key = `${MENU_KEY_PREFIX}${group.id}`;
          const isActive = group.id === activeGroupId;
          const label = t(group.label);
          if (group.items.length === 1) {
            const [item] = group.items;
            return (
              <button key={group.id} type="button" className={`navrail-item${isActive ? " on" : ""}`} aria-current={isActive ? "page" : undefined} onClick={() => select(item)}>
                <i className={`ti ${group.icon}`} aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          }
          const isOpen = openGroupId === group.id;
          return (
            <div key={group.id} className="navrail-group" {...{ [MENU_ATTRIBUTE]: "" }} onMouseEnter={() => menu.hoverOpen(key)} onMouseLeave={menu.hoverLeave}>
              <button
                type="button" className={`navrail-item${isActive ? " on" : ""}`} aria-haspopup="menu" aria-expanded={isOpen}
                ref={element => { if (element) triggers.current.set(group.id, element); else triggers.current.delete(group.id); }}
                // A keyboard-triggered click has no mouse clicks behind it (detail 0): it toggles and moves focus into the panel.
                onClick={event => { openedFromKeyboard.current = event.detail === 0; menu.press(key, event.detail === 0); }}
              >
                <i className={`ti ${group.icon}`} aria-hidden="true" />
                <span>{label}</span>
              </button>
              {isOpen && (
                <div
                  ref={panelRef} className="navrail-flyout" role="menu" tabIndex={-1} aria-label={label}
                  onKeyDown={event => onPanelKeyDown(event, group.id)}
                  // Tabbing out of the panel closes it, so it never stays open behind the focus. No relatedTarget (Safari and Firefox
                  // on macOS do not focus a clicked button) means a click, which useOpenMenu handles, so the panel is left alone.
                  onBlur={event => {
                    const next = event.relatedTarget;
                    if (next instanceof Node && !event.currentTarget.parentElement?.contains(next)) menu.close();
                  }}
                >
                  <div className="nm-head"><span className="nm-title">{label}</span></div>
                  <NavMenuItems items={group.items} activeNavId={activeNavId} onSelect={select} />
                </div>
              )}
            </div>
          );
        })}
      </nav>
    </aside>
  );
}
