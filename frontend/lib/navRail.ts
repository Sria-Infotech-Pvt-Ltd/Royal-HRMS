// The left navigation rail (components/dashboard/NavRail.tsx): the same permission-filtered pages as the top bar
// (lib/navConfig.ts buildNav), in icon sections: Home, Inbox, Organization Assignment, Hiring, Organization Management, Time
// Management, Engage, Payroll, Teams, Admin (user decision, 31 Dec 2026). Presentation only: which pages a person sees is still decided by
// buildNav, and every route and API keeps enforcing its own permission.

import {
  HR_DASHBOARD_NAV_ITEM, SELF_SERVICE_NAV_IDS, TEAM_DASHBOARD_NAV_ITEM, WORKSPACE_DUPLICATE_NAV_IDS, workspaceNav, type NavItem,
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
// The sections and their pages are those of ALL_NAV (navRail.test.ts keeps them equal); a person's own pages are under Home.
export const RAIL_SECTIONS: readonly RailSection[] = [
  { id: "home", label: "Home", icon: "ti-home", pageIds: ["dashboard", "hr-dashboard", "ess", "my-attendance", "my-requests", "my-payslips", "my-assessments", "referrals", "my-interviews"] },
  { id: "inbox", label: "Inbox", icon: "ti-inbox", pageIds: ["approvals", "position-changes"] },
  { id: "assignment", label: "Organization Assignment", icon: "ti-id-badge", pageIds: ["employees", "separation"] },
  { id: "hiring", label: "Hiring", icon: "ti-briefcase", pageIds: ["interview-list", "candidate-review", "assessments"] },
  { id: "org", label: "Organization Management", icon: "ti-sitemap", pageIds: ["org-chart"] },
  { id: "time", label: "Time Management", icon: "ti-clock", pageIds: ["attendance", "leave", "work-from-home", "face-id-registrations"] },
  { id: "engage", label: "Engage", icon: "ti-speakerphone", pageIds: ["announcements"] },
  { id: "payroll", label: "Payroll", icon: "ti-report-money", pageIds: ["payroll", "expenses"] },
  { id: "teams", label: "Teams", icon: "ti-users-group", pageIds: ["team-dashboard", "performance"] },
  { id: "admin", label: "Admin", icon: "ti-settings", pageIds: ["branches", "documents", "reports", "audit", "email-logs", "password-management", "settings"] },
];

const FALLBACK_SECTION_ID = "admin";

interface RoleHomeOptions {
  hasHrDashboard: boolean;
  isSuperuser: boolean;
  isTeamManager: boolean;
}

/**
 * The rail's pages for a person's role. Home starts with the person's own dashboard: the Workforce dashboard for a superuser, the HR
 * Dashboard for HR; everybody else starts at My Workspace, so the generic "Dashboard" link, which only leads there, is left out. A
 * manager's own dashboard is the first page of Teams. My Attendance, My Requests and My Payslips are tabs of My Workspace, so they
 * are not repeated. Presentation only: /dashboard and every other route keep their own guards.
 */
export function railItemsWithRoleHomes(navItems: NavItem[], { isSuperuser, hasHrDashboard, isTeamManager }: RoleHomeOptions): NavItem[] {
  return [
    ...navItems.filter(item => !WORKSPACE_DUPLICATE_NAV_IDS.has(item.id) && (isSuperuser || item.id !== "dashboard")),
    ...(hasHrDashboard && !isSuperuser ? [HR_DASHBOARD_NAV_ITEM] : []),
    ...(isTeamManager ? [{ ...TEAM_DASHBOARD_NAV_ITEM, label: "Manager Dashboard" }] : []),
  ];
}

/**
 * Where the rail logo leads: HR (not a superuser) to the HR Dashboard; everyone else to
 * /dashboard, which opens their home (the superuser's Workforce dashboard, a manager's Manager Dashboard, otherwise My Workspace).
 */
export function railLogoPath({ hasHrDashboard, isSuperuser }: Pick<RoleHomeOptions, "hasHrDashboard" | "isSuperuser">): string {
  return hasHrDashboard && !isSuperuser ? HR_DASHBOARD_NAV_ITEM.path : "/dashboard";
}

/**
 * The pages for the rail on the employee workspace (/dashboard/ess): the workspace already has tabs for the self-service
 * modules (Leave, Expenses, Work From Home ...) and for My Attendance / Requests / Payslips, so those are left out there. Home and
 * every module a person's extra permissions add stay.
 */
export function workspaceRailItems(items: NavItem[]): NavItem[] {
  return items.filter(item => item.id === "dashboard" || (!SELF_SERVICE_NAV_IDS.has(item.id) && !WORKSPACE_DUPLICATE_NAV_IDS.has(item.id)));
}

/**
 * An ordinary employee: nothing beyond self-service (the same test the workspace's top bar uses to come out empty), and not a team
 * manager, an HR dashboard holder or a superuser. Their Leave, Expenses, Documents and Work From Home are tabs on the workspace, so
 * the rail shows them the same short rail (Home) on every page, not the module sections. Presentation only: what a person may
 * open is still decided by their permissions, on every route and API.
 */
export function isOrdinaryEmployee(permissions: string[], roles: { isSuperuser: boolean; isTeamManager: boolean; hasHrDashboard: boolean }): boolean {
  return !roles.isSuperuser && !roles.isTeamManager && !roles.hasHrDashboard && workspaceNav(permissions).bar.length === 0;
}

interface RailOptions {
  /** Someone who decides exits (separation.approve) finds Separation under Organization Assignment; for everyone else it is their own
   *  resignation, so it sits under Home. */
  canDecideExits?: boolean;
}

/** Groups the pages a person may open into the rail's sections, in rail order. Sections with no page are left out. */
export function railGroups(items: NavItem[], { canDecideExits = true }: RailOptions = {}): RailGroup[] {
  const sectionOf = new Map<string, string>();
  for (const section of RAIL_SECTIONS) for (const pageId of section.pageIds) sectionOf.set(pageId, section.id);
  if (!canDecideExits) sectionOf.set("separation", "home");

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

/** The rail section holding the current page, so it can be highlighted. A page that has no entry because another one covers it (My
 *  Payslips, a position change opened from a notice) highlights the section it belongs to. */
export function activeRailGroupId(groups: RailGroup[], activeNavId: string | undefined): string | undefined {
  if (!activeNavId) return undefined;
  const holding = groups.find(group => group.items.some(item => item.id === activeNavId));
  const sectionId = holding?.id ?? RAIL_SECTIONS.find(section => section.pageIds.includes(activeNavId))?.id;
  return groups.find(group => group.id === sectionId)?.id;
}
