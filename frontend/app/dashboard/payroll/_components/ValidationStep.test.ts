import { describe, expect, it } from "vitest";
import type { EmployeePayslip } from "@/types/payroll";
import { deriveIssues } from "./ValidationStep";

function payslip(name: string, overrides: Partial<EmployeePayslip> = {}): EmployeePayslip {
  return {
    employee_name: name, gross_earnings: "20000.00", total_deductions: "2400.00", net_pay: "17600.00",
    lop_days: "0.00", lop_deduction: "0.00", ...overrides,
  } as EmployeePayslip;   // deriveIssues reads only these fields
}

describe("payroll validation", () => {
  it("raises no attendance issue for an attendance-free run", () => {
    const issues = deriveIssues([payslip("Asha"), payslip("Ravi")]);
    expect(issues.map(issue => issue.id)).toEqual([]);
  });

  it("flags an open historical run whose payslips still carry attendance deductions, naming who", () => {
    const issues = deriveIssues([payslip("Asha", { lop_days: "2.00", lop_deduction: "1538.46" }), payslip("Ravi")], true);
    const stale = issues.find(issue => issue.id === "attendance-based-calculation");
    expect(stale?.severity).toBe("error");
    expect(stale?.employees).toEqual(["Asha"]);
  });

  it("keeps the salary checks, without pointing at loss of pay", () => {
    const issues = deriveIssues([payslip("Asha", { net_pay: "-10.00" })]);
    const negative = issues.find(issue => issue.id === "negative-net");
    expect(negative?.message).not.toMatch(/LOP|loss of pay|attendance/i);
  });
});
