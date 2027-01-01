import { describe, expect, it } from "vitest";
import { MESSAGES } from "./i18n/allMessages";
import { ALL_NAV, buildNav, isSection, type NavItem } from "./navConfig";
import { activeRailGroupId, isOrdinaryEmployee, RAIL_SECTIONS, railGroups, railItemsWithRoleHomes, railLogoPath, workspaceRailItems } from "./navRail";

const page = (id: string, extra: Partial<NavItem> = {}): NavItem => ({ id, icon: "ti-x", label: id, path: `/dashboard/${id}`, permission: null, ...extra });
const pagesOf = (permissions: string[]) => buildNav(permissions).filter((entry): entry is NavItem => !isSection(entry));

describe("railGroups", () => {
  it("puts every page of the navigation in a rail section other than the fallback, so none is misplaced", () => {
    const listed = new Set(RAIL_SECTIONS.flatMap(section => section.pageIds));
    const pages = ALL_NAV.filter((entry): entry is NavItem => !isSection(entry));
    expect(pages.filter(item => !listed.has(item.id)).map(item => item.id)).toEqual([]);
  });

  it("has the sections and pages of the menu itself, in the same order", () => {
    const menu = new Map<string, string[]>();
    let section = "";
    for (const entry of ALL_NAV) {
      if (isSection(entry)) { section = entry.placement === "profile" ? "Home" : entry.section; if (!menu.has(section)) menu.set(section, []); }
      else menu.get(section)?.push(entry.id);
    }
    expect(RAIL_SECTIONS.map(entry => entry.label)).toEqual([...menu.keys()]);
    const roleHomes = new Set(["hr-dashboard", "team-dashboard"]);   // added by role, not by permission
    for (const entry of RAIL_SECTIONS) {
      expect(entry.pageIds.filter(id => !roleHomes.has(id)).sort(), entry.label).toEqual([...menu.get(entry.label) ?? []].sort());
    }
  });

  it("shows an ordinary employee only the sections of the pages they may open", () => {
    expect(railGroups(pagesOf([])).map(group => group.id)).toEqual(["home", "assignment"]);
    expect(railGroups(pagesOf([]), { canDecideExits: false }).find(group => group.id === "home")?.items.map(item => item.id)).toContain("separation");
    expect(railGroups(workspaceRailItems(pagesOf([]))).map(group => group.id)).toEqual(["home"]);
  });

  it("follows the rail order for someone with every module, and keeps each section's pages in navigation order", () => {
    const everything = [...new Set(ALL_NAV.flatMap(entry => (isSection(entry) ? [] : [entry.permission ?? []].flat())))];
    const groups = railGroups(pagesOf(everything));
    expect(groups.map(group => group.id)).toEqual(["home", "inbox", "assignment", "hiring", "org", "time", "engage", "payroll", "teams", "admin"]);
    expect(groups.map(group => group.label)).toEqual([
      "Home", "Inbox", "Organization Assignment", "Hiring", "Organization Management", "Time Management", "Engage", "Payroll", "Teams", "Admin",
    ]);
    expect(groups.find(group => group.id === "time")?.items.map(item => item.id)).toEqual(["attendance", "leave", "work-from-home", "face-id-registrations"]);
    expect(groups.find(group => group.id === "engage")?.items.map(item => item.id)).toEqual(["announcements"]);
    expect(groups.find(group => group.id === "payroll")?.items.map(item => item.id)).toEqual(["payroll", "expenses"]);
  });

  it("files an unknown page under Admin, drops 'coming soon' pages and duplicates", () => {
    const groups = railGroups([page("dashboard"), page("brand-new"), page("dashboard"), page("leave", { comingSoon: true })]);
    expect(groups.map(group => [group.id, group.items.map(item => item.id)])).toEqual([["home", ["dashboard"]], ["admin", ["brand-new"]]]);
  });

  it("puts Separation under Home for someone who cannot decide exits, under Organization Assignment for someone who can", () => {
    const items = [page("ess"), page("separation"), page("employees")];
    const sectionOfSeparation = (canDecideExits: boolean) => railGroups(items, { canDecideExits }).find(group => group.items.some(item => item.id === "separation"))?.id;
    expect([sectionOfSeparation(false), sectionOfSeparation(true)]).toEqual(["home", "assignment"]);
  });

  it("on the workspace leaves out what the workspace tabs already offer, keeping Home and extra modules", () => {
    const items = ["dashboard", "ess", "my-attendance", "my-payslips", "referrals", "leave", "expenses", "employees", "approvals"].map(id => page(id));
    expect(workspaceRailItems(items).map(item => item.id)).toEqual(["dashboard", "ess", "referrals", "employees", "approvals"]);
  });

  it("finds the section of the current page", () => {
    const groups = railGroups([page("dashboard"), page("payroll")]);
    expect(activeRailGroupId(groups, "payroll")).toBe("payroll");
    expect(activeRailGroupId(groups, "my-payslips")).toBe("home");        // a tab of My Workspace, not an entry of its own
    expect(activeRailGroupId(groups, "position-changes")).toBeUndefined();   // no Inbox in this rail
    expect(activeRailGroupId(groups, undefined)).toBeUndefined();
    expect(activeRailGroupId(groups, "unknown")).toBeUndefined();
  });
});

