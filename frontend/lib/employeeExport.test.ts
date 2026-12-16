import { describe, expect, it } from "vitest";
import {
  allowedFieldKeys,
  buildExportRequest,
  canExportEmployees,
  defaultFieldKeys,
  employeeExportFilename,
  exportFilters,
  exportRequestProblem,
  hasActiveFilters,
  setGroupFields,
  type ExportFieldGroup,
} from "./employeeExport";

const f = (key: string, extra: Partial<ExportFieldGroup["fields"][number]> = {}) => ({
  key, label: key, default: false, sensitive: false, masked: false, allowed: true, ...extra,
});

const groups: ExportFieldGroup[] = [
  { key: "basic",   label: "Basic Information",   fields: [f("employee_id", { default: true }), f("full_name", { default: true })] },
  { key: "contact", label: "Contact Information", fields: [f("email", { default: true }), f("alternate_email")] },
  { key: "bank",    label: "Bank Details",        fields: [
    f("account_number", { sensitive: true, masked: true, allowed: false }),
    f("bank_name", { sensitive: true, allowed: false }),
  ] },
];

const noFilters = { search: "", branch: "all", dept: "all", status: "all" };

describe("canExportEmployees", () => {
  it("needs both employees.view and employees.export", () => {
    expect(canExportEmployees({ permissions: ["employees.view", "employees.export"] })).toBe(true);
    expect(canExportEmployees({ permissions: ["employees.view"] })).toBe(false);
    expect(canExportEmployees({ permissions: ["employees.export"] })).toBe(false);
  });

  it("superuser and settings.edit holders are allowed, like the backend", () => {
    expect(canExportEmployees({ is_superuser: true, permissions: [] })).toBe(true);
    expect(canExportEmployees({ permissions: ["settings.edit"] })).toBe(true);
  });

  it("employees and signed-out users are not", () => {
    expect(canExportEmployees({ permissions: ["attendance.view", "leave.view"] })).toBe(false);
    expect(canExportEmployees(null)).toBe(false);
  });
});

describe("exportFilters", () => {
  it("sends only the filters actually applied", () => {
    expect(exportFilters(noFilters)).toEqual({});
    expect(hasActiveFilters(noFilters)).toBe(false);
    expect(exportFilters({ search: "  asha ", branch: "Surat", dept: "Ops", status: "active" }))
      .toEqual({ search: "asha", branch: "Surat", department: "Ops", status: "active" });
    expect(hasActiveFilters({ ...noFilters, status: "inactive" })).toBe(true);
  });
});

describe("field selection", () => {
  it("defaults to the standard allowed fields; sensitive ones are never pre-selected", () => {
    expect(defaultFieldKeys(groups)).toEqual(["employee_id", "full_name", "email"]);
  });

  it("Select All only picks fields the user may export", () => {
    expect(allowedFieldKeys(groups)).toEqual(["employee_id", "full_name", "email", "alternate_email"]);
  });

  it("group toggle adds/removes only that group's allowed fields", () => {
    expect(setGroupFields(["employee_id"], groups[1], true)).toEqual(["employee_id", "email", "alternate_email"]);
    expect(setGroupFields(["employee_id", "email", "alternate_email"], groups[1], false)).toEqual(["employee_id"]);
    expect(setGroupFields(["employee_id"], groups[2], true)).toEqual(["employee_id"]);
  });
});

describe("exportRequestProblem", () => {
  it("blocks an empty field list and an empty selection", () => {
    expect(exportRequestProblem("all", [], 0)).toBe("Select at least one field to export.");
    expect(exportRequestProblem("selected", ["employee_id"], 0)).toBe("Select at least one employee to export.");
    expect(exportRequestProblem("selected", ["employee_id"], 2)).toBeNull();
    expect(exportRequestProblem("all", ["employee_id"], 0)).toBeNull();
  });
});

describe("buildExportRequest", () => {
  it("selected sends ids only", () => {
    expect(buildExportRequest("selected", ["email", "employee_id"], ["E1", "E2"], { ...noFilters, branch: "X" }, groups))
      .toEqual({ scope: "selected", fields: ["employee_id", "email"], employee_ids: ["E1", "E2"] });
  });

  it("filtered sends the current filters, never ids", () => {
    expect(buildExportRequest("filtered", ["employee_id"], ["E1"], { ...noFilters, dept: "Ops" }, groups))
      .toEqual({ scope: "filtered", fields: ["employee_id"], filters: { department: "Ops" } });
  });

  it("all sends neither ids nor filters, and drops unknown fields", () => {
    expect(buildExportRequest("all", ["employee_id", "salary"], ["E1"], { ...noFilters, dept: "Ops" }, groups))
      .toEqual({ scope: "all", fields: ["employee_id"] });
  });
});

describe("employeeExportFilename", () => {
  it("is a dated .xlsx name", () => {
    expect(employeeExportFilename(new Date(2026, 11, 5, 9, 7))).toBe("employees_export_20261205_0907.xlsx");
  });
});
