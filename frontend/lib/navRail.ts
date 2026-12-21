// The left navigation rail (components/dashboard/NavRail.tsx): the same permission-filtered pages as the top bar
// (lib/navConfig.ts buildNav), regrouped into short icon sections: Home, Me, Inbox, Team, Org, Engage, Hire, Time, Pay,
// Admin. Presentation only: which pages a person sees is still decided by buildNav, and every route and API keeps enforcing
// its own permission.

import {
  HR_DASHBOARD_NAV_ITEM, SELF_SERVICE_NAV_IDS, WORKSPACE_DUPLICATE_NAV_IDS, workspaceNav, type NavItem,
} from "@/lib/navConfig";

export interface RailGroup {
  id: string;
  /** English label; translated where it is rendered. */
  label: string;
  /** Tabler icon class. */
  icon: string;
  items: NavItem[];
}

interface RailSection { id: string; label: string; icon: string; pageIds: readonly string[] }

// Order and grouping of the rail. A page not listed here falls into Admin, so a newly added page is never lost.
// Face ID approval is an attendance control (Time); Performance is a manager's page (Team); Payroll and Expenses are Pay.
export const RAIL_SECTIONS: readonly RailSection[] = [
  { id: "home", label: "Home", icon: "ti-home", pageIds: ["dashboard", "hr-dashboard"] },
  { id: "me", label: "Me", icon: "ti-user-circle", pageIds: ["ess", "my-attendance", "my-requests", "my-payslips", "my-assessments", "referrals", "my-interviews"] },
  { id: "inbox", label: "Inbox", icon: "ti-inbox", pageIds: ["approvals"] },
  { id: "team", label: "Team", icon: "ti-users-group", pageIds: ["team-dashboard", "performance"] },
  { id: "org", label: "Org", icon: "ti-building", pageIds: ["employees", "org-chart", "password-management", "branches", "documents", "separation"] },
  { id: "engage", label: "Engage", icon: "ti-speakerphone", pageIds: ["announcements"] },
  { id: "hire", label: "Hire", icon: "ti-briefcase", pageIds: ["interview-list", "candidate-review", "assessments"] },
  { id: "time", label: "Time", icon: "ti-clock", pageIds: ["attendance", "leave", "work-from-home", "face-id-registrations"] },
  { id: "pay", label: "Pay", icon: "ti-report-money", pageIds: ["payroll", "expenses"] },
  { id: "admin", label: "Admin", icon: "ti-settings", pageIds: ["reports", "audit", "email-logs", "settings"] },
];

const FALLBACK_SECTION_ID = "admin";

interface RoleHomeOptions {
  hasHrDashboard: boolean;
  isTeamManager: boolean;
  isSuperuser: boolean;
}

/**
 * The rail's pages for a person's role. For HR and team managers the generic "Dashboard" link is left out: /dashboard only
 * sends them on to My Workspace (already under Me) or to the Manager Dashboard, so Home would repeat another entry. Their own
 * dashboard is not a rail entry either: the rail logo opens it (railLogoPath), and for a manager it is also the landing page
 * and in the profile menu. So HR and managers have no Home section (both removed at the user's request, 18 Dec 2026). A
 * superuser's Dashboard is the Workforce dashboard, so it stays. Presentation only: /dashboard and every other route keep
 * their own guards.
 */
export function railItemsWithRoleHomes(navItems: NavItem[], { hasHrDashboard, isTeamManager, isSuperuser }: RoleHomeOptions): NavItem[] {
  const dropsDashboard = !isSuperuser && (hasHrDashboard || isTeamManager);
  return dropsDashboard ? navItems.filter(item => item.id !== "dashboard") : navItems;
}

/**
 * Where the rail logo leads: HR (not a superuser) to the HR Dashboard, which has no rail entry of its own; everyone else to
 * /dashboard, which opens their home (the superuser's Workforce dashboard, a manager's Manager Dashboard, otherwise My Workspace).
 */
export function railLogoPath({ hasHrDashboard, isSuperuser }: Pick<RoleHomeOptions, "hasHrDashboard" | "isSuperuser">): string {
  return hasHrDashboard && !isSuperuser ? HR_DASHBOARD_NAV_ITEM.path : "/dashboard";
}

/**
 * The pages for the rail on the employee workspace (/dashboard/ess): the workspace already has tabs for the self-service
 * modules (Leave, Expenses, Documents ...) and for My Attendance / Requests / Payslips, so those are left out there, as the old
 * top bar did. Home and every module a person's extra permissions add stay.
 */
export function workspaceRailItems(items: NavItem[]): NavItem[] {
  return items.filter(item => item.id === "dashboard" || (!SELF_SERVICE_NAV_IDS.has(item.id) && !WORKSPACE_DUPLICATE_NAV_IDS.has(item.id)));
}

/**
 * An ordinary employee: nothing beyond self-service (the same test the workspace's top bar uses to come out empty), and not a team
 * manager, an HR dashboard holder or a superuser. Their Leave, Expenses, Documents and Work From Home are tabs on the workspace, so
 * the rail shows them the same short rail (Home and Me) on every page, not Org, Time and Pay. Presentation only: what a person may
 * open is still decided by their permissions, on every route and API.
 */
export function isOrdinaryEmployee(permissions: string[], roles: { isSuperuser: boolean; isTeamManager: boolean; hasHrDashboard: boolean }): boolean {
  return !roles.isSuperuser && !roles.isTeamManager && !roles.hasHrDashboard && workspaceNav(permissions).bar.length === 0;
}

interface RailOptions {
  /** Someone who decides exits (separation.approve) finds Separation under Org; for everyone else it is their own resignation,
   *  so it sits under Me. */
  canDecideExits?: boolean;
}

/** Groups the pages a person may open into the rail's sections, in rail order. Sections with no page are left out. */
export function railGroups(items: NavItem[], { canDecideExits = true }: RailOptions = {}): RailGroup[] {
  const sectionOf = new Map<string, string>();
  for (const section of RAIL_SECTIONS) for (const pageId of section.pageIds) sectionOf.set(pageId, section.id);
  if (!canDecideExits) sectionOf.set("separation", "me");

  const bySection = new Map<string, NavItem[]>(RAIL_SECTIONS.map(section => [section.id, []]));
  const seen = new Set<string>();
  for (const item of items) {
    if (item.comingSoon || seen.has(item.id)) continue;
    seen.add(item.id);
    bySection.get(sectionOf.get(item.id) ?? FALLBACK_SECTION_ID)?.push(item);
  }
  // Within a section, pages follow the section's own order; a page filed there by the fallback goes last.
  const rank = (section: RailSection, item: NavItem) => {
    const index = section.pageIds.indexOf(item.id);
    return index === -1 ? section.pageIds.length : index;
  };
  return RAIL_SECTIONS
    .map(section => ({
      id: section.id, label: section.label, icon: section.icon,
      items: [...(bySection.get(section.id) ?? [])].sort((a, b) => rank(section, a) - rank(section, b)),
    }))
    .filter(group => group.items.length > 0);
}

/** The rail section holding the current page, so it can be highlighted. */
export function activeRailGroupId(groups: RailGroup[], activeNavId: string | undefined): string | undefined {
  if (!activeNavId) return undefined;
  return groups.find(group => group.items.some(item => item.id === activeNavId))?.id;
}