describe("isOrdinaryEmployee", () => {
  // What a trainee seat really carries (read from a real sign-in token).
  const EMPLOYEE = ["documents.edit", "documents.view", "expenses.create", "expenses.view", "leave.create", "leave.view", "org_chart.view", "payroll.view_own", "referrals.create", "referrals.view", "wfh.create", "wfh.view"];
  const none = { isSuperuser: false, isTeamManager: false, hasHrDashboard: false };

  it("is true for a plain employee: the rail is the short workspace rail on every page", () => {
    expect(isOrdinaryEmployee(EMPLOYEE, none)).toBe(true);
    const groups = railGroups(workspaceRailItems(buildNav(EMPLOYEE).filter((entry): entry is NavItem => !isSection(entry))), { canDecideExits: false });
    expect(groups.map(group => group.id)).toEqual(["home"]);
  });

  it("is false for anyone with a role beyond self-service: team manager, HR dashboard, superuser, or approval and management permissions", () => {
    expect(isOrdinaryEmployee(EMPLOYEE, { ...none, isTeamManager: true })).toBe(false);
    expect(isOrdinaryEmployee(EMPLOYEE, { ...none, hasHrDashboard: true })).toBe(false);
    expect(isOrdinaryEmployee(EMPLOYEE, { ...none, isSuperuser: true })).toBe(false);
    expect(isOrdinaryEmployee([...EMPLOYEE, "leave.approve"], none)).toBe(false);
    expect(isOrdinaryEmployee([...EMPLOYEE, "employees.view"], none)).toBe(false);
  });
});

describe("rail labels", () => {
  it("are translated in every language (they are passed to t() as variables, so the source scan cannot see them)", () => {
    for (const [code, messages] of Object.entries(MESSAGES)) {
      expect(RAIL_SECTIONS.map(section => section.label).filter(label => !(label in messages)), code).toEqual([]);
    }
  });
});

describe("railItemsWithRoleHomes", () => {
  const EMPLOYEE = { isSuperuser: false, hasHrDashboard: false, isTeamManager: false };
  const HR = { ...EMPLOYEE, hasHrDashboard: true };
  const MANAGER = { ...EMPLOYEE, isTeamManager: true };
  const pagesIn = (items: NavItem[], groupId: string) => railGroups(items).find(group => group.id === groupId)?.items.map(item => item.id);

  it("starts HR's Home with the HR Dashboard and leaves out the generic Dashboard, which only leads to My Workspace", () => {
    const home = pagesIn(railItemsWithRoleHomes(pagesOf(["employees.view"]), HR), "home");
    expect(home?.slice(0, 2)).toEqual(["hr-dashboard", "ess"]);
    expect(home).not.toContain("dashboard");
  });

  it("gives a team manager Teams, with their own dashboard first and Performance after it", () => {
    expect(pagesIn(railItemsWithRoleHomes(pagesOf(["employees.view"]), MANAGER), "teams")).toEqual(["team-dashboard"]);
    expect(pagesIn(railItemsWithRoleHomes(pagesOf(["employees.view", "performance.review_team"]), MANAGER), "teams")).toEqual(["team-dashboard", "performance"]);
  });

  it("gives an ordinary employee only Home, and does not repeat the tabs of My Workspace in it", () => {
    const items = railItemsWithRoleHomes(workspaceRailItems(pagesOf([])), EMPLOYEE);
    expect(railGroups(items).map(group => group.id)).toEqual(["home"]);
    expect(pagesIn(items, "home")).toEqual(["ess", "my-assessments", "referrals", "my-interviews"]);
  });

  it("keeps a superuser's Dashboard (the Workforce dashboard) and does not add the HR one next to it", () => {
    expect(pagesIn(railItemsWithRoleHomes(pagesOf(["employees.view"]), { ...HR, isSuperuser: true }), "home")?.slice(0, 2)).toEqual(["dashboard", "ess"]);
  });
});

describe("railLogoPath", () => {
  it("opens the HR Dashboard for HR, and /dashboard (each person's own home) for everyone else", () => {
    expect(railLogoPath({ hasHrDashboard: true, isSuperuser: false })).toBe("/dashboard/hr");
    expect(railLogoPath({ hasHrDashboard: true, isSuperuser: true })).toBe("/dashboard");
    expect(railLogoPath({ hasHrDashboard: false, isSuperuser: false })).toBe("/dashboard");
  });
});
