import { describe, expect, it } from "vitest";
import { moduleForPath } from "./modules";
import { buildNav, isSection, type NavItem } from "./navConfig";
import { canEditProjectSettings, canEditProjects, codePrefix, fmtMinutes, manualCodeError, pageWindow, parseHours, previewAttendance, type AttendanceCheck } from "./projects";

const ids = (perms: string[], modules?: string[]) =>
  buildNav(perms, modules).filter(e => !isSection(e)).map(e => (e as NavItem).id);

describe("projects module wiring", () => {
  it("maps both areas to the projects module", () => {
    expect(moduleForPath("/dashboard/projects")).toBe("projects");
    expect(moduleForPath("/dashboard/my-timesheet")).toBe("projects");
  });

  it("hides everything when the module is off", () => {
    const nav = ids(["projects.view", "projects.manage"], ["attendance"]);
    expect(nav).not.toContain("projects");
    expect(nav).not.toContain("my-timesheet");
  });

  it("shows the HR area only with a permission; My Timesheet to everyone", () => {
    expect(ids([], ["projects"])).toEqual(expect.arrayContaining(["my-timesheet"]));
    expect(ids([], ["projects"])).not.toContain("projects");
    expect(ids(["timesheets.approve"], ["projects"])).toContain("projects");
  });
});

describe("Project ID prefix (mirrors the backend)", () => {
  it.each([
    ["Career Buddy", "CB"], ["Royal HRMS", "RH"], ["Smart Check", "SC"], ["Project Management System", "PMS"],
    ["  Smart   Check ", "SC"], ["Payroll", "PAY"], ["Bank of India", "BI"], ["The Office", "OFF"],
    ["Smart-Check 2026!", "SC"], ["2026", "PRJ"], ["Of The And", "OTA"],
  ])("%s → %s", (name, prefix) => expect(codePrefix(name)).toBe(prefix));

  it("validates manual IDs", () => {
    expect(manualCodeError("career001")).toBeNull();
    expect(manualCodeError("RH-2026")).toBeNull();
    expect(manualCodeError("")).not.toBeNull();
    expect(manualCodeError("A")).not.toBeNull();
    expect(manualCodeError("RH 2026")).not.toBeNull();
    expect(manualCodeError("-RH")).not.toBeNull();
    expect(manualCodeError("X".repeat(31))).not.toBeNull();
  });
});

describe("hours input (mirrors the backend)", () => {
  it("accepts decimals and H:MM as whole minutes", () => {
    expect(parseHours("3")).toBe(180);
    expect(parseHours("2.5")).toBe(150);
    expect(parseHours("0.25")).toBe(15);
    expect(parseHours("2:30")).toBe(150);
    expect(parseHours(" 8 ")).toBe(480);
  });
  it("rejects zero, negative, invalid, fractional minutes and more than a day", () => {
    for (const v of ["", "0", "-1", "abc", "2:75", "1.333", "0.01", "25", "1e2"]) expect(parseHours(v)).toBeNull();
  });
  it("formats minutes", () => {
    expect(fmtMinutes(480)).toBe("8h");
    expect(fmtMinutes(510)).toBe("8h 30m");
    expect(fmtMinutes(0)).toBe("0h");
  });
});

describe("attendance cross-check preview (mirrors the backend)", () => {
  const att = (over: Partial<AttendanceCheck> = {}): AttendanceCheck => ({
    status: "verified", minutes: 300, minutes_hours: "5.00", work_mode: "office", punch_in: "09:00", punch_out: "14:30",
    corrected: false, discrepancy_minutes: 0, discrepancy_hours: "0.00", tolerance_minutes: 0, flagged: false,
    needs_justification: false, recorded_minutes: 300, source: "punches", ...over,
  });
  it("logged above attendance needs a justification on a working day", () => {
    expect(previewAttendance(att(), "working", 510)).toEqual({ discrepancy: 210, overTolerance: true, needsJustification: true });
    expect(previewAttendance(att(), "working", 300).needsJustification).toBe(false);
  });
  it("the tolerance hides small differences but still reports them", () => {
    expect(previewAttendance(att({ tolerance_minutes: 30 }), "working", 330))
      .toEqual({ discrepancy: 30, overTolerance: false, needsJustification: false });
  });
  it("unreliable attendance needs a justification; unverifiable and holidays do not", () => {
    expect(previewAttendance(att({ status: "missing", minutes: 0 }), "working", 60).needsJustification).toBe(true);
    expect(previewAttendance(att({ status: "pending_correction" }), "half_day_leave", 60).needsJustification).toBe(true);
    expect(previewAttendance(att({ status: "unverifiable" }), "working", 480).needsJustification).toBe(false);
    expect(previewAttendance(att({ status: "not_expected", minutes: null }), "holiday", 120).needsJustification).toBe(false);
    expect(previewAttendance(null, "working", 480).needsJustification).toBe(false);
  });
});

describe("canEditProjects (create / edit / Active switch / delete)", () => {
  const u = (permissions: string[], extra: { is_superuser?: boolean; can_manage_branch?: boolean } = {}) =>
    ({ permissions, is_superuser: false, can_manage_branch: false, ...extra });

  it("allows the System Admin and company-wide project managers", () => {
    expect(canEditProjects(u([], { is_superuser: true }))).toBe(true);
    expect(canEditProjects(u(["settings.edit"]))).toBe(true);
    expect(canEditProjects(u(["projects.manage"]))).toBe(true);
  });

  it("never allows a Branch Admin, whatever the role holds (the server answers 403)", () => {
    const all = ["projects.view", "projects.manage", "projects.assign", "timesheets.approve", "settings.edit"];
    expect(canEditProjects(u(all, { can_manage_branch: true }))).toBe(false);
  });

  it("does not allow view/assign/approve-only roles or a signed-out user", () => {
    expect(canEditProjects(u(["projects.view", "projects.assign", "timesheets.approve"]))).toBe(false);
    expect(canEditProjects(null)).toBe(false);
  });
});

describe("canEditProjectSettings (Projects Settings tab)", () => {
  const u = (permissions: string[], extra: { is_superuser?: boolean; can_manage_branch?: boolean } = {}) =>
    ({ permissions, is_superuser: false, can_manage_branch: false, ...extra });

  it("shows it to the System Admin and company-wide settings roles", () => {
    expect(canEditProjectSettings(u([], { is_superuser: true }))).toBe(true);
    expect(canEditProjectSettings(u(["projects.manage_settings"]))).toBe(true);
    expect(canEditProjectSettings(u(["settings.edit"]))).toBe(true);
  });

  it("hides it from a Branch Admin and from roles without the permission", () => {
    expect(canEditProjectSettings(u(["projects.manage_settings", "settings.edit"], { can_manage_branch: true }))).toBe(false);
    expect(canEditProjectSettings(u(["projects.manage", "projects.assign"]))).toBe(false);
  });
});

describe("pageWindow (project list pager)", () => {
  it("lists every page when there are only a few", () => {
    expect(pageWindow(1, 1)).toEqual([1]);
    expect(pageWindow(2, 4)).toEqual([1, 2, 3, 4]);
  });

  it("keeps first, last and neighbours, with … for longer gaps", () => {
    expect(pageWindow(6, 12)).toEqual([1, "…", 5, 6, 7, "…", 12]);
    expect(pageWindow(1, 12)).toEqual([1, 2, "…", 12]);
    expect(pageWindow(12, 12)).toEqual([1, "…", 11, 12]);
  });

  it("shows a single hidden page instead of …", () => {
    expect(pageWindow(4, 12)).toEqual([1, 2, 3, 4, 5, "…", 12]);
  });
});
