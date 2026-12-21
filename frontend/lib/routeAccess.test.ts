import { describe, expect, it } from "vitest";
import { ROUTE_PERMISSIONS, canOpenRoute, holdsRoutePermission, protectedRouteFor } from "./routeAccess";

describe("protectedRouteFor", () => {
  it("picks the longest matching route, so a more specific entry decides", () => {
    expect(protectedRouteFor("/dashboard/settings/audit")).toBe("/dashboard/settings/audit");
    expect(protectedRouteFor("/dashboard/settings/branding")).toBe("/dashboard/settings");
    expect(protectedRouteFor("/dashboard/employees/9000072")).toBe("/dashboard/employees");
  });

  it("matches whole path segments only, and leaves open pages unprotected", () => {
    expect(protectedRouteFor("/dashboard/hr-help")).toBeUndefined();
    expect(protectedRouteFor("/dashboard/ess")).toBeUndefined();
    expect(protectedRouteFor("/dashboard")).toBeUndefined();
  });
});

describe("holdsRoutePermission", () => {
  it("needs that permission, any one of a list, or every one of an { all } list", () => {
    expect(holdsRoutePermission("employees.view", ["employees.view"])).toBe(true);
    expect(holdsRoutePermission("employees.view", ["employees.edit"])).toBe(false);
    expect(holdsRoutePermission(["recruitment.view", "onboarding.approve"], ["onboarding.approve"])).toBe(true);
    expect(holdsRoutePermission({ all: ["employees.reset_password", "employees.edit"] }, ["employees.edit"])).toBe(false);
    expect(holdsRoutePermission({ all: ["employees.reset_password", "employees.edit"] }, ["employees.edit", "employees.reset_password"])).toBe(true);
  });
});

describe("canOpenRoute", () => {
  it("answers as the guard does for the dashboards' links, ignoring the query string", () => {
    const branchHr = { permissions: ["employees.view", "leave.approve", "attendance.view"] };
    expect(canOpenRoute(branchHr, "/dashboard/approvals?section=approvals&type=leave&status=pending")).toBe(true);
    expect(canOpenRoute(branchHr, "/dashboard/employees")).toBe(true);
    expect(canOpenRoute(branchHr, "/dashboard/interview-list")).toBe(false);
    expect(canOpenRoute(branchHr, "/dashboard/candidate-review?tab=onboarding")).toBe(false);
    expect(canOpenRoute(branchHr, "/dashboard/reports")).toBe(true);   // attendance.view is one of the report permissions
  });

  it("opens Approvals for a pending payroll sign-off, and nothing else on that ground", () => {
    expect(canOpenRoute({ permissions: [], has_payroll_signoff: true }, "/dashboard/approvals?section=attendance")).toBe(true);
    expect(canOpenRoute({ permissions: [], has_payroll_signoff: true }, "/dashboard/payroll")).toBe(false);
  });

  it("lets anyone signed in open a page the guard does not list", () => {
    expect(canOpenRoute({}, "/dashboard/ess")).toBe(true);
    expect(canOpenRoute({}, "/dashboard/separation")).toBe(true);
  });

  it("refuses every listed page to a person with no permissions", () => {
    for (const route of Object.keys(ROUTE_PERMISSIONS)) expect(canOpenRoute({ permissions: [] }, route)).toBe(false);
  });
});
