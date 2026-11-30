import { describe, expect, it } from "vitest";
import { ALL_NAV, buildNav, isSection, type NavItem } from "./navConfig";
import { activeRailGroupId, RAIL_SECTIONS, railGroups, workspaceRailItems } from "./navRail";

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

describe("rail labels", () => {
  it("are translated in every language (they are passed to t() as variables, so the source scan cannot see them)", async () => {
    const { MESSAGES } = await import("./i18n/translate");
    for (const [code, messages] of Object.entries(MESSAGES)) {
      expect(RAIL_SECTIONS.map(section => section.label).filter(label => !(label in messages)), code).toEqual([]);
    }
  });
});
