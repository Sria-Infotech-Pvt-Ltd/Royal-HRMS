// The left navigation rail (components/dashboard/NavRail.tsx): the same permission-filtered pages as the top bar
// (lib/navConfig.ts buildNav), regrouped into short icon sections, Home, Me, Inbox, Team, Finance, Org, Engage, Hire,
// Perform, Time, Payroll, Apps. Presentation only: which pages a person sees is still decided by buildNav, and every route
// and API keeps enforcing its own permission.

import type { NavItem } from "@/lib/navConfig";

export interface RailGroup {
  id: string;
  /** English label; translated where it is rendered. */
  label: string;
  /** Tabler icon class. */
  icon: string;
  items: NavItem[];
}

interface RailSection { id: string; label: string; icon: string; pageIds: readonly string[] }

// Order and grouping of the rail. A page not listed here falls into Apps, so a newly added page is never lost.
export const RAIL_SECTIONS: readonly RailSection[] = [
  { id: "home", label: "Home", icon: "ti-home", pageIds: ["dashboard", "hr-dashboard"] },
  { id: "me", label: "Me", icon: "ti-user-circle", pageIds: ["ess", "my-attendance", "my-requests", "my-payslips", "my-assessments", "referrals", "my-interviews"] },
  { id: "inbox", label: "Inbox", icon: "ti-inbox", pageIds: ["approvals"] },
  { id: "team", label: "Team", icon: "ti-users-group", pageIds: ["team-dashboard"] },
  { id: "finance", label: "Finance", icon: "ti-wallet", pageIds: ["expenses"] },
  { id: "org", label: "Org", icon: "ti-building", pageIds: ["employees", "org-chart", "branches", "documents", "separation"] },
  { id: "engage", label: "Engage", icon: "ti-speakerphone", pageIds: ["announcements"] },
  { id: "hire", label: "Hire", icon: "ti-briefcase", pageIds: ["interview-list", "candidate-review", "assessments", "face-id-registrations"] },
  { id: "perform", label: "Perform", icon: "ti-trending-up", pageIds: ["performance"] },
  { id: "time", label: "Time", icon: "ti-clock", pageIds: ["attendance", "leave", "work-from-home"] },
  { id: "payroll", label: "Payroll", icon: "ti-report-money", pageIds: ["payroll"] },
  { id: "apps", label: "Apps", icon: "ti-apps", pageIds: ["reports", "audit", "email-logs", "settings"] },
];

const FALLBACK_SECTION_ID = "apps";

/** Groups the pages a person may open into the rail's sections, in rail order. Sections with no page are left out. */
export function railGroups(items: NavItem[]): RailGroup[] {
  const sectionOf = new Map<string, string>();
  for (const section of RAIL_SECTIONS) for (const pageId of section.pageIds) sectionOf.set(pageId, section.id);

  const bySection = new Map<string, NavItem[]>(RAIL_SECTIONS.map(section => [section.id, []]));
  const seen = new Set<string>();
  for (const item of items) {
    if (item.comingSoon || seen.has(item.id)) continue;
    seen.add(item.id);
    bySection.get(sectionOf.get(item.id) ?? FALLBACK_SECTION_ID)?.push(item);
  }
  return RAIL_SECTIONS
    .map(section => ({ id: section.id, label: section.label, icon: section.icon, items: bySection.get(section.id) ?? [] }))
    .filter(group => group.items.length > 0);
}

/** The rail section holding the current page, so it can be highlighted. */
export function activeRailGroupId(groups: RailGroup[], activeNavId: string | undefined): string | undefined {
  if (!activeNavId) return undefined;
  return groups.find(group => group.items.some(item => item.id === activeNavId))?.id;
}
