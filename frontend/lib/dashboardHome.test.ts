import { describe, expect, it } from "vitest";
import { canOpenTeamDashboard, hasHrDashboardAccess, resolveDashboard } from "./dashboardHome";

const HR_PERMISSIONS = ["employees.view", "employees.edit", "recruitment.view", "leave.approve", "facial_recognition.approve"];
// The "L1 Approver" permission template a team manager's seat usually carries.
const MANAGER_BUNDLE = ["attendance.create", "attendance.view", "employees.view", "expenses.approve", "leave.approve", "wfh.approve"];

describe("resolveDashboard", () => {
  it("sends an ordinary employee to the workspace", () => {
    expect(resolveDashboard({ permissions: ["leave.view"] })).toBe("employee");
    expect(resolveDashboard({})).toBe("employee");
  });

  it("sends a team manager to the Manager dashboard", () => {
    expect(resolveDashboard({ can_manage_team: true, permissions: ["leave.view", "leave.approve"] })).toBe("manager");
    // The app's own manager bundle (L1 Approver) includes employees.view: still the Manager dashboard, never HR's.
    expect(resolveDashboard({ can_manage_team: true, permissions: MANAGER_BUNDLE })).toBe("manager");
    expect(resolveDashboard({ can_manage_team: true, permissions: HR_PERMISSIONS })).toBe("manager");
  });

  it("sends HR to the workspace: employees.view alone no longer picks the Workforce dashboard", () => {
    expect(resolveDashboard({ permissions: ["employees.view"] })).toBe("employee");
    expect(resolveDashboard({ permissions: HR_PERMISSIONS })).toBe("employee");
  });

  it("keeps the Workforce dashboard for a superuser, even one who manages a team", () => {
    expect(resolveDashboard({ is_superuser: true })).toBe("hr");
    expect(resolveDashboard({ is_superuser: true, permissions: HR_PERMISSIONS })).toBe("hr");
    expect(resolveDashboard({ is_superuser: true, can_manage_team: true })).toBe("hr");
  });
});

describe("canOpenTeamDashboard", () => {
  it("is only for team managers, whatever else they can do", () => {
    expect(canOpenTeamDashboard({ can_manage_team: true })).toBe(true);
    expect(canOpenTeamDashboard({ permissions: HR_PERMISSIONS })).toBe(false);
  });
});

describe("hasHrDashboardAccess", () => {
  it("is open to HR (employees.view) and to a superuser", () => {
    expect(hasHrDashboardAccess({ permissions: HR_PERMISSIONS })).toBe(true);
    expect(hasHrDashboardAccess({ is_superuser: true })).toBe(true);
  });

  it("is not open to a team manager, even one holding employees.view (the default manager bundle has it)", () => {
    expect(hasHrDashboardAccess({ can_manage_team: true, permissions: MANAGER_BUNDLE })).toBe(false);
    expect(hasHrDashboardAccess({ can_manage_team: true, permissions: HR_PERMISSIONS })).toBe(false);
    expect(hasHrDashboardAccess({ is_superuser: true, can_manage_team: true })).toBe(true);
  });

  it("is not open to a manager or an employee without employees.view", () => {
    expect(hasHrDashboardAccess({ can_manage_team: true, permissions: ["leave.view", "leave.approve"] })).toBe(false);
    expect(hasHrDashboardAccess({ permissions: ["leave.view"] })).toBe(false);
    expect(hasHrDashboardAccess({})).toBe(false);
  });

  it("does not decide the home screen: HR still lands on the workspace", () => {
    expect(resolveDashboard({ permissions: HR_PERMISSIONS })).toBe("employee");
  });
});
