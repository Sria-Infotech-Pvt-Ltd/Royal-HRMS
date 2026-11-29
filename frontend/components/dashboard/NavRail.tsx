"use client";

// The left navigation rail: one icon-and-label button per section (Home, Me, Inbox, Team, Finance, Org, ...; see
// lib/navRail.ts). A section with one page opens it directly; a section with several opens a fly-out listing them
// (on hover with a mouse, on click from the keyboard or a touch screen), using the same open-menu state as the profile menu.
// Shown from tablet width up; on a phone the top bar's "Menu" button carries the navigation instead.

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
}

const menuKey = (groupId: string) => `rail-${groupId}`;

export default function NavRail({ groups, activeNavId, menu, onNavigate }: Props) {
  const t = useT();
  const activeGroupId = activeRailGroupId(groups, activeNavId);

  function select(item: NavItem) {
    menu.close();
    onNavigate(item.path);
  }

  return (
    <aside className="navrail" aria-label={t("Main")}>
      <button type="button" className="navrail-logo" onClick={() => onNavigate("/dashboard")} aria-label={PRODUCT.name}>
        {/* eslint-disable-next-line @next/next/no-img-element -- a small static mark from /public, no optimisation needed */}
        <img src={PRODUCT.logo} alt="" width={30} height={30} />
      </button>
      <nav className="navrail-list">
        {groups.map(group => {
          const key = menuKey(group.id);
          const isActive = group.id === activeGroupId;
          const label = t(group.label);
          if (group.items.length === 1) {
            const [item] = group.items;
            return (
              <button
                key={group.id} type="button" className={`navrail-item${isActive ? " on" : ""}`}
                aria-current={isActive ? "page" : undefined} title={t(item.label)} onClick={() => select(item)}
              >
                <i className={`ti ${group.icon}`} aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          }
          const isOpen = menu.openKey === key;
          return (
            <div key={group.id} className="navrail-group" {...{ [MENU_ATTRIBUTE]: "" }} onMouseEnter={() => menu.hoverOpen(key)} onMouseLeave={menu.hoverLeave}>
              <button
                type="button" className={`navrail-item${isActive ? " on" : ""}`} aria-haspopup="menu" aria-expanded={isOpen}
                // A keyboard-triggered click has no mouse clicks behind it (detail 0), so Enter/Space still toggles.
                onClick={event => menu.press(key, event.detail === 0)}
              >
                <i className={`ti ${group.icon}`} aria-hidden="true" />
                <span>{label}</span>
              </button>
              {isOpen && (
                <div className="navrail-flyout" role="menu" aria-label={label}>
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
