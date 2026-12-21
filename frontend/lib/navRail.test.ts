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

  it("shows an ordinary employee only the sections of the pages they may open", () => {
    expect(railGroups(pagesOf([])).map(group => group.id)).toEqual(["home", "me", "org"]);
    expect(railGroups(pagesOf([]), { canDecideExits: false }).find(group => group.id === "me")?.items.map(item => item.id)).toContain("separation");
    expect(railGroups(workspaceRailItems(pagesOf([]))).map(group => group.id)).toEqual(["home", "me"]);
  });

  it("follows the rail order for someone with every module, and keeps each section's pages in navigation order", () => {
    const everything = [...new Set(ALL_NAV.flatMap(entry => (isSection(entry) ? [] : [entry.permission ?? []].flat())))];
    const groups = railGroups(pagesOf(everything));
    expect(groups.map(group => group.id)).toEqual(["home", "me", "inbox", "team", "org", "engage", "hire", "time", "pay", "admin"]);
    expect(groups.find(group => group.id === "time")?.items.map(item => item.id)).toEqual(["attendance", "leave", "work-from-home", "face-id-registrations"]);
    expect(groups.find(group => group.id === "pay")?.items.map(item => item.id)).toEqual(["payroll", "expenses"]);
  });

  it("files an unknown page under Admin, drops 'coming soon' pages and duplicates", () => {
    const groups = railGroups([page("dashboard"), page("brand-new"), page("dashboard"), page("leave", { comingSoon: true })]);
    expect(groups.map(group => [group.id, group.items.map(item => item.id)])).toEqual([["home", ["dashboard"]], ["admin", ["brand-new"]]]);
  });

  it("puts Separation under Me for someone who cannot decide exits, under Org for someone who can", () => {
    const items = [page("ess"), page("separation"), page("employees")];
    const sectionOfSeparation = (canDecideExits: boolean) => railGroups(items, { canDecideExits }).find(group => group.items.some(item => item.id === "separation"))?.id;
    expect([sectionOfSeparation(false), sectionOfSeparation(true)]).toEqual(["me", "org"]);
  });

  it("on the workspace leaves out what the workspace tabs already offer, keeping Home and extra modules", () => {
    const items = ["dashboard", "ess", "my-attendance", "my-payslips", "referrals", "leave", "documents", "employees", "approvals"].map(id => page(id));
    expect(workspaceRailItems(items).map(item => item.id)).toEqual(["dashboard", "ess", "referrals", "employees", "approvals"]);
  });

  it("finds the section of the current page", () => {
    const groups = railGroups([page("dashboard"), page("payroll")]);
    expect(activeRailGroupId(groups, "payroll")).toBe("pay");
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
    expect(groups.map(group => group.id)).toEqual(["home", "me"]);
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
  const HR = { hasHrDashboard: true, isTeamManager: false, isSuperuser: false };
  const MANAGER = { hasHrDashboard: false, isTeamManager: true, isSuperuser: false };
  const homeOf = (items: NavItem[]) => railGroups(items).find(group => group.id === "home")?.items.map(item => item.id);
  const groupIds = (items: NavItem[]) => railGroups(items).map(group => group.id);

  it("gives HR no Home section (the logo opens the HR Dashboard) and keeps My Workspace under Me", () => {
    const items = railItemsWithRoleHomes(pagesOf(["employees.view"]), HR);
    expect(groupIds(items)).not.toContain("home");
    expect(items.map(item => item.id)).not.toContain("hr-dashboard");
    expect(groupIds(railItemsWithRoleHomes(workspaceRailItems(pagesOf(["employees.view"])), HR))).not.toContain("home");
    expect(railGroups(items).find(group => group.id === "me")?.items.map(item => item.id)).toContain("ess");
  });

  it("gives a team manager no Home section and no Manager Dashboard entry: the logo and the profile menu open it", () => {
    const items = railItemsWithRoleHomes(pagesOf(["employees.view"]), MANAGER);
    expect(groupIds(items)).not.toContain("home");
    expect(items.map(item => item.id)).not.toContain("team-dashboard");
    // Team keeps the manager's other pages (Performance opens directly when it is the only one).
    const teamWithReviews = railItemsWithRoleHomes(pagesOf(["employees.view", "performance.review_team"]), MANAGER);
    expect(railGroups(teamWithReviews).find(group => group.id === "team")?.items.map(item => item.id)).toEqual(["performance"]);
  });

  it("keeps a superuser's Dashboard (the Workforce dashboard) and an ordinary employee's rail as they were", () => {
    expect(homeOf(railItemsWithRoleHomes(pagesOf(["employees.view"]), { hasHrDashboard: true, isTeamManager: true, isSuperuser: true })))
      .toEqual(["dashboard"]);
    const employee = { hasHrDashboard: false, isTeamManager: false, isSuperuser: false };
    expect(railItemsWithRoleHomes(pagesOf([]), employee)).toEqual(pagesOf([]));
  });
});

describe("railLogoPath", () => {
  it("opens the HR Dashboard for HR, and /dashboard (each person's own home) for everyone else", () => {
    expect(railLogoPath({ hasHrDashboard: true, isSuperuser: false })).toBe("/dashboard/hr");
    expect(railLogoPath({ hasHrDashboard: true, isSuperuser: true })).toBe("/dashboard");
    expect(railLogoPath({ hasHrDashboard: false, isSuperuser: false })).toBe("/dashboard");
  });
});
